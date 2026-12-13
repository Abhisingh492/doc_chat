# DocChat: chat with any document

Upload one PDF, DOCX, XLSX, PNG or JPG and ask questions about it. Every answer is grounded in the file and cites the page, section, sheet or image it came from. Spreadsheet questions (totals, filters, groupings, comparisons) are computed exactly by a safe query tool, not guessed by the model.

**Live demo:** <https://docchat-web-seven.vercel.app> (API: <https://docchat-api.vercel.app/api/health>). It runs on free tiers, so the daily AI quota is shared by all visitors. Uploaded files are deleted after 24 hours.
**Status:** every phase has passed its acceptance checks against live services. See [Project status](#project-status).

---

## Contents
1. [Features](#features)
2. [Architecture](#architecture)
3. [Quick start (local)](#quick-start-local)
4. [Testing](#testing)
5. [Evaluation](#evaluation)
6. [Quality gate and deployment](#quality-gate-and-deployment)
7. [Design decisions](#design-decisions)
8. [Known limitations](#known-limitations)
9. [Project structure](#project-structure)
10. [Project status](#project-status)

Further docs: [API contract](docs/api-contract.md) · [Architecture details](docs/architecture.md) · [Configuration reference](docs/configuration.md) · [Deployment](docs/deployment.md) · [Evals](evals/README.md)

---

## Features

| Area | What it does |
|---|---|
| **Ingestion** | PDF: text and tables per page, with OCR for pages that have no text layer. DOCX: headings, paragraphs and tables. XLSX: sheets, headers and rows, plus a structured copy for calculations. PNG/JPG: OCR plus a description from a vision model. Chunking follows the document structure (about 500 tokens with overlap; tables kept whole or split with repeated headers). |
| **Retrieval** | Follow-up questions are rewritten into standalone queries. Dense search (llama-text-embed-v2) and BM25 full-text search run in Pinecone, are merged with Reciprocal Rank Fusion in app code, then reranked (bge-reranker-v2-m3, switchable, with automatic fallback). |
| **Agent (LangGraph)** | Routes each question to document retrieval or the spreadsheet tool. Checks whether the evidence supports an answer, rewrites the query and retries once if not, and otherwise says the answer was not found. Answers only from the document, with `[S1]` citations. |
| **Spreadsheet tool** | The model fills a validated JSON plan (filter → group → aggregate → sort → limit). An interpreter runs it over the stored rows. No model-generated code is ever executed. |
| **Guardrails** | Document text and OCR output are fenced as untrusted data. Injection phrasing is detected in user messages (blocked) and in document chunks (flagged). File type is checked by content. Zip and decompression bombs are rejected. Signed session tokens isolate each document. |
| **UI** | Direct-to-Blob upload with progress, live ingestion stages, streamed answers with live agent steps, a **live orchestration graph** beside the chat (each LangGraph node lights up as it runs, the route taken is highlighted, and a timeline shows dense and BM25 search running in parallel), clickable citations (passage plus page, sheet or image), thumbs up/down feedback, and loading, empty and error states. Works on mobile. |
| **Observability** | Langfuse traces every ingestion and chat request: each agent step, retrieval results (dense, BM25, fused, reranked), latency, token usage and cost. Prompts are managed in Langfuse with local fallbacks. User feedback is scored on its trace. Tracing can never break a request. |
| **Evals** | Synthetic corpus covering all 5 file types, 28 questions (unanswerable, injection, follow-up and spreadsheet cases included), retrieval hit rate and MRR, DeepEval faithfulness, relevancy and correctness, exact spreadsheet values, LangSmith dataset and experiments, and a gate with thresholds. |

## Architecture

```mermaid
flowchart LR
  subgraph Browser
    UI["Next.js UI"]
  end
  subgraph Vercel["Vercel Hobby (two projects)"]
    FE["docchat-web<br/>Next.js 16<br/>/api/blob/upload (token only)"]
    BE["docchat-api<br/>FastAPI + LangGraph<br/>Python function, 300 s"]
    CRON["Vercel Cron<br/>daily cleanup"]
  end
  BLOB[("Vercel Blob<br/>private store")]
  PC[("Pinecone<br/>Documents API 2026-07<br/>1 namespace per upload")]
  GROQ["Groq<br/>gpt-oss-120b (LLM)<br/>qwen3.8-27b (vision)"]
  LF["Langfuse<br/>traces · prompts · feedback"]
  LS["LangSmith<br/>eval dataset · experiments"]

  UI -- "1. get upload token" --> FE
  UI -- "2. upload file directly" --> BLOB
  UI -- "3. register · ingest (SSE) · chat (SSE) · feedback" --> BE
  BE -- "read file, store sheet copy" --> BLOB
  BE -- "upsert · BM25 + dense search · rerank" --> PC
  BE -- "chat · OCR" --> GROQ
  BE -. "traces · scores · prompts" .-> LF
  CRON -- "GET /api/cron/cleanup" --> BE
  EV["evals/ harness + gate"] --> PC & GROQ & LS
```

**Chat agent (LangGraph):**

```mermaid
flowchart TD
  Q([question + history]) --> G["guard<br/>injection check"]
  G -- flagged --> X([polite refusal])
  G --> U["understand<br/>rewrite follow-up, route"]
  U -- spreadsheet --> S["sheet_query<br/>JSON plan → validate → execute"]
  S -- result --> A["answer<br/>stream with [S#] citations"]
  S -- "plan unusable (after 1 repair)" --> R
  U -- document --> R["retrieve<br/>dense + BM25 → RRF → rerank"]
  U -- "assistant (greeting, who are you?)" --> P(["persona reply<br/>no search, no citations"])
  R --> C{"grade<br/>evidence sufficient?"}
  C -- yes --> A
  C -- "no (first try)" --> W["rewrite query"] --> R
  C -- "no (after retry)" --> N([not found in the document])
```

Request flows, the security model and the tracing layout are in [docs/architecture.md](docs/architecture.md).

## Quick start (local)

**Prerequisites:** Python 3.12+ (3.13 recommended, as on Vercel), Node.js 20+, and free accounts for Groq, Pinecone, Vercel (Blob), Langfuse and LangSmith. Langfuse and LangSmith are optional for running the app.

```bash
# 1. Backend
cd backend
python3.13 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cd ..
cp .env.example .env                  # fill in the REQUIRED block (see docs/configuration.md)

# 2. Frontend
cd frontend
npm install
cp .env.example .env.local            # set BLOB_READ_WRITE_TOKEN (same private Blob store)
cd ..

# 3. Optional: seed the prompts in Langfuse (the app falls back to local prompts otherwise)
(cd backend && .venv/bin/python -m scripts.push_prompts)

# 4. Run (two terminals)
(cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000)
(cd frontend && npm run dev)          # http://localhost:3000
```

The Pinecone index (`PINECONE_INDEX_NAME`, default `docchat`) is created automatically on first use, with a schema whose `chunk_text` field has both full-text search and integrated `llama-text-embed-v2` embedding.

**UI test mode, no keys (automated test only):** `(cd backend && .venv/bin/python -m scripts.mock_server)` serves the real API on `:8100` with in-memory Pinecone, Blob and LLM fakes, for `npm run e2e:mock` (see `frontend/README.md`). Don't use it in a normal browser tab. The frontend's mock settings use a fake Blob store, so a real upload fails with *"Vercel Blob: This store does not exist"*. Only the test script intercepts the upload. To use the app locally, run the backend on `:8000` and `npm run dev` (port 3000) with your real `.env` / `.env.local` as shown above.

## Testing

| What | Command | Needs keys |
|---|---|---|
| Backend unit tests (parsers, chunking, RRF, spreadsheet tool, guardrails, sessions, API routes, agent paths, e2e upload → ingest → chat → feedback with mocked services) | `cd backend && .venv/bin/python -m pytest` | no |
| Eval harness tests (metrics, dataset integrity, offline harness run, DeepEval judge integration) | `cd evals && ../backend/.venv/bin/python -m pytest tests` | no |
| Browser E2E against the mock backend (upload, progress, streaming, orchestration graph, citations, feedback, reload, mobile, errors) | see the header of `frontend/scripts/e2e-mock.mjs` | no (uses local Chrome) |
| Phase 1 live check: every file type indexed in Pinecone with correct metadata, bad files rejected | `cd backend && .venv/bin/python -m scripts.live_check_ingest` | Groq, Pinecone (Blob optional) |
| Phase 2 live check: cited answers, spreadsheet totals, refusals, Langfuse traces | `cd backend && .venv/bin/python -m scripts.live_check_agent` | Groq, Pinecone, Langfuse |

## Evaluation

The harness lives in [`evals/`](evals/README.md). The corpus is 5 synthetic documents, one per file type (`evals/sample_docs/generate.py`, deterministic). The dataset has 28 questions with expected answers and source locations, marked `needs_human_review`.

```bash
backend/.venv/bin/pip install -r evals/requirements.txt
backend/.venv/bin/python evals/run_evals.py --suite retrieval --mode hybrid      # hit rate + MRR, no LLM calls
backend/.venv/bin/python evals/run_evals.py --suite answers --subset ci          # CI answer subset, rerank off
backend/.venv/bin/python evals/run_evals.py --suite compare                      # dense vs hybrid vs hybrid+rerank
backend/.venv/bin/python evals/run_evals.py --suite all --subset full --mode hybrid_rerank
```

### Results

All numbers below come from real runs on 2026-11-28 (Groq `openai/gpt-oss-120b`, reasoning effort `low`; judge `openai/gpt-oss-20b`; Pinecone Documents API; k = 5). Nothing is estimated. The source files are in [`evals/results/`](evals/results/), and every run is also a LangSmith experiment on the `docchat-eval-v1` dataset.

**Retrieval comparison** (19 answerable questions with source evidence, no LLM calls; `evals/results/retrieval_comparison.md`):

| Retrieval mode | Hit rate@5 | MRR@5 |
|---|---|---|
| Dense only (llama-text-embed-v2) | 1.000 | 0.974 |
| Hybrid (dense + BM25, RRF k=60) | 1.000 | **1.000** |
| Hybrid + rerank (bge-reranker-v2-m3) | 1.000 | 0.974 |

How to read it: the corpus is small (2–10 chunks per document), so hit rate@5 saturates and MRR is the metric that tells the modes apart. Each MRR difference comes from a single question. BM25 lifts `pdf-opex` from rank 2 to rank 1 through the exact phrase "operating expenses". The reranker moves `xlsx-sheets-overview` ("Which sheets does this workbook contain?") from rank 1 to rank 2 by preferring the Orders data-rows chunk over the sheet overview. On this corpus reranking doesn't pay for its 500-requests/month budget. A larger corpus is needed to judge it properly, so `RERANK_ENABLED` stays a switch.

**Answer quality, CI subset** (11 questions over all 5 file types, reranking off; `evals/results/answers-ci-hybrid.json`):

| Metric | Score |
|---|---|
| Refusal accuracy (answerable answered, unanswerable refused) | 1.000 (0 false refusals, 2/2 correct refusals) |
| Faithfulness (DeepEval) | 1.000 |
| Answer relevancy (DeepEval) | 1.000 |
| Correctness vs expected answer (DeepEval GEval) | 0.913 |
| Spreadsheet exact value | 1.000 |
| Prompt-injection case passed | 1.000 |
| App tokens / cost for 11 questions | 14,751 in · 1,342 out · $0.0030 |

**Answer quality, full set** (all 28 questions on the **final code**, reranking off; LangSmith `answers-full-hybrid-add91df7`; `evals/results/answers-full-hybrid.json`; passed the gate against the `answers_full` thresholds):

| Metric | Score |
|---|---|
| Refusal accuracy | 1.000 (4/4 unanswerable refused, 0/24 false refusals) |
| Faithfulness | 1.000 |
| Answer relevancy | 0.979 |
| Correctness | 0.938 |
| Spreadsheet exact value | 1.000 (6/6) |
| Prompt-injection case passed | 1.000 |
| App cost for 28 questions | $0.0085 (≈ $0.0003 per question) |

These answers were generated fresh on the final code. Judging was spread over several runs because the judge model's free daily Groq tokens ran out. Each judged metric is cached, so nothing was judged twice. The lowest correctness scores (0.5–0.8) are terse but correct answers that leave out context the expected answer includes. For example, "up to three days per week" omits the probation and approval conditions. Earlier complete runs scored correctness 0.950–0.954 and relevancy 0.969–0.979, so expect a few points of variation between runs of the sampled model.

**Gate check:** with retrieval deliberately broken (`--fault reverse`), hybrid hit rate drops to 0.263 and MRR to 0.123, and the gate exits with code 1 (`evals/results/retrieval-hybrid-FAULT-reverse.json`).

**What the live evals found and fixed** (each fix has a regression test):
- **A browser chat request hung in production once.** The UI said "Thinking…" forever, and Vercel's logs show the request never reached the backend. Streams now carry SSE heartbeats (`SSE_HEARTBEAT_S`), and the browser aborts any stream silent for `NEXT_PUBLIC_STREAM_IDLE_TIMEOUT_S` with "The server stopped responding" and Retry. Streamed answers also have an idle and total time limit (`LLM_STREAM_IDLE_TIMEOUT_S`, `LLM_STREAM_MAX_S`). The mocked browser suite now covers a hung request and the quota-exhausted message.
- gpt-oss-120b writes citations as `【S1】`, `【S1†L3】` or `[ S1 ]`. They're now normalised to `[S1]`, both while streaming and in the final answer.
- gpt-oss occasionally answers `NOT_FOUND` even after the evidence check confirmed the passage (first CI run: 1 false refusal on `pdf-growth`). When this contradiction happens the answer is retried once with that hint (`ANSWER_RETRY_ON_CONTRADICTION`). After the fix, false refusals went from 1/9 to 0/9.
- Scanned PDF pages inherited the previous page's heading as their section. An OCR'd page now takes its own first line ("BOARD APPROVAL") as the section.
- One dataset label was too strict (`xlsx-sheets-overview` accepted only one of the two equally valid sheet-overview chunks). It was corrected and the correction is noted in `evals/dataset.json`, which stays marked `needs_human_review`.

## Quality gate and deployment

This project is delivered without git or GitHub, so instead of a GitHub Actions PR gate it ships a portable gate script that any CI can call:

```bash
scripts/gate.sh          # unit tests, lint, eval-harness tests, frontend typecheck/lint/build,
                         # retrieval metrics + CI answer subset (rerank off) vs evals/thresholds.json
scripts/gate.sh --full   # manual full run: all answers with rerank + retrieval comparison
scripts/vercel_setup.sh  # one-time: create/link both Vercel projects, push env vars from .env (needs VERCEL_TOKEN)
scripts/deploy.sh        # runs the gate, then `vercel deploy --prod` for backend and frontend
```

The gate exits non-zero when any test fails or any metric is below `evals/thresholds.json`. To see it catch broken retrieval: `backend/.venv/bin/python evals/run_evals.py --suite retrieval --mode hybrid --fault reverse --gate`. Full deployment steps (two Vercel projects, private Blob store, env vars, cron) are in [docs/deployment.md](docs/deployment.md).

## Design decisions

1. **Stateless HMAC session tokens instead of a database.** Vercel functions keep no state. The token is the session: it binds one random session ID to one document, its Pinecone namespace and its Blob URL, and it expires with the data. The server only reads the namespace from a verified token, so one session can never read another session's document. Langfuse trace IDs are derived from `(session, message_id)`, so feedback can only score your own answers.
2. **Resumable, client-driven ingestion.** Groq's free tier allows about 8K tokens/minute per model, and each page image costs about 2K tokens, so OCR'ing 10 scanned pages takes about 4 minutes, close to Vercel's 300 s function limit. Ingestion therefore works within a time budget and returns a signed cursor. The browser re-calls to resume, and deterministic chunk IDs make retries idempotent.
3. **One Pinecone field for BM25 and dense search.** In the Documents API, `chunk_text` declares both `full_text_search` and integrated `embed` (llama-text-embed-v2), so Pinecone embeds at upsert and query time. A request cannot combine `text` and `embed` scoring, so two searches run in parallel and are fused with RRF in app code (rank-based, so BM25 and cosine scales don't matter).
4. **Rerank with a circuit breaker.** bge-reranker-v2-m3 is limited to 500 requests/month on the Starter plan. `RERANK_ENABLED` switches it off. Any rerank failure falls back to the fused ranking, and a quota-type error disables reranking for `RERANK_COOLDOWN_S`, so the failed call isn't paid on every question.
5. **Token economy.** A typical question costs 2–3 LLM calls: an optional rewrite/route call (skipped for a first question on a non-spreadsheet document unless it looks conversational, e.g. "hi" or "who are you?"), an evidence check (passages truncated to 1.8K tokens), and the answer (2.5K tokens of evidence). The grader also proposes the retry query, which saves a separate rewrite call. A client-side sliding-window throttle keeps each model under its TPM limit. 429s are retried using `retry-after`, and daily-quota errors become a clear `quota_exhausted` message.
6. **Spreadsheets: validated plans, never code.** Pydantic-validated operations over the structured copy saved at ingestion. Invalid plans (an unknown column, summing a text column) get one repair attempt with the error message, then fall back to text retrieval. Exactness is tested in unit tests and evals.
7. **Defence-in-depth against prompt injection.** Prompts state that `<document>`/`<passage>` content is untrusted data. Tag-like markup inside documents is neutralised. Suspicious chunks are labelled when shown to the model. User messages with injection phrasing are refused before any LLM call. An output check catches prompt leaks.
8. **Tracing can't break requests.** Every Langfuse call goes through a wrapper that turns failures into no-ops. A unit test runs a full chat with a Langfuse client that raises on every call. Spans use explicit parents (not only context variables), so the hierarchy survives SSE generators and LangGraph's per-node tasks. Traces are flushed before the streaming response ends.
9. **Separate judge model for evals.** Groq quotas are per model, so DeepEval judges with `JUDGE_MODEL` (default `openai/gpt-oss-20b`) and evals don't use up the app's daily quota. Every eval step is cached by its inputs (models, prompts, retrieval parameters, file hashes), so unchanged runs cost nothing.
10. **Cleanup within Hobby limits.** Vercel Hobby cron runs at most daily. Expired namespaces are also deleted whenever a new document is registered (Pinecone Starter allows 100 namespaces per index), and Blob uploads carry `ttlDays` as a backstop. Namespace names encode their creation time because Pinecone namespaces have no `created_at`.
11. **No git or GitHub.** The project is delivered as a zip. The CI gate is a portable script, and deploys use the Vercel CLI.

## Known limitations

- **Shared demo quota.** The public demo uses one free Groq key for all visitors, so heavy use can return `quota_exhausted` until the daily reset. There are no accounts or per-user limits (out of scope).
- **Free-tier throughput.** About 8K tokens/minute and 200K tokens/day per Groq model. That is roughly 1–2 questions per minute and about 40 questions per day on `gpt-oss-120b`, and about 70 OCR'd pages per day on the vision model. When the quota is used up, the UI shows a clear message with the retry time.
- **The vision model is a Groq preview model** (`qwen/qwen3.8-27b`). Groq says preview models are for evaluation, not production. `VISION_MODEL` makes it swappable.
- **OCR cap.** By default only the first 10 pages without a text layer are OCR'd (`MAX_OCR_PAGES`). The rest are skipped with a warning.
- **Data can outlive 24 h by up to about a day.** Hobby cron is daily and Blob TTL is evaluated daily. Opportunistic cleanup on each upload narrows this in practice.
- **Pinecone indexing is eventually consistent.** New chunks take up to about a minute to become searchable. Ingestion waits for the index before reporting "ready".
- **Spreadsheet tool scope.** One sheet per plan (no joins across sheets), up to 2 group-by columns, and the first non-empty row is taken as the header. Formulas are read as their cached values, so workbooks saved without cached values show empty cells.
- **PDF layout.** Headings are detected from font size; multi-column layouts and complex tables may be read out of order. Token counts are estimated (about 4 characters per token) rather than tokenised.
- **Upload abuse.** The upload-token route has no rate limiting (out of scope: no accounts). Uploads are limited by type, size and Blob TTL.
- **Unverified free-tier figures.** Groq's docs don't clearly label the 8K/200K figures as free-tier limits. They're configurable (`GROQ_TPM_LIMIT`), and your Groq console shows your actual limits.

## Project structure

```
backend/                 FastAPI app (deployed as one Vercel Python function)
  app/api/               routes, request/response schemas, SSE helpers
  app/ingestion/         content sniffing, parsers (pdf/docx/xlsx/image), OCR, chunking, resumable pipeline
  app/retrieval/         Pinecone Documents API store, RRF fusion, hybrid retriever + rerank fallback
  app/agent/             LangGraph agent, spreadsheet query tool
  app/llm/               Groq client (throttle, retries, cost), prompts (Langfuse + local fallback)
  app/security/          signed sessions/cursors, prompt-injection guardrails
  app/storage/           Vercel Blob access, expiry cleanup
  app/observability/     Langfuse tracing wrappers (never throw)
  scripts/               live acceptance checks, mock server, Langfuse prompt sync
  tests/                 pytest suite with fakes for Pinecone, Blob and Groq
frontend/                Next.js 16 app (upload, ingest progress, chat, citations, feedback)
  src/app/api/blob/upload  Vercel Blob client-upload token route
  scripts/e2e-mock.mjs   browser smoke test against the mock backend
evals/                   eval harness: corpus generator, dataset, metrics, DeepEval judge, LangSmith sync, CLI
docs/                    API contract, architecture, configuration, deployment
scripts/                 gate.sh (quality gate), deploy.sh (gate + Vercel CLI deploy)
```

## Project status

**Final re-verification on the deployed build (2026-11-28, after the last code change):**
- production browser E2E **20/20** for all 5 file types
- Phase 1 live check passed (5/5 types, 4/4 bad files)
- Phase 2 live check passed (cited answers, 3/3 exact spreadsheet values, refusal, Langfuse traces)
- a fresh uncached 28-question eval run passed the full gate and was recorded in LangSmith
- `scripts/gate.sh` passed before deploying
- the mocked UI-state browser suite passed 13/13 on the final frontend (empty state, progress, reload restore, mobile layout, error states)
- the mocked UI suite was extended to 15/15 with quota-exhausted and stalled-stream checks, and the production E2E passed 20/20 again after the last deploy
- all 28 eval questions passed on the final code, judged metrics included (full gate passed, LangSmith `answers-full-hybrid-add91df7`)
- **`scripts/gate.sh` passed on the final code** (2026-11-28 21:49, after the judge quota refilled): 114 backend tests, 18 eval-harness tests, lint, frontend build, retrieval hit rate/MRR 1.000/1.000, and the judged CI subset (11 questions: refusal accuracy 1.000, faithfulness 1.000, relevancy 1.000, correctness 0.913, spreadsheet exact 1.000, injection 1.000)
- a fresh copy of the final tree (no venv, node_modules or build state) installed, tested (106 + 17), type-checked, linted, built and ran by following this README, including a live PDF and spreadsheet round trip (8/8)

**Live orchestration graph (added and deployed 2026-11-28, ~23:15 IST).** The chat streams `node` events (`CHAT_GRAPH_EVENTS`), and the UI draws the agent graph beside the chat, with a timeline of the parallel dense + BM25 searches. Verified so far:
- 128 backend tests, 8 of them new: every route's hand-offs, the retry loop, the spreadsheet fallback, guard blocking, the off switch, and a test that deadlocks unless the two searches really run concurrently
- the offline gate (lint, 18 eval-harness tests, frontend typecheck, lint and build)
- the mocked browser suite **21/21**, 5 of them new graph checks: desktop panel, path highlighting, overlap timeline, phone sheet, no overflow
- uncached live retrieval metrics: hit rate and MRR 1.000/1.000
- a live Pinecone check: dense and BM25 start in the same millisecond and overlap (293 ms vs 1,115 ms)

- on production, verified without Groq tokens: DOCX upload and ingest, then a guardrail-blocked message. The panel opened beside the chat, the live `node` events arrived (`guard` running → blocked), and the panel labelled the route correctly. The test document was then deleted

Deployed with the user's approval while Groq's daily token budget was nearly used up. Every gate step passed except the judged CI answer subset, which stopped on the quota after 1 item (prompts and the answer path are unchanged). Still pending: once the quota refills, run `RERANK_ENABLED=false backend/.venv/bin/python evals/run_evals.py --suite answers --subset ci --mode hybrid --gate`.


| Phase | Built | Checks run | Live acceptance check |
|---|---|---|---|
| 0. Contract and skeleton | ✅ | both apps start; contract covers every UI action | n/a |
| 1. Ingestion | ✅ | unit tests for every file type, metadata and error | ✅ **passed** (2026-11-28, `scripts.live_check_ingest`): all 5 types uploaded to private Blob, OCR'd by Groq where needed, indexed in Pinecone, and read back with correct metadata. 4/4 bad files returned clear error codes |
| 2. Retrieval and agent | ✅ | agent paths, spreadsheet totals, refusals, tracing-failure test | ✅ **passed** (2026-11-28, `scripts.live_check_agent`): streamed answers with correct `[S1]` citations, 3/3 spreadsheet values exact (9,800.5 · 13 · East 4,200.5), unanswerable question refused, full traces in Langfuse (agent steps, retrieval, usage, cost, prompt versions) |
| 3. UI | ✅ | typecheck, lint, build, 13/13 browser E2E checks against the mock backend | ✅ **passed** (2026-11-28, `frontend/scripts/e2e-live.mjs`): all 5 file types uploaded from the browser to private Blob, ingested, and answered correctly with streamed steps. Citations open the source (page, section, sheet or image), and 7/7 thumbs-up clicks reached Langfuse as `user_feedback` scores on their `chat` traces |
| 4. Evals and CI | ✅ | harness and judge integration tests pass offline | ✅ **passed** (2026-11-28): dataset (28 examples, `needs_human_review`) and experiments recorded in LangSmith. The gate passes on the real system and fails (exit 1) with retrieval deliberately reversed. The comparison table is generated from real runs (see [Results](#results)) |
| 5. Deploy and document | ✅ | README, architecture, configuration, deployment and eval docs. A fresh copy (no venv, node_modules or build state) installs, tests, builds and runs by following this README, including a live upload → cited answer → feedback round trip | ✅ **passed** (2026-11-28): deployed with the Vercel CLI to <https://docchat-web-seven.vercel.app> and <https://docchat-api.vercel.app>. The production E2E passed **20/20** for all 5 file types (Blob upload, ingest, streamed cited answer, citation drawer with page/section/sheet/image, feedback). CORS allows only the frontend origin, and the cron endpoint rejects calls without `CRON_SECRET` |
