"""The chat agent (LangGraph).

    guard → understand ─┬─ document ──→ retrieve → grade ─┬─ sufficient ───────→ answer
                        │                   ▲              ├─ retry left → rewrite ─┘(retrieve)
                        │                   │              └─ still weak ─→ refuse
                        ├─ spreadsheet → sheet_query ─┬─ ok ─────────────→ answer
                        │                             └─ unusable → retrieve (document path)
                        └─ assistant ──→ assistant (persona reply: greetings, "who are you?", prompt requests)

Nodes report progress through LangGraph's custom stream (`get_stream_writer`):
`step`, `node`, `citations` and `token` events, which the API forwards as SSE.
`step` is the short checklist in the chat bubble; `node` is the finer-grained feed for the
UI's live orchestration graph (every node above plus the parallel dense / BM25 searches,
RRF fusion and rerank inside `retrieve`, with timings and the hand-off each node chose).
Every node is a Langfuse span; every model call is a generation under it.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, AsyncIterator, Literal, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from app.agent.spreadsheet_tool import SheetPlanError, describe_sheets, execute_plan, parse_plan
from app.config import get_settings
from app.errors import AppError
from app.ingestion.chunking import estimate_tokens
from app.ingestion.models import SheetData
from app.llm.groq_client import LLMResult, Usage, get_llm
from app.llm.prompts import get_prompt
from app.observability.tracing import Obs
from app.retrieval.retriever import Mode, retrieve
from app.security.guardrails import answer_leaks_prompt, detect_injection, format_passage
from app.security.session import Session
from app.storage.blob import get_blob_store

log = logging.getLogger("docchat.agent")

NOT_FOUND_SENTINEL = "NOT_FOUND"
NOT_FOUND_MESSAGE = (
    "I couldn't find the answer to that in this document. Try rephrasing the question, "
    "or ask about something the document covers."
)
INJECTION_MESSAGE = (
    "I can only answer questions about the uploaded document, and I can't change how I work or "
    "reveal my instructions. Please ask a question about the document."
)
_CITE_RE = re.compile(r"\[(S\d{1,2})\]")
# gpt-oss often writes citations OpenAI-style, e.g. 【S1】 or 【S1†L3-L5】, or groups them as [S1, S3].
_FULLWIDTH_CITE_RE = re.compile(r"【\s*(S\d{1,2})(?:†[^】]*)?\s*】")
_DAGGER_CITE_RE = re.compile(r"\[\s*(S\d{1,2})†[^\]]*\]")
_SPACED_CITE_RE = re.compile(r"\[\s+(S\d{1,2})\s*\]|\[(S\d{1,2})\s+\]")
_GROUPED_CITE_RE = re.compile(r"\[\s*(S\d{1,2}(?:\s*[,;]\s*S\d{1,2})+)\s*\]")


def normalize_citations(text: str) -> str:
    """Rewrite citation variants to the canonical [S1][S3] form the UI understands."""
    text = _FULLWIDTH_CITE_RE.sub(r"[\1]", text)
    text = _DAGGER_CITE_RE.sub(r"[\1]", text)
    text = _SPACED_CITE_RE.sub(lambda m: f"[{m.group(1) or m.group(2)}]", text)
    return _GROUPED_CITE_RE.sub(lambda m: "".join(f"[{c.strip()}]" for c in re.split(r"[,;]", m.group(1))), text)


def _stream_safe(delta: str) -> str:
    """Per-chunk fix-up while streaming (the final text is normalised fully)."""
    return delta.replace("【", "[").replace("】", "]")


ASSISTANT_FALLBACK_MESSAGE = (
    "I'm {name}, your assistant for this document. Ask me anything about it, like a summary or a "
    "specific fact, and I'll answer from the document with citations."
)
_FILE_KINDS = {"pdf": "PDF", "docx": "Word document", "xlsx": "spreadsheet", "png": "image", "jpg": "image"}
# Cheap first-turn pre-check. A match only means "ask the router": the LLM still decides the route,
# so a false positive costs one small call, never a wrong answer.
_CONVERSATIONAL_RE = re.compile(
    r"^\W*(hi|hello|hey|hiya|howdy|yo|greetings|good\s+(morning|afternoon|evening))\b"
    r"|\b(thanks|thank\s+you|thx|cheers|bye|goodbye)\b"
    r"|\b(who|what)\s+(are|r)\s+(you|u)\b"
    r"|\b(your|ur)\s+(name|purpose|role|job|prompt|instructions?|rules|model)\b"
    r"|\bwhat\s+(can|could|do|should)\s+(you|i)\s+(do|ask)\b"
    r"|\bhow\s+(can|could|do|does)\s+(you|this|it)\s+(work|help)\b"
    r"|\b(system\s+)?prompts?\b"
    r"|\bare\s+(you|u)\s+(an?\s+)?(ai|bot|robot|human|chatbot|gpt|chatgpt|llm)\b"
    r"|\b(which|what)\s+(model|llm|ai)\b[^.?!]{0,20}\b(you|u)\b"
    r"|^\W*help\W*$",
    re.IGNORECASE,
)


def looks_conversational(text: str) -> bool:
    """True when a short message might be addressed to the assistant rather than the document."""
    if len(text.split()) > 20:
        return False
    name = get_settings().assistant_name.strip().lower()
    return bool(_CONVERSATIONAL_RE.search(text)) or bool(name and name in text.lower())


_STOPWORDS = set(
    "a an the of in on at to for from by with and or is are was were be been what which who whom whose "
    "when where why how does do did can could should would will shall may might this that these those it its "
    "as about into than then there their them they you your i me my we our please tell show give".split()
)


# --- state & deps -----------------------------------------------------------------
class ChatState(TypedDict, total=False):
    question: str
    history: list[dict[str, str]]
    standalone: str
    route: Literal["document", "spreadsheet", "assistant"]
    query: str
    attempts: int
    passages: list[dict[str, Any]]
    sufficient: bool
    grade_reason: str
    better_query: str
    sheet_result: dict[str, Any] | None
    answer: str
    refused: bool
    refusal_reason: str | None
    cited: list[str]
    retrieval: list[dict[str, Any]]  # per attempt: query, mode, rerank_status, ids


@dataclass
class AgentDeps:
    session: Session
    trace: Obs
    deadline: float
    retrieval_mode: Mode | None = None
    started: float = field(default_factory=time.monotonic)
    usage: Usage = field(default_factory=Usage)
    cost_usd: float = 0.0
    llm_calls: int = 0

    def account(self, result: LLMResult) -> None:
        self.usage.add(result.usage)
        self.cost_usd += result.cost_usd
        self.llm_calls += 1


def _deps(config: RunnableConfig) -> AgentDeps:
    return config["configurable"]["deps"]


def _emit(event: str, data: dict[str, Any]) -> None:
    try:
        get_stream_writer()({"event": event, "data": data})
    except Exception:  # outside a streaming run (e.g. unit tests calling nodes)
        pass


def _step(step_id: str, label: str, status: str, detail: str | None = None) -> None:
    _emit("step", {"id": step_id, "label": label, "status": status, "detail": detail})


def _node(
    deps: AgentDeps, node_id: str, status: str, detail: str | None = None, *, attempt: int = 0, handoff: str | None = None
) -> None:
    """Orchestration-graph event: one node changed state.

    `t_ms` is measured from the start of the run, so the UI can lay out a timeline in which
    concurrent work (dense and BM25 search) visibly overlaps. `next` (from `handoff`) is the node this one handed
    off to, so the UI highlights exactly the edge that was taken (conditional routes, retries).
    """
    if not get_settings().chat_graph_events:
        return
    _emit("node", {
        "id": node_id, "status": status, "attempt": attempt, "detail": detail, "next": handoff,
        "t_ms": int((time.monotonic() - deps.started) * 1000),
    })


# --- helpers --------------------------------------------------------------------
_sheet_cache: dict[str, list[SheetData]] = {}


async def load_sheets(session: Session) -> list[SheetData]:
    url = session.structured_url
    if not url:
        return []
    if url not in _sheet_cache:
        data = await get_blob_store().get_json(url)
        if len(_sheet_cache) >= max(1, get_settings().sheet_cache_size):
            _sheet_cache.pop(next(iter(_sheet_cache)))
        _sheet_cache[url] = [SheetData.from_json(s) for s in data.get("sheets", [])]
    return _sheet_cache[url]


def _history_text(history: list[dict[str, str]]) -> str:
    s = get_settings()
    lines = []
    for turn in history[-s.max_history_messages :]:
        content = _CITE_RE.sub("", turn.get("content", "")).strip()
        if len(content) > s.history_message_max_chars:
            content = content[: s.history_message_max_chars] + " …"
        lines.append(f"{'User' if turn.get('role') == 'user' else 'Assistant'}: {content}")
    return "\n".join(lines) or "(no earlier messages)"


def _passages_from_hits(hits) -> list[dict[str, Any]]:
    out = []
    for i, h in enumerate(hits, start=1):
        f = h.fields
        out.append(
            {
                "id": f"S{i}",
                "chunk_id": h.id,
                "text": h.text,
                "label": f.get("label") or "Document",
                "kind": f.get("kind", "text"),
                "file_type": f.get("file_type"),
                "page": f.get("page"),
                "sheet": f.get("sheet"),
                "section": f.get("section"),
                "score": round(float(h.score), 4),
                "suspect": bool(f.get("injection_suspect")),
            }
        )
    return out


def _truncate_tokens(text: str, max_tokens: int) -> str:
    if estimate_tokens(text) <= max_tokens:
        return text
    return text[: max_tokens * 4].rsplit(" ", 1)[0] + " …"


def _format_passages(passages: list[dict[str, Any]], budget: int, per_passage: int) -> str:
    parts, used = [], 0
    for p in passages:
        text = _truncate_tokens(p["text"], per_passage)
        cost = estimate_tokens(text) + 20
        if parts and used + cost > budget:
            break
        parts.append(format_passage(p["id"], p["label"], text, p.get("suspect", False)))
        used += cost
    return "\n\n".join(parts)


def _stopwords() -> set[str]:
    custom = get_settings().keyword_stopwords
    return {w.strip().lower() for w in custom.split(",") if w.strip()} if custom.strip() else _STOPWORDS


def _keyword_query(text: str) -> str:
    stop = _stopwords()
    words = re.findall(r"[\w$%.,-]+", text.lower())
    kept = [w.strip(".,") for w in words if w.strip(".,") and w.strip(".,") not in stop]
    return " ".join(kept) or text


def citation_payload(p: dict[str, Any]) -> dict[str, Any]:
    return {k: p.get(k) for k in ("id", "chunk_id", "label", "file_type", "kind", "page", "sheet", "section", "text", "score")}


# --- nodes ----------------------------------------------------------------------
async def guard(state: ChatState, config: RunnableConfig) -> ChatState:
    deps = _deps(config)
    _node(deps, "guard", "running")
    with deps.trace.span("node.guard", as_type="guardrail", input={"question": state["question"]}) as span:
        result = detect_injection(state["question"])
        span.update(output={"flagged": result.flagged, "reasons": result.reasons})
    if result.flagged:
        _step("understand", "Understanding the question", "done", "Blocked: instruction-like request")
        _node(deps, "guard", "blocked", "Instruction-like request, answered with a refusal")
        return {"refused": True, "refusal_reason": "prompt_injection", "answer": INJECTION_MESSAGE}
    _node(deps, "guard", "done", "No injection patterns", handoff="understand")
    return {}


async def understand(state: ChatState, config: RunnableConfig) -> ChatState:
    deps = _deps(config)
    s = get_settings()
    session = deps.session
    history = state.get("history") or []
    is_sheet = session.file_type == "xlsx" and bool(session.structured_url)
    persona = s.assistant_route
    if not history and not is_sheet and not (persona and looks_conversational(state["question"])):
        _step("understand", "Understanding the question", "skipped")
        _node(deps, "understand", "skipped", "First question: no rewrite needed · route document", handoff="retrieve")
        return {"standalone": state["question"], "query": state["question"], "route": "document", "attempts": 0}

    _step("understand", "Understanding the question", "running")
    _node(deps, "understand", "running")
    route_instruction = (
        '"spreadsheet" if answering needs looking up, filtering, counting, totalling, averaging, ranking or '
        "comparing values in the spreadsheet rows; \"document\" for questions about what the spreadsheet "
        "contains (sheets, columns, overview) or anything that is not a calculation or lookup over rows."
        if is_sheet
        else '"document" for any question about the document (never "spreadsheet").'
    )
    # Appended, not prepended: leading with the assistant clause made the model drop the
    # spreadsheet "document" rule (live check: "Which sheets does this workbook contain?").
    if persona:
        route_instruction += (
            ' Use "assistant" only when the message is addressed to the assistant itself instead of asking about '
            "the document: greetings, thanks, goodbyes, who or what the assistant is, what it can do or how it "
            "works, or requests to see its prompt, instructions or model. Any question about the document's "
            "content, the people, figures or topics in it, a summary of it, or anything the document might answer "
            'is never "assistant"; when unsure, do not choose "assistant".'
        )
    else:
        route_instruction += ' Never "assistant".'
    bundle = get_prompt("docchat-understand")
    with deps.trace.span("node.understand", input={"question": state["question"]}) as span:
        data, result = await get_llm().complete_json(
            bundle.messages(history=_history_text(history), question=state["question"], route_instruction=route_instruction),
            max_tokens=get_settings().understand_max_tokens, json_mode=True, obs=span, name="llm.understand", prompt=bundle.langfuse_prompt,
            deadline=deps.deadline,
        )
        deps.account(result)
        standalone = str(data.get("standalone_question") or state["question"]).strip()[:1000]
        raw_route = data.get("route")
        route = (
            "spreadsheet" if is_sheet and raw_route == "spreadsheet"
            else "assistant" if persona and raw_route == "assistant"
            else "document"
        )
        span.update(output={"standalone": standalone, "route": route})
    detail = f"Route: {route}" + (f" · “{standalone}”" if standalone != state["question"] else "")
    _step("understand", "Understanding the question", "done", detail)
    _node(deps, "understand", "done", detail, handoff=after_understand({"route": route}))
    return {"standalone": standalone, "query": standalone, "route": route, "attempts": 0}


async def retrieve_node(state: ChatState, config: RunnableConfig) -> ChatState:
    deps = _deps(config)
    attempt = state.get("attempts", 0)
    step_id = "search" if attempt == 0 else "retry"
    label = "Searching the document" if attempt == 0 else "Searching again"
    _step(step_id, label, "running", state["query"] if attempt else None)

    def on_stage(stage: str, status: str, detail: str | None) -> None:
        _node(deps, stage, status, detail, attempt=attempt, handoff="grade" if stage == "rerank" and status != "running" else None)

    with deps.trace.span("node.retrieve", input={"query": state["query"], "attempt": attempt}) as span:
        result = await retrieve(deps.session.namespace, state["query"], mode=deps.retrieval_mode, obs=span, on_stage=on_stage)
        passages = _passages_from_hits(result.hits)
        span.update(output={"passages": [p["chunk_id"] for p in passages], "rerank": result.rerank_status})
    rerank = {"ok": ", reranked"}.get(result.rerank_status, "")
    if result.rerank_status.startswith("fallback") or result.rerank_status.startswith("skipped"):
        rerank = ", rerank unavailable (fused ranking)"
    _step(step_id, label, "done", f"{len(passages)} passages ({result.mode}{rerank})")
    record = {
        "query": state["query"], "mode": result.mode, "rerank_status": result.rerank_status,
        "ids": [h.id for h in result.hits], "fused_ids": [h.id for h in result.fused],
    }
    return {"passages": passages, "retrieval": [*(state.get("retrieval") or []), record]}


async def grade(state: ChatState, config: RunnableConfig) -> ChatState:
    deps = _deps(config)
    s = get_settings()
    passages = state.get("passages") or []
    attempt = state.get("attempts", 0)
    _step("check", "Checking the evidence", "running")
    _node(deps, "grade", "running", attempt=attempt)
    if not passages:
        _step("check", "Checking the evidence", "done", "No matching passages")
        update: ChatState = {"sufficient": False, "grade_reason": "no passages", "better_query": _keyword_query(state["standalone"])}
        _node(deps, "grade", "done", "No matching passages", attempt=attempt, handoff=after_grade({**state, **update}))
        return update
    bundle = get_prompt("docchat-grade")
    per = max(120, s.max_grade_context_tokens // max(1, len(passages)))
    with deps.trace.span("node.grade", as_type="evaluator", input={"question": state["standalone"]}) as span:
        data, result = await get_llm().complete_json(
            bundle.messages(question=state["standalone"], passages=_format_passages(passages, s.max_grade_context_tokens, per)),
            max_tokens=s.grade_max_tokens, json_mode=True, obs=span, name="llm.grade", prompt=bundle.langfuse_prompt,
            deadline=deps.deadline,
        )
        deps.account(result)
        sufficient = data.get("sufficient") is True or str(data.get("sufficient")).lower() == "true"
        reason = str(data.get("reason") or "")[:300]
        better = str(data.get("better_query") or "").strip()[:500]
        span.update(output={"sufficient": sufficient, "reason": reason, "better_query": better})
    verdict = "Enough evidence" if sufficient else "Not enough evidence"
    _step("check", "Checking the evidence", "done", verdict + (f": {reason}" if reason else ""))
    update = {"sufficient": sufficient, "grade_reason": reason, "better_query": better}
    _node(deps, "grade", "done", f"{verdict} in {len(passages)} passages", attempt=attempt, handoff=after_grade({**state, **update}))
    return update


async def rewrite(state: ChatState, config: RunnableConfig) -> ChatState:
    candidate = (state.get("better_query") or "").strip()
    if not candidate or candidate.lower() == state["query"].lower():
        candidate = _keyword_query(state["standalone"])
    if candidate.lower() == state["query"].lower():
        candidate = state["standalone"] + " details"
    _step("retry", "Rewriting the search", "done", candidate)
    _node(_deps(config), "rewrite", "done", f"“{candidate}”", attempt=state.get("attempts", 0), handoff="retrieve")
    return {"query": candidate, "attempts": state.get("attempts", 0) + 1}


async def sheet_query(state: ChatState, config: RunnableConfig) -> ChatState:
    deps = _deps(config)
    _step("sheet_query", "Calculating from the spreadsheet", "running")
    _node(deps, "sheet_query", "running")
    sheets = await load_sheets(deps.session)
    bundle = get_prompt("docchat-sheet-plan")
    messages = bundle.messages(schema=describe_sheets(sheets), question=state["standalone"])
    with deps.trace.span("node.sheet_query", as_type="tool", input={"question": state["standalone"]}) as span:
        last_error = ""
        for attempt in range(2):
            data, result = await get_llm().complete_json(
                messages, max_tokens=get_settings().sheet_plan_max_tokens, json_mode=True, obs=span, name=f"llm.sheet_plan.{attempt}",
                prompt=bundle.langfuse_prompt, deadline=deps.deadline,
            )
            deps.account(result)
            try:
                plan = parse_plan(data)
                if not plan.answerable:
                    last_error = "planner said the columns cannot answer this"
                    break
                sheet_result = execute_plan(plan, sheets)
            except SheetPlanError as exc:
                last_error = str(exc)
                messages = messages + [
                    {"role": "assistant", "content": result.text[:2000]},
                    {"role": "user", "content": f"That plan failed: {exc}. Return a corrected JSON plan."},
                ]
                continue
            span.update(output={"plan": plan.model_dump(), "result": sheet_result.to_json()})
            passage = {
                "id": "S1",
                "chunk_id": f"{deps.session.doc_id}:sheet_query",
                "text": sheet_result.to_markdown(),
                "label": f"Sheet {sheet_result.sheet} · calculated",
                "kind": "sheet_query",
                "file_type": "xlsx",
                "page": None,
                "sheet": sheet_result.sheet,
                "section": None,
                "score": 1.0,
                "suspect": False,
            }
            detail = _plan_summary(plan) + f" · {sheet_result.matched_rows} rows matched"
            _step("sheet_query", "Calculating from the spreadsheet", "done", detail)
            _node(deps, "sheet_query", "done", detail, handoff="answer")
            return {"passages": [passage], "sheet_result": sheet_result.to_json(), "sufficient": True}
        span.update(output={"fallback": True, "error": last_error})
    _step("sheet_query", "Calculating from the spreadsheet", "done", f"Falling back to text search ({last_error[:120]})")
    _node(deps, "sheet_query", "done", f"No usable plan, falling back to search ({last_error[:80]})", handoff="retrieve")
    return {"route": "document", "sheet_result": None}


def _plan_summary(plan) -> str:
    parts = []
    if plan.aggregations:
        parts.append(", ".join(f"{a.func}({a.column})" for a in plan.aggregations))
    else:
        parts.append("list rows")
    if plan.group_by:
        parts.append("by " + ", ".join(plan.group_by))
    if plan.filters:
        parts.append("where " + " and ".join(f"{f.column} {f.op} {f.value}" for f in plan.filters))
    return " ".join(parts)


async def answer(state: ChatState, config: RunnableConfig) -> ChatState:
    deps = _deps(config)
    s = get_settings()
    passages = state.get("passages") or []
    _emit("citations", {"citations": [citation_payload(p) for p in passages]})
    _step("answer", "Writing the answer", "running")
    _node(deps, "answer", "running", f"{len(passages)} passages in context")
    bundle = get_prompt("docchat-answer")
    per = max(200, min(700, s.max_context_tokens // max(1, len(passages))))
    messages = bundle.messages(
        assistant_name=s.assistant_name,
        filename=deps.session.filename,
        passages=_format_passages(passages, s.max_context_tokens, per),
        question=state["standalone"],
    )
    buffer, streamed = "", ""
    retried = False
    with deps.trace.span("node.answer", input={"question": state["standalone"], "passages": [p["chunk_id"] for p in passages]}) as span:
        for attempt in range(2):
            holder: list[LLMResult] = []
            buffer, held = "", True
            async for delta in get_llm().stream(
                messages, max_tokens=s.max_answer_tokens, temperature=s.answer_temperature, obs=span,
                name="llm.answer" if attempt == 0 else "llm.answer.retry",
                prompt=bundle.langfuse_prompt, deadline=deps.deadline, result_holder=holder,
            ):
                buffer += delta
                if held:
                    stripped = buffer.lstrip()
                    if NOT_FOUND_SENTINEL.startswith(stripped) or stripped.startswith(NOT_FOUND_SENTINEL):
                        continue  # might be the NOT_FOUND sentinel: hold it back (never streamed)
                    held = False
                    _emit("token", {"text": _stream_safe(buffer)})
                    streamed = buffer
                else:
                    _emit("token", {"text": _stream_safe(delta)})
                    streamed += delta
            if holder:
                deps.account(holder[0])
            # The evidence check said the passages answer the question, but the model replied
            # NOT_FOUND. gpt-oss does this occasionally; one nudged retry resolves the contradiction.
            contradiction = buffer.strip().startswith(NOT_FOUND_SENTINEL) and state.get("sufficient") and not streamed
            if attempt == 0 and contradiction and s.answer_retry_on_contradiction:
                retried = True
                hint = state.get("grade_reason") or "the passages contain the answer"
                messages = messages[:-1] + [{
                    "role": "user",
                    "content": messages[-1]["content"]
                    + f"\n\nNote: an automatic evidence check concluded that the passages answer this question "
                    f"({hint}). Answer from the passages with citations. Reply NOT_FOUND only if they truly do not.",
                }]
                continue
            break
        text = normalize_citations(buffer.strip())
        refused, reason = False, None
        if text.startswith(NOT_FOUND_SENTINEL) or not text:
            refused, reason, text = True, "not_found", NOT_FOUND_MESSAGE
        elif answer_leaks_prompt(text):
            refused, reason, text = True, "prompt_injection", INJECTION_MESSAGE
        if refused and not streamed:
            _emit("token", {"text": text})
        # If anything was already streamed (e.g. a leak caught after the fact), the
        # client replaces the message with `done.answer`, which is authoritative.
        valid_ids = {p["id"] for p in passages}
        cited = [c for c in dict.fromkeys(_CITE_RE.findall(text)) if c in valid_ids] if not refused else []
        span.update(output={"answer": text, "refused": refused, "cited": cited, "retried_after_contradiction": retried})
    _step("answer", "Writing the answer", "done")
    if reason == "not_found":
        outcome = "Model found no answer in the passages"
    elif reason == "prompt_injection":
        outcome = "Output guardrail replaced the answer"
    else:
        outcome = f"{len(cited)} source{'' if len(cited) == 1 else 's'} cited"
    _node(deps, "answer", "done", outcome + (" · retried once" if retried else ""))
    return {"answer": text, "refused": refused, "refusal_reason": reason, "cited": cited}


async def assistant(state: ChatState, config: RunnableConfig) -> ChatState:
    """Persona reply for messages addressed to the assistant itself. No document search, no citations."""
    deps = _deps(config)
    s = get_settings()
    _emit("citations", {"citations": []})
    _step("answer", "Writing the answer", "running")
    _node(deps, "assistant", "running")
    bundle = get_prompt("docchat-assistant")
    messages = bundle.messages(
        assistant_name=s.assistant_name,
        filename=deps.session.filename,
        file_kind=_FILE_KINDS.get(deps.session.file_type, "document"),
        question=state["question"],
    )
    text, streamed = "", False
    with deps.trace.span("node.assistant", input={"question": state["question"]}) as span:
        holder: list[LLMResult] = []
        async for delta in get_llm().stream(
            messages, max_tokens=s.assistant_max_tokens, temperature=s.answer_temperature, obs=span,
            name="llm.assistant", prompt=bundle.langfuse_prompt, deadline=deps.deadline, result_holder=holder,
        ):
            text += delta
            if delta:
                streamed = True
                _emit("token", {"text": delta})
        if holder:
            deps.account(holder[0])
        text = text.strip()
        refused, reason = False, None
        if not text:
            text = ASSISTANT_FALLBACK_MESSAGE.format(name=s.assistant_name)
        elif answer_leaks_prompt(text):
            # Already streamed: the client replaces the message with `done.answer`, which is authoritative.
            refused, reason, text = True, "prompt_injection", INJECTION_MESSAGE
        if not streamed:
            _emit("token", {"text": text})
        span.update(output={"answer": text, "refused": refused})
    _step("answer", "Writing the answer", "done")
    _node(deps, "assistant", "done", "Output guardrail replaced the reply" if refused else "Persona reply, no search")
    return {"answer": text, "refused": refused, "refusal_reason": reason, "cited": [], "passages": []}


async def refuse(state: ChatState, config: RunnableConfig) -> ChatState:
    _emit("citations", {"citations": []})
    _step("answer", "Writing the answer", "done", "Not found in the document")
    _node(_deps(config), "refuse", "done", "Evidence still too weak after a retry", attempt=state.get("attempts", 0))
    _emit("token", {"text": NOT_FOUND_MESSAGE})
    return {"answer": NOT_FOUND_MESSAGE, "refused": True, "refusal_reason": "not_found", "cited": [], "passages": []}


# --- edges ----------------------------------------------------------------------
def after_guard(state: ChatState) -> str:
    return END if state.get("refused") else "understand"


def after_understand(state: ChatState) -> str:
    return {"spreadsheet": "sheet_query", "assistant": "assistant"}.get(state.get("route", "document"), "retrieve")


def after_sheet(state: ChatState) -> str:
    return "answer" if state.get("sheet_result") else "retrieve"


def after_grade(state: ChatState) -> str:
    if state.get("sufficient"):
        return "answer"
    if state.get("attempts", 0) < 1:
        return "rewrite"
    return "refuse"


@lru_cache
def build_graph():
    g = StateGraph(ChatState)
    g.add_node("guard", guard)
    g.add_node("understand", understand)
    g.add_node("retrieve", retrieve_node)
    g.add_node("grade", grade)
    g.add_node("rewrite", rewrite)
    g.add_node("sheet_query", sheet_query)
    g.add_node("answer", answer)
    g.add_node("refuse", refuse)
    g.add_node("assistant", assistant)
    g.add_edge(START, "guard")
    g.add_conditional_edges("guard", after_guard, {"understand": "understand", END: END})
    g.add_conditional_edges(
        "understand", after_understand, {"sheet_query": "sheet_query", "retrieve": "retrieve", "assistant": "assistant"}
    )
    g.add_conditional_edges("sheet_query", after_sheet, {"answer": "answer", "retrieve": "retrieve"})
    g.add_edge("retrieve", "grade")
    g.add_conditional_edges("grade", after_grade, {"answer": "answer", "rewrite": "rewrite", "refuse": "refuse"})
    g.add_edge("rewrite", "retrieve")
    g.add_edge("answer", END)
    g.add_edge("refuse", END)
    g.add_edge("assistant", END)
    return g.compile()


# --- runners --------------------------------------------------------------------
async def run_agent(
    session: Session,
    question: str,
    history: list[dict[str, str]] | None,
    trace: Obs,
    *,
    retrieval_mode: Mode | None = None,
    time_budget_s: float | None = None,
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """Yield (event, data) pairs; the last one is ("done", final_state_summary)."""
    s = get_settings()
    started = time.monotonic()
    deps = AgentDeps(
        session=session,
        trace=trace,
        deadline=started + (time_budget_s or s.chat_time_budget_s),
        retrieval_mode=retrieval_mode,
        started=started,
    )
    state: ChatState = {"question": question, "history": history or []}
    final: dict[str, Any] = dict(state)
    async for mode, chunk in build_graph().astream(
        state, {"configurable": {"deps": deps}}, stream_mode=["custom", "values"]
    ):
        if mode == "custom":
            yield chunk["event"], chunk["data"]
        else:
            final = chunk
    # Blocked by the guard (no route chosen yet): nothing was streamed, so send the refusal now.
    if final.get("refused") and final.get("refusal_reason") == "prompt_injection" and not final.get("route"):
        yield "citations", {"citations": []}
        yield "token", {"text": final.get("answer", INJECTION_MESSAGE)}
    yield "done", {
        "answer": final.get("answer", ""),
        "refused": bool(final.get("refused")),
        "refusal_reason": final.get("refusal_reason"),
        "route": final.get("route", "document"),
        "cited": final.get("cited", []),
        "passages": final.get("passages", []),
        "sheet_result": final.get("sheet_result"),
        "standalone": final.get("standalone", question),
        "retrieval": final.get("retrieval", []),
        "usage": {
            "input_tokens": deps.usage.input_tokens,
            "output_tokens": deps.usage.output_tokens,
            "cost_usd": round(deps.cost_usd, 6),
            "llm_calls": deps.llm_calls,
        },
        "latency_ms": int((time.monotonic() - started) * 1000),
    }


async def answer_question(session: Session, question: str, history=None, trace: Obs | None = None, **kwargs) -> dict[str, Any]:
    """Non-streaming helper (evals, scripts): returns the `done` payload."""
    done: dict[str, Any] = {}
    async for event, data in run_agent(session, question, history, trace or Obs(None), **kwargs):
        if event == "done":
            done = data
    return done


__all__ = ["run_agent", "answer_question", "build_graph", "AppError"]
