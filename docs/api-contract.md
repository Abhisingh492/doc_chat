# API contract

Version: 1 (Phase 0). The backend is a FastAPI app (`backend/`). The frontend is a Next.js app (`frontend/`) that owns one route of its own, the Vercel Blob upload-token exchange.

- Backend base URL: `NEXT_PUBLIC_API_BASE_URL` (local: `http://localhost:8000`).
- All request and response bodies are JSON, except the two streaming endpoints (Server-Sent Events) and the file download.
- Document-scoped endpoints need `Authorization: Bearer <session_token>`. The token is issued when a document is registered. It is an HMAC-signed, expiring capability bound to exactly one document and one Pinecone namespace. The server never takes a namespace or document location from the client, so one session cannot read another session's document.

## UI action → endpoint map

| UI action | Endpoint(s) |
|---|---|
| Load limits for client-side validation | `GET /api/config` |
| Pick a file and upload it with a progress bar | `POST /api/blob/upload` (frontend route, Blob token) then a direct browser → Blob upload |
| Start processing the uploaded file | `POST /api/documents` |
| Show ingestion progress | `POST /api/documents/{id}/ingest` (SSE), re-called with `cursor` on `continue` |
| Restore a chat after page refresh | `GET /api/documents/{id}` |
| Ask a question and watch steps and tokens stream | `POST /api/chat` (SSE) |
| Click a citation | Data comes in the `citations` event. Image documents also use `GET /api/documents/{id}/file` |
| Thumbs up / down | `POST /api/feedback` |
| Upload a new file (starts a new chat) | `DELETE /api/documents/{old_id}`, then the upload flow again |
| See "quota used up" message | `error` event / response with code `quota_exhausted` |
| Scheduled cleanup (not a UI action) | `GET /api/cron/cleanup` (Vercel Cron) |

## Errors

Every non-2xx JSON response has this shape. Errors that happen during a stream are sent as an `error` event with the same `error` object as its data.

```json
{ "error": { "code": "file_too_large", "message": "Files can be at most 10 MB.", "retry_after_s": null } }
```

| Code | HTTP | Meaning |
|---|---|---|
| `validation_error` | 422 | Request body failed validation |
| `unsupported_file_type` | 415 | Not PDF, DOCX, XLSX, PNG or JPG, judged by file content |
| `file_type_mismatch` | 415 | Extension says one type, content says another |
| `file_too_large` | 413 | Over `MAX_FILE_MB` |
| `empty_file` | 400 | Zero bytes, or no extractable text after parsing and OCR |
| `unreadable_file` | 400 | Corrupt, encrypted or otherwise unparseable |
| `invalid_upload` | 400 | Blob URL not from this app's store, or the upload is too old to claim |
| `invalid_session` | 401 | Missing, malformed or tampered token, or token for another document |
| `session_expired` | 401 | Token past its expiry (`DATA_TTL_HOURS`) |
| `not_found` | 404 | Document data no longer exists (expired or deleted) |
| `not_ready` | 409 | Chat called before ingestion finished |
| `rate_limited` | 429 | Groq per-minute limit still hit after retries. `retry_after_s` set |
| `quota_exhausted` | 429 | Groq daily quota used up. `retry_after_s` set when known |
| `upstream_error` | 502 | Pinecone, Groq or Blob failed |
| `internal_error` | 500 | Unexpected server error |

## Endpoints

### `POST /api/blob/upload` (frontend, Next.js route)

This is the Vercel Blob client-upload token exchange, handled by `handleUpload` from `@vercel/blob/client`. The browser calls `upload(pathname, file, { access: 'private', handleUploadUrl: '/api/blob/upload', multipart: true, onUploadProgress })`, so file bytes never go through a Vercel function and the 4.5 MB body limit does not apply.

The route's `onBeforeGenerateToken`:
- allows only `application/pdf`, DOCX, XLSX, `image/png` and `image/jpeg` content types
- sets `maximumSizeInBytes` to `MAX_FILE_MB`
- sets `addRandomSuffix: true`
- requires pathnames under `uploads/`

### `GET /api/health`

`200 {"status": "ok", "version": "0.1.0", "services": {"groq": true, "pinecone": true, "blob": true, "langfuse": false}}`. Each service value means "configured", not "reachable".

### `GET /api/config`

```json
{
  "max_file_mb": 10, "max_ocr_pages": 10, "data_ttl_hours": 24,
  "accepted_extensions": [".pdf", ".docx", ".xlsx", ".png", ".jpg", ".jpeg"],
  "accepted_mime_types": ["application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "image/png", "image/jpeg"],
  "rerank_enabled": true
}
```

### `POST /api/documents`

Registers an uploaded blob and starts a new chat session.

The server checks that:
- the URL belongs to this app's Blob store, under `uploads/`
- the blob was uploaded within `UPLOAD_CLAIM_WINDOW_S`
- its size is ≤ `MAX_FILE_MB`
- the extension is supported. Content sniffing happens at ingest, because the bytes are needed for it.

It also deletes any expired namespaces and blobs it finds, so the Pinecone 100-namespace limit is respected between daily cron runs.

Request:
```json
{ "blob_url": "https://<store>.private.blob.vercel-storage.com/uploads/report-a1b2.pdf", "filename": "report.pdf", "size_bytes": 482113, "content_type": "application/pdf" }
```
`201` response:
```json
{ "document_id": "k3f9x2...", "session_token": "<opaque>", "filename": "report.pdf", "file_type": "pdf", "status": "uploaded", "expires_at": "2026-11-28T18:00:00Z" }
```
`file_type` is one of `pdf | docx | xlsx | png | jpg`.

### `POST /api/documents/{document_id}/ingest` (SSE)

Header `Authorization: Bearer <session_token>`. Body: `{"cursor": null}` on the first call.

This endpoint downloads, sniffs, parses, OCRs, chunks and indexes the document, then waits until Pinecone can search it. Each request works for at most `INGEST_TIME_BUDGET_S`. If the work is not finished (usually OCR paced by Groq's 8K tokens/minute), the stream ends with a `continue` event. The client then calls again with that cursor, and processing resumes where it stopped. Chunk IDs are deterministic, so a retried batch overwrites itself and never duplicates.

Response `Content-Type: text/event-stream`. Events (`event:` name, `data:` JSON):

| Event | Data |
|---|---|
| `progress` | `{"stage": "downloading" \| "validating" \| "parsing" \| "ocr" \| "chunking" \| "indexing" \| "finalizing", "message": "OCR page 3 of 7", "progress": 0.42, "pages_done": 3, "pages_total": 7}` |
| `warning` | `{"code": "ocr_page_limit" \| "prompt_injection_suspected" \| "sheet_truncated", "message": "..."}` |
| `continue` | `{"cursor": "<opaque signed cursor>"}` |
| `ready` | `{"document_id": "...", "chunk_count": 42, "session_token": "<refreshed token>", "summary": {"pages": 12, "ocr_pages": 2, "sheets": ["Orders"], "sections": 9}}` |
| `error` | `{"code": "...", "message": "...", "retry_after_s": null}` (stream ends) |

The client must store the refreshed `session_token` from `ready`. Chat needs it, because it carries the "ready" flag and the chunk count.

### `GET /api/documents/{document_id}`

Header auth. `200`:
```json
{ "document_id": "...", "filename": "report.pdf", "file_type": "pdf", "status": "processing" | "ready", "chunk_count": 42, "indexed_count": 42, "expires_at": "..." }
```

### `GET /api/documents/{document_id}/file`

Header auth. Streams the original file bytes with their content type. The UI uses this to show the source image when a citation is clicked.

### `DELETE /api/documents/{document_id}`

Header auth. Deletes the namespace, the uploaded blob and the structured copy. `200 {"deleted": true}`.

### `POST /api/chat` (SSE)

Header auth. The token must be a ready token. Request:
```json
{
  "message_id": "6a1f0c2e-...-uuid",
  "message": "What was total revenue in Q3?",
  "history": [ {"role": "user", "content": "..."}, {"role": "assistant", "content": "..."} ]
}
```
The client keeps the history, because the server is stateless. The server only uses the last `MAX_HISTORY_MESSAGES`, each truncated. `message_id` is a client-generated UUID. The server derives the Langfuse trace ID from `(session, message_id)`, so feedback can be checked against the session.

Events:

| Event | Data |
|---|---|
| `step` | `{"id": "understand" \| "search" \| "check" \| "retry" \| "sheet_query" \| "answer", "label": "Searching the document", "status": "running" \| "done" \| "skipped", "detail": "12 passages, reranked"}` |
| `node` | `{"id": "guard" \| "understand" \| "sheet_query" \| "assistant" \| "dense" \| "bm25" \| "fuse" \| "rerank" \| "grade" \| "rewrite" \| "answer" \| "refuse", "status": "running" \| "done" \| "skipped" \| "failed" \| "blocked", "attempt": 0, "detail": "12 hits", "next": "grade" \| null, "t_ms": 412}`: orchestration-graph feed (see below). Off when `CHAT_GRAPH_EVENTS=false` |
| `citations` | `{"citations": [Citation, ...]}`: every passage given to the model, sent before the first token |
| `token` | `{"text": "Revenue in Q3 was "}` |
| `done` | `{"message_id": "...", "trace_id": "...", "answer": "...", "refused": false, "refusal_reason": null \| "not_found" \| "prompt_injection", "route": "document" \| "spreadsheet" \| "assistant", "cited": ["S1", "S3"], "usage": {"input_tokens": 3120, "output_tokens": 210, "cost_usd": 0.00059}, "latency_ms": 2140}` |
| `error` | `{"code": "...", "message": "...", "retry_after_s": 12}` (stream ends) |

Route `assistant` (when `ASSISTANT_ROUTE` is on): the message was addressed to the assistant itself (a greeting, "who are you?", "what can you do?", a request for its prompt). The reply is a short persona message with no document search, so `citations` is empty and `cited` is `[]`.

`node` events drive the live orchestration graph. One node's state changed:
- `t_ms` is milliseconds since the run started on the server, so concurrent work shows up as overlapping intervals. `dense` and `bm25` both report `running` before either reports `done`, because they run in parallel.
- `attempt` is `1` for the retrieval nodes, `grade` and `refuse` after a rewrite-and-retry.
- `next` is set on the event that finishes a node that chose where to go: `guard` → `understand`; `understand` → `retrieve` \| `sheet_query` \| `assistant`; `sheet_query` → `answer` \| `retrieve` (fallback); `grade` → `answer` \| `rewrite` \| `refuse`; `rewrite` → `retrieve`; `rerank` → `grade`. `retrieve` means the parallel dense + BM25 fan-out.
- `blocked` is used only by `guard` (the message was refused before any model call). Rerank reports `skipped` when it is off, has no input, or fell back to the fused order.
- A node still `running` when the stream ends (error or client abort) never gets a final event.

`Citation`:
```json
{
  "id": "S1",
  "chunk_id": "k3f9x2:p3:c1",
  "label": "Page 3 · Revenue by quarter",
  "file_type": "pdf",
  "kind": "text" | "table" | "ocr" | "image" | "sheet_rows" | "sheet_query",
  "page": 3, "sheet": null, "section": "Revenue by quarter",
  "text": "the source passage, or the computed table for spreadsheet answers",
  "score": 0.83
}
```
The answer text marks claims with `[S1]`, `[S2]`, which map to `Citation.id`. The `citations` event lists every candidate passage, because it arrives before the answer is written. `done.cited` lists the ids the answer actually used, and the UI shows those as the sources.

`done.answer` is authoritative. When the server replaces a streamed answer (for example the model's `NOT_FOUND` sentinel becomes a refusal, or an output guardrail fires), the client must replace the streamed text with `done.answer`.

### `POST /api/feedback`

Header auth. Request `{"message_id": "...", "value": "up" | "down", "comment": "optional, ≤ 500 chars"}`.
`200 {"ok": true, "recorded": true}`. The response is `recorded: false` when Langfuse is not configured or unreachable. Feedback never fails the UI.

The score is written to Langfuse as `user_feedback` (BOOLEAN, 1 = up) on the trace the server derives from the session and `message_id`.

### `GET /api/cron/cleanup`

Called by Vercel Cron once a day (Hobby allows daily jobs only). Requires `Authorization: Bearer <CRON_SECRET>`. Deletes namespaces and blobs older than `DATA_TTL_HOURS`.

`200 {"deleted_namespaces": 3, "deleted_blobs": 5}`.
