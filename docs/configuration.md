# Configuration reference

Every model ID, limit and tunable is an environment variable. Locally, the backend and evals read `.env` in the repo root, then `backend/.env`. Real environment variables always win over the files. The frontend reads `frontend/.env.local`. On Vercel, set the same names in each project's environment variables (see [deployment.md](deployment.md)).

Templates with all names: [`/.env.example`](../.env.example) and [`/frontend/.env.example`](../frontend/.env.example).

## Backend: required

| Variable | Description |
|---|---|
| `SESSION_SECRET` | HMAC key for session tokens and ingestion cursors. Generate with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`. Required when `APP_ENV=production`. Changing it invalidates all open sessions |
| `GROQ_API_KEY` | Groq API key |
| `PINECONE_API_KEY` | Pinecone API key |
| `BLOB_READ_WRITE_TOKEN` | Read-write token of a **private** Vercel Blob store. Must be the same store the frontend uses |
| `FRONTEND_ORIGINS` | Comma-separated CORS origins, e.g. `https://docchat-web.vercel.app,http://localhost:3000` |
| `CRON_SECRET` | Shared secret for `/api/cron/cleanup`. Vercel Cron sends it automatically when set on the project |

## Backend: optional services

| Variable | Default | Description |
|---|---|---|
| `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` | empty | Enable Langfuse tracing, prompts and feedback. Empty = disabled, and the app still works |
| `LANGFUSE_BASE_URL` | `https://cloud.langfuse.com` | Langfuse host. The default is the EU cloud. Projects created in the US region need `https://us.cloud.langfuse.com`; keys used against the wrong region fail with 401 Unauthorized |
| `LANGFUSE_PROMPT_LABEL` | `production` | Prompt version label fetched at runtime |
| `LANGFUSE_PROMPT_CACHE_TTL_S` | `300` | Prompt cache TTL |
| `LANGFUSE_TRACING_ENABLED` | `true` | Kill switch for tracing |
| `LANGFUSE_FLUSH_TIMEOUT_S` | `4` | Max time spent flushing traces before a response ends |
| `MODEL_PRICES` | built-in Groq prices | JSON `{"model-id": {"input": usd_per_1M, "output": usd_per_1M}}` used for cost estimates |

## Backend: models and LLM budget

| Variable | Default | Description |
|---|---|---|
| `LLM_MODEL` | `openai/gpt-oss-120b` | Rewrite/route, evidence check, spreadsheet planning, answers |
| `VISION_MODEL` | `qwen/qwen3.8-27b` | OCR and image description (Groq preview model) |
| `LLM_REASONING_EFFORT` | `low` | `none`/`default`/`low`/`medium`/`high` for gpt-oss models. Reasoning tokens count toward TPM |
| `GROQ_TPM_LIMIT` | `8000` | Client-side tokens/minute throttle per model |
| `GROQ_TPM_WINDOW_S` | `60` | Window the TPM limit is measured over (Groq defines it per minute) |
| `LLM_STREAM_IDLE_TIMEOUT_S` | `45` | Max wait for the next chunk of a streamed answer |
| `LLM_STREAM_MAX_S` | `150` | Max total duration of one streamed answer (also capped by `CHAT_TIME_BUDGET_S`) |
| `SSE_HEARTBEAT_S` | `15` | Keep-alive comment sent on chat/ingest streams after this much silence (0 = off). Keep it well below the frontend's `NEXT_PUBLIC_STREAM_IDLE_TIMEOUT_S` |
| `CHAT_GRAPH_EVENTS` | `true` | Stream `node` events on `/api/chat`: per-node status, timing and the hand-off each node chose, including the parallel dense and BM25 searches. They drive the live orchestration graph beside the chat. `false` stops them (the step list in each answer still works) |
| `GROQ_MAX_RETRIES` | `4` | Retries for 429 and 5xx responses |
| `GROQ_MAX_WAIT_S` | `45` | Longest single back-off; longer waits return `rate_limited` to the user |
| `GROQ_TIMEOUT_S` | `60` | Per-request timeout |
| `MAX_CONTEXT_TOKENS` | `2500` | Evidence budget for the answer prompt |
| `MAX_GRADE_CONTEXT_TOKENS` | `1800` | Evidence budget for the sufficiency check |
| `MAX_ANSWER_TOKENS` | `900` | Answer length cap |
| `ANSWER_TEMPERATURE` | `0.1` | Sampling temperature for answers |
| `ANSWER_RETRY_ON_CONTRADICTION` | `true` | If the evidence check said the passages answer the question but the model replied `NOT_FOUND`, retry the answer once with that hint (found in live evals: gpt-oss occasionally refuses despite clear evidence) |
| `MAX_HISTORY_MESSAGES` | `6` | Conversation turns used for follow-up rewriting |
| `HISTORY_MESSAGE_MAX_CHARS` | `600` | Each earlier turn is truncated to this in the rewrite prompt |
| `KEYWORD_STOPWORDS` | built-in English list | Comma-separated stop words for the keyword fallback query (replaces the built-in list) |
| `EXTRA_INJECTION_PATTERNS` | empty | JSON list of extra regexes flagged as prompt injection. They are added to the built-in patterns, never replace them. Invalid JSON or regex fails loudly |
| `MAX_QUESTION_CHARS` | `4000` | Longest accepted chat message (`validation_error` above it) |
| `MAX_HISTORY_TURN_CHARS` | `4000` | Client-sent history turns are truncated to this |
| `UNDERSTAND_MAX_TOKENS` / `GRADE_MAX_TOKENS` / `SHEET_PLAN_MAX_TOKENS` | `400` / `300` / `500` | Output caps for the rewrite/route, evidence-check and spreadsheet-plan calls |
| `ASSISTANT_NAME` | `DocChat` | The assistant's name. Used in the answer and persona prompts, and a message that mentions it counts as conversational |
| `ASSISTANT_ROUTE` | `true` | Messages addressed to the assistant itself (greetings, thanks, "who are you?", "what can you do?", requests for its prompt or model) get a short persona reply (route `assistant`) instead of a document search that ends in "not found". On a first question, the rewrite/route call only runs when the message looks conversational, so ordinary first questions still skip it. `false` restores document-only routing |
| `ASSISTANT_MAX_TOKENS` | `300` | Output cap for the persona reply |
| `OCR_MAX_TOKENS` | `2500` | Output cap per vision OCR/description call |
| `GROQ_IMAGE_TOKENS` | `2048` | Input tokens per image assumed by the throttle (Groq's documented figure) |
| `CHAT_TIME_BUDGET_S` | `240` | Deadline for one chat request (Vercel limit is 300 s) |

## Backend: retrieval (Pinecone)

| Variable | Default | Description |
|---|---|---|
| `PINECONE_INDEX_NAME` | `docchat` | Created automatically on first use |
| `PINECONE_CLOUD` / `PINECONE_REGION` | `aws` / `us-east-1` | Starter plan: `aws`/`us-east-1` only |
| `EMBED_MODEL` | `llama-text-embed-v2` | Integrated embedding model (fixed when the index is created) |
| `RERANK_MODEL` | `bge-reranker-v2-m3` | Pinecone Inference reranker |
| `RERANK_ENABLED` | `true` | Switch reranking off entirely |
| `RERANK_COOLDOWN_S` | `900` | Skip reranking this long after a quota/limit error |
| `RETRIEVAL_TOP_K` | `20` | Candidates from each of dense and BM25 |
| `RRF_K` | `60` | RRF constant |
| `FINAL_TOP_K` | `5` | Passages given to the agent |
| `NAMESPACE_PREFIX` | `d` | Upload namespaces are `<prefix>-<unix>-<id>`. Alphanumeric only. Must differ from `EVAL_NAMESPACE_PREFIX` |
| `INDEX_READY_TIMEOUT_S` | `75` | Max wait for new chunks to become searchable, per ingest request |
| `INDEX_POLL_INTERVAL_S` | `1.5` | First poll interval while waiting (backs off to 5 s) |
| `PINECONE_UPSERT_BATCH` | `96` | Documents per upsert, 1–96 (Pinecone's limit with integrated embedding) |

## Backend: storage, limits, chunking

| Variable | Default | Description |
|---|---|---|
| `BLOB_ACCESS` | `private` | Blob access mode used for reads and writes |
| `BLOB_STORE_ID` | derived from token | Store ID used to validate upload URLs |
| `UPLOAD_CLAIM_WINDOW_S` | `900` | Uploads older than this can't be registered |
| `CLEANUP_ON_REGISTER_TIMEOUT_S` | `6` | Time allowed for the opportunistic namespace cleanup on each registration |
| `MAX_FILE_MB` | `10` | Max upload size. Keep in sync with `NEXT_PUBLIC_MAX_FILE_MB` |
| `MAX_OCR_PAGES` | `10` | Max PDF pages without a text layer to OCR. Further pages are skipped with a warning |
| `DATA_TTL_HOURS` | `24` | Session and data lifetime |
| `INGEST_TIME_BUDGET_S` | `200` | Work per ingest request before handing back a `continue` cursor |
| `MAX_SHEET_CELLS` | `200000` | Spreadsheet cells kept (truncation is reported) |
| `SHEET_CACHE_SIZE` | `8` | Structured spreadsheet copies cached in memory per function instance |
| `PDF_HEADING_FONT_RATIO` | `1.18` | A PDF line this much larger than body text is treated as a section heading |
| `OCR_MIN_TEXT_CHARS` | `30` | A PDF page with fewer extractable characters is OCR'd |
| `OCR_IMAGE_MAX_PX` | `1600` | Longest side of images sent to the vision model |
| `OCR_TIME_RESERVE_S` | `75` | Resume in a new request if less time than this remains before an OCR page |
| `MAX_IMAGE_PIXELS` | `40000000` | Decompression-bomb guard |
| `ZIP_MAX_ENTRIES` / `ZIP_MAX_UNCOMPRESSED_MB` / `ZIP_MAX_RATIO` | `5000` / `200` / `200` | DOCX/XLSX zip-bomb guards |
| `CHUNK_TARGET_TOKENS` / `CHUNK_OVERLAP_TOKENS` / `CHUNK_MAX_TOKENS` | `500` / `60` / `800` | Chunk sizing (estimated tokens) |
| `APP_ENV` | `development` | `production` enforces `SESSION_SECRET` |

## Evals

| Variable | Default | Description |
|---|---|---|
| `LANGSMITH_API_KEY` | empty | Enables dataset sync and experiments. Empty = local results only |
| `LANGSMITH_ENDPOINT` | `https://api.smith.langchain.com` | LangSmith API URL |
| `EVAL_DATASET_NAME` | `docchat-eval-v1` | LangSmith dataset name |
| `JUDGE_MODEL` | `openai/gpt-oss-20b` | DeepEval judge (separate Groq quota from `LLM_MODEL`) |
| `JUDGE_MAX_TOKENS` | `1500` | Output cap per judge call |
| `EVAL_SLEEP_S` | `1.0` | Pause between questions on top of the throttle |
| `EVAL_ITEM_TIMEOUT_S` | `300` | Watchdog per question. A timed-out question is skipped and the run is marked incomplete, which fails the gate |
| `EVAL_K` | `5` | Cut-off for hit rate and MRR |
| `EVAL_NAMESPACE_PREFIX` | `eval` | Eval corpus namespaces (never touched by cleanup) |
| `EVAL_CACHE_DIR` | `evals/.cache` | Cache for ingest manifests, retrieval, answers and judge scores |

Gate thresholds are in [`evals/thresholds.json`](../evals/thresholds.json).

## Frontend

| Variable | Where used | Description |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | browser (inlined at build) | Backend URL, e.g. `https://docchat-api.vercel.app` |
| `NEXT_PUBLIC_MAX_FILE_MB` | browser (inlined at build) | Client-side size check (default `10`) |
| `BLOB_READ_WRITE_TOKEN` | server route `/api/blob/upload` | Signs client uploads (same private store as the backend) |
| `BLOB_TTL_DAYS` | server route | Blob's own expiry for uploads in whole days (default `1`; `0` disables) |
| `NEXT_PUBLIC_MAX_QUESTION_CHARS` | browser | Composer length limit (default `4000`; keep in line with `MAX_QUESTION_CHARS`) |
| `NEXT_PUBLIC_HISTORY_TURNS` | browser | Earlier turns sent with each question (default `6`; keep in line with `MAX_HISTORY_MESSAGES`) |
| `NEXT_PUBLIC_MAX_INGEST_CALLS` | browser | Ingest resume calls before reporting "too slow" (default `30`) |
| `NEXT_PUBLIC_MULTIPART_THRESHOLD_MB` | browser | Uploads above this size use Blob multipart upload (default `4`) |
| `NEXT_PUBLIC_STORED_MESSAGES` | browser | Messages kept in `sessionStorage` for reload recovery (default `60`) |
| `NEXT_PUBLIC_STREAM_IDLE_TIMEOUT_S` | browser | Abort a chat/ingest stream that has sent nothing, not even a heartbeat, for this long and show "The server stopped responding" with Retry (default `60`) |
| `NEXT_PUBLIC_GRAPH_PANEL_OPEN` | browser | Show the live orchestration graph beside the chat when a chat starts on a wide screen (default `true`). The header's Graph button toggles it either way. On phones it always starts closed |

`NEXT_PUBLIC_*` values are inlined at build time, so redeploy after changing them.

## Deployment tooling (scripts only, never deployed)

| Variable | Default | Description |
|---|---|---|
| `VERCEL_TOKEN` | empty | Vercel token for `scripts/vercel_setup.sh` and `scripts/deploy.sh` (non-interactive CLI) |
| `VERCEL_SCOPE` | token default | Team slug to deploy under |
| `VERCEL_API_PROJECT` / `VERCEL_WEB_PROJECT` | `docchat-api` / `docchat-web` | Vercel project names |
| `VERCEL_API_URL` / `VERCEL_WEB_URL` | `https://<project>.vercel.app` | Public URLs used for `NEXT_PUBLIC_API_BASE_URL` and `FRONTEND_ORIGINS` |

## Deliberately fixed in code

Only two things are not settings, because changing them through deploy config would be unsafe or impossible:

| Value | Where | Why it is fixed |
|---|---|---|
| Built-in injection, citation and tag patterns | `app/security/guardrails.py`, `app/agent/graph.py` | Security and format rules belong in code review. More injection patterns can be **added** with `EXTRA_INJECTION_PATTERNS` |
| Index schema (`chunk_text` with full-text search + embed) | `app/retrieval/pinecone_store.py` | Fixed when the index is created. The embedding model is configurable (`EMBED_MODEL`); a different schema needs a new `PINECONE_INDEX_NAME` |

The Pydantic size ceilings in `app/api/schemas.py` are hard safety caps. The configurable limits (`MAX_QUESTION_CHARS`, `MAX_HISTORY_TURN_CHARS`, `MAX_HISTORY_MESSAGES`) apply below them.

A unit test (`backend/tests/test_config_documented.py`) fails if any setting is missing from `.env.example`, this page, or the in-app handbook (`frontend/src/app/docs/_content.tsx`). It also fails if the handbook names a setting that no code reads, or if its default tables disagree with `app/config.py` or the frontend fallbacks.
