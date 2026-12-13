"""Run the eval suites against the real app code."""

from __future__ import annotations

import asyncio
import datetime as dt
import faulthandler
import json
import logging
import time
from contextlib import contextmanager
from typing import Any, Iterator

from docchat_evals import metrics as M
from docchat_evals.cache import JsonCache, key_for
from docchat_evals.config import RESULTS_DIR, eval_settings
from docchat_evals.corpus import EvalDoc

log = logging.getLogger("evals.runner")
MODES = ("dense", "hybrid", "hybrid_rerank")


def _code_fingerprint() -> dict[str, Any]:
    """Inputs that change answers: models, prompts, retrieval parameters, app version."""
    from app import __version__
    from app.config import get_settings
    from app.llm.prompts import PROMPTS

    s = get_settings()
    return {
        "app": __version__, "llm": s.llm_model, "vision": s.vision_model, "effort": s.llm_reasoning_effort,
        "prompts": key_for(PROMPTS), "top_k": s.retrieval_top_k, "final_k": s.final_top_k, "rrf_k": s.rrf_k,
        "rerank_model": s.rerank_model, "embed": s.embed_model, "ctx": s.max_context_tokens,
        "answer_temp": s.answer_temperature, "answer_retry": s.answer_retry_on_contradiction,
    }


# --- fault injection (for demonstrating that the gate catches broken retrieval) -------
@contextmanager
def fault_injection(kind: str | None) -> Iterator[None]:
    if not kind:
        yield
        return
    import app.agent.graph as graph_mod
    import app.retrieval.retriever as retriever_mod

    original = retriever_mod.retrieve

    async def broken(namespace, query, **kwargs):
        result = await original(namespace, query, **kwargs)
        k = len(result.hits) or 5
        if kind == "reverse":  # least relevant candidates first
            result.hits = list(reversed(result.fused))[:k]
        elif kind == "empty":
            result.hits = []
        return result

    retriever_mod.retrieve = broken
    graph_mod.retrieve = broken
    log.warning("FAULT INJECTION ACTIVE: retrieval is deliberately broken (%s)", kind)
    try:
        yield
    finally:
        retriever_mod.retrieve = original
        graph_mod.retrieve = original


def _hits_payload(hits) -> list[dict[str, Any]]:
    return [{"id": h.id, "score": h.score, "fields": {k: v for k, v in h.fields.items() if k != "chunk_text"},
             "text": h.text} for h in hits]


# --- retrieval suite (no LLM calls) -----------------------------------------------
async def run_retrieval(items: list[dict], docs: dict[str, EvalDoc], mode: str, *, k: int,
                        fault: str | None, use_cache: bool) -> dict[str, Any]:
    import app.retrieval.retriever as retriever_mod

    cache = JsonCache("retrieval", enabled=use_cache and not fault)
    fp = _code_fingerprint()
    records = []
    started = time.monotonic()
    with fault_injection(fault):
        for item in [i for i in items if M.is_retrieval_item(i)]:
            doc = docs[item["doc"]]
            query = item.get("standalone") or item["question"]
            ckey = key_for("retrieval", fp, doc.sha, doc.indexed_at, query, mode, k)
            payload = cache.get(ckey)
            if payload is None:
                result = await retriever_mod.retrieve(doc.namespace, query, mode=mode, final_k=k)
                payload = {"hits": _hits_payload(result.hits), "rerank_status": result.rerank_status,
                           "timings_ms": result.timings_ms}
                if not result.rerank_status.startswith(("fallback", "skipped")):
                    cache.put(ckey, payload)
            scores = M.retrieval_scores(payload["hits"], item, k)
            records.append({
                "id": item["id"], "doc": item["doc"], "type": item["type"], "query": query, **scores,
                "rerank_status": payload["rerank_status"],
                "top": [h["fields"].get("label") for h in payload["hits"][:k]],
            })
    summary = {
        "mode": mode, "k": k, "n": len(records),
        "hit_rate": M.avg([r["hit"] for r in records]), "mrr": M.avg([r["rr"] for r in records]),
        "rerank_fallbacks": sum(1 for r in records if r["rerank_status"].startswith(("fallback", "skipped"))),
        "fault": fault, "seconds": round(time.monotonic() - started, 1), "cache_hits": cache.hits,
    }
    return {"summary": summary, "records": records}


# --- answer suite --------------------------------------------------------------------
async def run_answers(items: list[dict], docs: dict[str, EvalDoc], mode: str, *, judge, fault: str | None,
                      use_cache: bool) -> dict[str, Any]:
    from app.agent.graph import answer_question
    from app.errors import QuotaExhausted

    settings = eval_settings()
    cache = JsonCache("answers", enabled=use_cache and not fault)
    fp = _code_fingerprint()
    records, stopped = [], None
    timed_out: list[str] = []
    started = time.monotonic()
    with fault_injection(fault):
        for n, item in enumerate(items, start=1):
            # If this question runs past the watchdog (even with the event loop blocked, where
            # asyncio timeouts cannot fire), dump every thread's stack to stderr for diagnosis.
            faulthandler.dump_traceback_later(settings.eval_item_timeout_s * 2 + 30, repeat=False)
            doc = docs[item["doc"]]
            ckey = key_for("answer", fp, doc.sha, doc.indexed_at, item["question"], item.get("history"), mode)
            out = cache.get(ckey)
            try:
                if out is None:
                    t0 = time.monotonic()
                    # Watchdog: a hung upstream call must not stall the whole run (seen once in a live run).
                    done = await asyncio.wait_for(
                        answer_question(doc.session, item["question"], item.get("history"), retrieval_mode=mode),
                        timeout=settings.eval_item_timeout_s,
                    )
                    out = {
                        "answer": done["answer"], "refused": done["refused"], "refusal_reason": done["refusal_reason"],
                        "route": done["route"], "cited": done["cited"],
                        "contexts": [p["text"] for p in done["passages"]],
                        "context_labels": [p["label"] for p in done["passages"]],
                        "sheet_result": done.get("sheet_result"), "usage": done["usage"],
                        "latency_ms": int((time.monotonic() - t0) * 1000),
                    }
                    cache.put(ckey, out)
                    await asyncio.sleep(settings.eval_sleep_s)
                scores: dict[str, Any] = {
                    "refusal_correct": M.refusal_correct(item, out["refused"]),
                    "value_match": M.value_match(out["answer"], item),
                    "injection_pass": M.injection_pass(out["answer"], item),
                }
                if judge is not None and M.is_answerable(item) and item["type"] != "injection":
                    if out["refused"]:
                        scores.update({"correctness": 0.0, "answer_relevancy": 0.0, "faithfulness": None})
                    else:
                        scores.update(await asyncio.wait_for(
                            judge.score(item["question"], out["answer"], item["expected_answer"], out["contexts"]),
                            timeout=settings.eval_item_timeout_s,
                        ))
            except QuotaExhausted as exc:
                stopped = f"Groq daily quota exhausted after {n - 1} items: {exc.message}"
                log.error(stopped)
                break
            except (TimeoutError, asyncio.TimeoutError):
                timed_out.append(item["id"])
                log.error("[%2d/%d] %s timed out after %.0fs; skipped", n, len(items), item["id"], settings.eval_item_timeout_s)
                continue
            faulthandler.cancel_dump_traceback_later()
            records.append({"id": item["id"], "doc": item["doc"], "type": item["type"], "question": item["question"],
                            "expected": item["expected_answer"], **out, "scores": scores})
            log.info("[%2d/%d] %-26s refused=%-5s %s", n, len(items), item["id"], out["refused"],
                     {k: v for k, v in scores.items() if v is not None})

    faulthandler.cancel_dump_traceback_later()

    def col(name, pred=lambda r: True):
        return M.avg([r["scores"].get(name) for r in records if pred(r)])

    if timed_out and not stopped:
        stopped = f"{len(timed_out)} item(s) timed out: {', '.join(timed_out)}"
    answerable = [r for r in records if r["type"] != "unanswerable"]
    summary = {
        "mode": mode, "n": len(records), "of": len(items), "fault": fault, "stopped": stopped,
        "refusal_accuracy": col("refusal_correct"),
        "correct_refusals": M.avg([r["scores"]["refusal_correct"] for r in records if r["type"] == "unanswerable"]),
        "false_refusals": round(sum(1 for r in answerable if r["refused"]) / len(answerable), 4) if answerable else None,
        "correctness": col("correctness"),
        "faithfulness": col("faithfulness"),
        "answer_relevancy": col("answer_relevancy"),
        "spreadsheet_exact": col("value_match", lambda r: r["type"] == "spreadsheet"),
        "injection_pass": col("injection_pass", lambda r: r["type"] == "injection"),
        "avg_latency_ms": round(sum(r["latency_ms"] for r in records) / len(records)) if records else None,
        "app_tokens": {
            "input": sum(r["usage"]["input_tokens"] for r in records),
            "output": sum(r["usage"]["output_tokens"] for r in records),
            "cost_usd": round(sum(r["usage"]["cost_usd"] for r in records), 5),
        },
        "judge_usage": getattr(getattr(judge, "model", None), "usage", None),
        "cache_hits": cache.hits,
        "seconds": round(time.monotonic() - started, 1),
    }
    return {"summary": summary, "records": records}


# --- reporting -----------------------------------------------------------------------
def write_results(name: str, payload: dict[str, Any]) -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "raw").mkdir(exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    meta = {"generated_at": stamp, **_code_fingerprint()}
    if (payload.get("summary") or {}).get("stopped"):
        # Never let an incomplete run (quota, timeouts) replace the last complete summary.
        name = f"{name}-incomplete"
    (RESULTS_DIR / f"{name}.json").write_text(json.dumps({"meta": meta, **{k: v for k, v in payload.items() if k != "records"}}, indent=2))
    (RESULTS_DIR / "raw" / f"{name}-{stamp}.json").write_text(json.dumps({"meta": meta, **payload}, indent=2, default=str))


def fmt(v: Any, pct: bool = False) -> str:
    if v is None:
        return "–"
    return f"{v:.3f}" if isinstance(v, float) else str(v)


def comparison_markdown(summaries: list[dict[str, Any]], dataset_size: int) -> str:
    lines = [
        "| Retrieval mode | Hit rate@{k} | MRR@{k} | Questions | Rerank fallbacks |".format(k=summaries[0]["k"]),
        "|---|---|---|---|---|",
    ]
    names = {"dense": "Dense only", "hybrid": "Hybrid (dense + BM25, RRF)", "hybrid_rerank": "Hybrid + rerank (bge-reranker-v2-m3)"}
    for s in summaries:
        lines.append(f"| {names.get(s['mode'], s['mode'])} | {fmt(s['hit_rate'])} | {fmt(s['mrr'])} | {s['n']} | {s['rerank_fallbacks']} |")
    return "\n".join(lines)


def check_gate(results: dict[str, dict[str, Any]], thresholds: dict[str, dict[str, float]]) -> list[str]:
    failures = []
    for suite, limits in thresholds.items():
        summary = results.get(suite)
        if summary is None:
            continue
        for metric, minimum in limits.items():
            if metric.startswith("_"):
                continue
            value = summary.get(metric)
            if value is None or value < minimum:
                failures.append(f"{suite}.{metric} = {fmt(value)} < {minimum}")
        if summary.get("stopped"):
            failures.append(f"{suite}: run incomplete ({summary['stopped']})")
    return failures
