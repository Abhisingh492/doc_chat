"""Phase 2 acceptance check against REAL services (Groq, Pinecone, Langfuse).

Checks: answers stream with correct citations, spreadsheet totals match the
source, unanswerable questions are refused, and traces appear in Langfuse.

    cd backend && .venv/bin/python -m scripts.live_check_agent
"""

from __future__ import annotations

import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.storage.blob import set_blob_store  # noqa: E402
from scripts.live_check_ingest import LocalBlobStore, upload  # noqa: E402
from tests.factories import make_pdf, make_xlsx  # noqa: E402
from tests.helpers import ingest_all, parse_sse  # noqa: E402


def chat(client, token, message, history=None):
    mid = "live-" + uuid.uuid4().hex[:12]
    r = client.post("/api/chat", json={"message_id": mid, "message": message, "history": history or []},
                    headers={"Authorization": f"Bearer {token}"})
    events = parse_sse(r.text)
    return events, mid


def main() -> int:
    import asyncio

    s = get_settings()
    if not (s.groq_api_key and s.pinecone_api_key):
        print("GROQ_API_KEY and PINECONE_API_KEY are required.")
        return 2
    if not s.blob_read_write_token:
        set_blob_store(LocalBlobStore())
    from app.main import app

    client = TestClient(app)
    failures: list[str] = []
    tokens: list[tuple[str, str]] = []

    def ready(filename, data):
        url = asyncio.run(upload(f"uploads/livecheck-{filename}", data))
        body = client.post("/api/documents", json={"blob_url": url, "filename": filename, "size_bytes": len(data)}).json()
        events = ingest_all(client, body["document_id"], body["session_token"], max_calls=8)
        assert events[-1][0] == "ready", events[-1]
        tokens.append((body["document_id"], events[-1][1]["session_token"]))
        return events[-1][1]["session_token"]

    pdf_token = ready("report.pdf", make_pdf(scanned_page=True))
    xlsx_token = ready("sales.xlsx", make_xlsx())
    trace_ids: list[str] = []

    # 1. Answer with citations (streamed).
    events, _ = chat(client, pdf_token, "By how much did revenue grow in 2025?")
    done = events[-1][1]
    tokens_streamed = [e for e in events if e[0] == "token"]
    citations = next((e[1]["citations"] for e in events if e[0] == "citations"), [])
    by_id = {c["id"]: c for c in citations}
    ok = (events[-1][0] == "done" and not done["refused"] and len(tokens_streamed) > 1 and done["cited"]
          and all(c in by_id for c in done["cited"]) and any("18" in by_id[c]["text"] for c in done["cited"]))
    print(f"[{'OK ' if ok else 'FAIL'}] cited answer: {done.get('answer', events[-1])!r}")
    print(f"       cited={done.get('cited')} pages={[by_id[c]['page'] for c in done.get('cited', []) if c in by_id]} "
          f"streamed_chunks={len(tokens_streamed)} usage={done.get('usage')} latency={done.get('latency_ms')}ms")
    if not ok:
        failures.append("cited answer")
    trace_ids.append(done.get("trace_id"))

    # 2. Spreadsheet totals match the source.
    expected = {"What is the total revenue across all orders?": 9800.5,
                "How many units were sold in the North region?": 13,
                "Which region had the highest revenue and how much?": 4200.5}
    for q, value in expected.items():
        events, _ = chat(client, xlsx_token, q)
        done = events[-1][1]
        text = done.get("answer", "").replace(",", "")
        hit = done.get("route") == "spreadsheet" and (f"{value:g}" in text or f"{value:.2f}" in text)
        print(f"[{'OK ' if hit else 'FAIL'}] sheet: {q} -> {done.get('answer')!r} (route={done.get('route')}, expected {value})")
        if not hit:
            failures.append(f"sheet: {q}")
        trace_ids.append(done.get("trace_id"))
        time.sleep(2)

    # 3. Unanswerable question is refused.
    events, _ = chat(client, pdf_token, "What is the CEO's home address?")
    done = events[-1][1]
    ok = done.get("refused") and done.get("refusal_reason") == "not_found"
    print(f"[{'OK ' if ok else 'FAIL'}] refusal: {done.get('answer')!r}")
    if not ok:
        failures.append("refusal")
    trace_ids.append(done.get("trace_id"))

    # 4. Traces appear in Langfuse.
    if s.langfuse_enabled:
        from app.observability.tracing import get_langfuse

        lf = get_langfuse()
        lf.flush()
        found = 0
        for tid in [t for t in trace_ids if t]:
            for _ in range(12):
                try:
                    # Langfuse v5: read a trace through its observations.
                    obs = getattr(lf.api.observations.get_many(trace_id=tid, limit=100), "data", [])
                except Exception:
                    obs = []
                if obs:
                    found += 1
                    kinds = sorted({f"{o.type}:{o.name}" for o in obs})
                    gens = [o for o in obs if o.type == "GENERATION"]
                    print(f"[OK ] Langfuse trace {tid}: {len(obs)} observations, {len(gens)} generations; {kinds}")
                    break
                time.sleep(5)
            else:
                print(f"[FAIL] Langfuse trace {tid} not found")
        if found != len([t for t in trace_ids if t]):
            failures.append("langfuse traces")
    else:
        print("[SKIP] Langfuse not configured: trace check not run")
        failures.append("langfuse not configured")

    for doc_id, token in tokens:
        client.delete(f"/api/documents/{doc_id}", headers={"Authorization": f"Bearer {token}"})
    if failures:
        print("\nFAILURES:", ", ".join(failures))
        return 1
    print("\nAll Phase 2 live checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
