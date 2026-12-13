# DocChat frontend (Next.js 16)

The UI for DocChat: upload with progress, live ingestion stages, streamed answers with agent steps, clickable citations, and thumbs up/down feedback. See the [root README](../README.md) for the whole system.

```bash
npm install
cp .env.example .env.local     # NEXT_PUBLIC_API_BASE_URL, BLOB_READ_WRITE_TOKEN
npm run dev                    # http://localhost:3000
npm run typecheck && npm run lint && npm run build
```

| Path | Purpose |
|---|---|
| `src/app/api/blob/upload/route.ts` | Vercel Blob client-upload token route (allowed types, size limit, random suffix, `BLOB_TTL_DAYS`) |
| `src/components/DocChatApp.tsx` | State machine: upload → ingest (follows `continue` cursors) → chat. Restores the session from `sessionStorage` |
| `src/components/ChatView.tsx`, `AssistantBubble.tsx` | Messages, streaming, live agent steps, `[S#]` citation chips, feedback |
| `src/components/CitationDrawer.tsx` | Source passage with page, sheet or image. Renders tables. Bottom sheet on mobile |
| `src/components/OrchestrationPanel.tsx`, `OrchestrationGraph.tsx`, `src/lib/orchestration.ts` | Live orchestration graph beside the chat (a sheet on phones), built from the `node` SSE events: nodes light up as they run, the edges taken are highlighted, and a timeline shows the parallel dense + BM25 searches overlapping. The layout mirrors `backend/app/agent/graph.py` |
| `src/lib/api.ts`, `src/lib/sse.ts` | Typed client for [docs/api-contract.md](../docs/api-contract.md), with a fetch-based SSE reader (POST plus auth header) |

**Browser smoke test without keys** (uses your installed Google Chrome through `playwright-core`). This setup is for the automated test only. Its Blob token points to a fake store, so uploading from a normal browser tab fails with *"Vercel Blob: This store does not exist"*. For real local use, run `npm run dev` (port 3000) with `.env.local` and the backend on port 8000:

```bash
# terminal 1 (MOCK_LATENCY_MS=350 adds fake service latency, so the live graph has something to show)
cd ../backend && .venv/bin/python -m scripts.mock_server
# terminal 2
NEXT_PUBLIC_API_BASE_URL=http://localhost:8100 NEXT_PUBLIC_STREAM_IDLE_TIMEOUT_S=5 BLOB_READ_WRITE_TOKEN=vercel_blob_rw_mockstore_secretvalue npx next dev -p 3100
# terminal 3
(cd ../backend && .venv/bin/python -m scripts.make_e2e_files /tmp/docchat-e2e)
E2E_FILES_DIR=/tmp/docchat-e2e npm run e2e:mock
```
