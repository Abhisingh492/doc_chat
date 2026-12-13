# Architecture

This page explains how the pieces fit together and why. Endpoint details are in the [API contract](api-contract.md). Every tunable mentioned here is an environment variable ([configuration reference](configuration.md)).

## Components

| Component | Runs on | Responsibility |
|---|---|---|
| `frontend/` (Next.js 16, React 19) | Vercel project #1 | UI, plus one route, `POST /api/blob/upload`, that signs direct browser→Blob uploads |
| `backend/` (FastAPI, LangGraph) | Vercel project #2 (Python function, 300 s max) | Registration, ingestion, retrieval, agent, feedback, cleanup |
| Vercel Blob (private store) | Vercel | Uploaded files, plus the structured copy of spreadsheets |
| Pinecone (Documents API 2026-07) | Pinecone Starter | One index. One namespace per upload. BM25 and integrated dense embedding on `chunk_text`. Reranking via Inference |
| Groq | Groq free tier | `LLM_MODEL` for rewriting, grading, planning and answering. `VISION_MODEL` for OCR and image description |
| Langfuse | Langfuse Cloud | Traces, prompt management, cost, user feedback scores |
| LangSmith | LangSmith | Eval dataset and experiments (evals only) |

The backend is **stateless**. Everything a request needs is either in the signed session token or in Pinecone and Blob.

## Request flows

### 1. Upload and registration

```mermaid
sequenceDiagram
  participant B as Browser
  participant F as Next.js /api/blob/upload
  participant V as Vercel Blob
  participant A as FastAPI
  B->>F: handleUpload token request (pathname uploads/…)
  F-->>B: client token (allowed types, ≤ MAX_FILE_MB, random suffix, ttlDays)
  B->>V: PUT file (multipart if > 4 MB), progress events
  V-->>B: blob URL
  B->>A: POST /api/documents {blob_url, filename, size}
  A->>A: URL is our store + uploads/ prefix? extension supported?
  A->>V: HEAD blob (size ≤ limit, uploaded < UPLOAD_CLAIM_WINDOW_S ago)
  A->>A: opportunistic cleanup of expired namespaces (≤ 6 s)
  A-->>B: session_token (HMAC: sid, doc_id, namespace d-<unix>-<id>, blob URL, expiry)
```

The file never passes through a Vercel function on its way into Blob, so the 4.5 MB request-body limit doesn't apply. Blob's `onUploadCompleted` webhook can't reach localhost, so the browser registers the upload itself.

### 2. Ingestion (resumable SSE)

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as FastAPI
  participant V as Blob
  participant G as Groq vision
  participant P as Pinecone
  loop until "ready" (each call ≤ INGEST_TIME_BUDGET_S)
    B->>A: POST /documents/{id}/ingest {cursor}
    A->>V: download bytes
    A->>A: sniff real type (magic bytes / OOXML parts), zip-bomb checks
    A->>A: parse page by page (PDF) / whole file (DOCX, XLSX)
    A->>G: OCR pages without a text layer (≤ MAX_OCR_PAGES), images
    A->>A: structure-aware chunking + injection flagging
    A->>P: upsert chunks (batches of 96, deterministic IDs)
    A-->>B: progress / warning events
    A-->>B: continue {signed cursor}  (out of time) or …
  end
  A->>P: poll namespace record_count until all chunks are searchable
  A-->>B: ready {refreshed token: ready=true, chunk_count}
```

- **Parsers.** `pdfplumber` extracts text and tables per page. Real tables (at least 2 rows and 2 columns) are removed from the running text and kept as tables, and headings are detected from font size. `pypdfium2` renders pages for OCR. `python-docx` walks the body in order with a heading path. `openpyxl` reads sheets, values and types and also produces the structured JSON copy. Pillow verifies and normalises images.
- **Chunking** (`app/ingestion/chunking.py`). Chunks never cross a page, sheet or heading. Prose is packed to `CHUNK_TARGET_TOKENS` with sentence overlap. A table is kept whole up to `CHUNK_MAX_TOKENS`, otherwise split by rows with the header repeated. Each chunk is prefixed with `Sheet:`/`Section:` context lines, which help both BM25 and dense search.
- **Metadata per chunk:** `document_id`, `file_type`, `kind` (text/table/ocr/image/sheet_rows), `chunk_index`, `page`, `sheet`, `section`, `label`, `injection_suspect`.
- **Resumability.** The cursor (next page, chunk counters, the OCR allow-list, section carry-over) is HMAC-signed and bound to the document. Pages are only marked done after their chunks are upserted.

### 3. Chat (SSE)

The agent (`app/agent/graph.py`) streams four kinds of events: `step` (the short progress checklist in each answer), `node` (the orchestration-graph feed), `citations` (the candidate passages, sent before the answer) and `token` (answer text). The final `done` event carries the authoritative answer, the cited ids, the route, usage, cost and latency.

**Live orchestration graph.** Each node reports `node` events with a server-relative timestamp and the hand-off it chose (`next`). That includes the sub-stages inside `retrieve`: dense and BM25 start together and run concurrently (`asyncio.gather`, each Pinecone call in a worker thread), then RRF fusion and rerank. The retriever reports them through an optional `on_stage` callback, so the eval harness, which calls `retrieve()` directly, is unaffected. The UI (`OrchestrationPanel`) draws the graph next to the chat. Nodes light up as they run, the edges actually taken are highlighted (conditional routes, the retry loop, the spreadsheet fallback), and a timeline shows the two searches overlapping. On phones it opens as a sheet. Earlier answers can be browsed, because the events are kept with each message. `CHAT_GRAPH_EVENTS=false` turns the feed off.

| Node | LLM call? | What it does |
|---|---|---|
| `guard` | no | Regex and normalisation injection detector on the user message. Blocks before any model call |
| `understand` | with history, for spreadsheets, or when a first message looks conversational | Rewrites follow-ups into standalone questions and routes to `document`, `spreadsheet` or `assistant` |
| `retrieve` | no (Pinecone only) | Dense (`embed`) and BM25 (`text`) in parallel, then RRF (`RRF_K`), then rerank top `FINAL_TOP_K` with fallback |
| `grade` | yes (small) | "Is the evidence sufficient?" Also proposes a better query when it isn't |
| `rewrite` | no | Uses the grader's query, or a keyword fallback. At most one retry |
| `sheet_query` | yes | JSON plan, then pydantic validation, then the interpreter. One repair turn. Falls back to retrieval |
| `answer` | yes (streamed) | Answers only from passages, cites `[S#]`, and emits `NOT_FOUND` when unsupported (shown as a refusal) |
| `refuse` | no | "Not found in the document" after a failed retry |
| `assistant` | yes (streamed, small) | Persona reply for messages addressed to the assistant itself (greetings, "who are you?", "what can you do?", prompt requests). Introduces itself as `ASSISTANT_NAME`, explains how it helps with this document, declines to share its prompt, and never claims anything about the content. No search, no citations. `ASSISTANT_ROUTE=false` turns it off |

## Security model

| Threat | Control |
|---|---|
| Reading another session's document | Namespace and blob URL come only from an HMAC-signed, expiring token (`SESSION_SECRET`). Tokens are checked against the path's document ID. Feedback trace IDs are derived from the session. Unit-tested with forged and cross-document tokens |
| Prompt injection inside documents or OCR | Untrusted-data rules in every prompt that sees document text. `<passage>`/`<document>`/role tags inside content are neutralised. Flagged chunks are marked `injection_suspect` and labelled to the model. An output check catches prompt leaks. Eval case `docx-injection-appendix` |
| Prompt injection in the user message | Detector (override, role hijack, jailbreak, prompt-leak and fake-tag patterns, with full-width and zero-width normalisation) blocks it before any LLM call |
| Fake file types | Type is judged by content. A mismatch with the extension is rejected with `file_type_mismatch` |
| Zip and decompression bombs | Entry count, uncompressed size and ratio limits (`ZIP_MAX_*`). Pillow pixel limit (`MAX_IMAGE_PIXELS`) |
| Code execution through spreadsheet questions | No code paths: only validated enum operations run in the interpreter |
| SSRF through `blob_url` | Only `https://<our-store>.{private,public}.blob.vercel-storage.com/uploads/…` is accepted. Uploads must be fresh |
| Cron abuse | `/api/cron/cleanup` requires `Authorization: Bearer $CRON_SECRET` |

## Observability (Langfuse)

```
trace "chat" (id derived from session + message_id; session_id = sid; tags chat/<file_type>)
├─ node.guard (guardrail)
├─ node.understand → generation llm.understand (usage, cost, prompt version)
├─ node.retrieve → retriever "retrieve" (dense / bm25 / fused / final ids + labels, timings, rerank status)
├─ node.grade (evaluator) → generation llm.grade
├─ node.sheet_query (tool) → generation llm.sheet_plan.N (plan + computed result)
├─ node.answer → generation llm.answer (usage, cost, time to first token)
└─ node.assistant → generation llm.assistant (persona reply, route assistant only)
score "user_feedback" (BOOLEAN) ← POST /api/feedback

trace "ingest" (session_id = sid)
├─ download, validate (guardrail)
├─ parse.docx / parse.xlsx, generation ocr.page_N / ocr.image (vision usage + cost)
├─ index.upsert (count, flagged chunks, latency)
└─ index.verify
```

Costs use `MODEL_PRICES`, which defaults to Groq's published per-token prices. Prompts are fetched by label (`LANGFUSE_PROMPT_LABEL`) with a TTL cache and linked to their generations. The local definitions are the fallback and can be synced with `python -m scripts.push_prompts`. All tracing calls are wrapped, and `flush()` runs before each streaming response ends.

## Free-tier budgeting

| Limit | How the app stays within it |
|---|---|
| Groq ~8K TPM per model | Client-side sliding-window throttle (`GROQ_TPM_LIMIT`). Context caps (`MAX_CONTEXT_TOKENS`, `MAX_GRADE_CONTEXT_TOKENS`). 2–3 LLM calls per question |
| Groq ~200K TPD per model | Daily-quota 429s become `quota_exhausted` with retry time. Evals judge with a different model and cache everything |
| Pinecone 500 reranks/month | `RERANK_ENABLED`, fused-ranking fallback, `RERANK_COOLDOWN_S` circuit breaker. CI evals run with reranking off |
| Pinecone 100 namespaces/index | 24 h TTL, daily cron, cleanup on every registration |
| Vercel 300 s / 4.5 MB / no state | Resumable ingestion, direct-to-Blob uploads, signed tokens |
