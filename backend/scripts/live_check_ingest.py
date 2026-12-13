"""Phase 1 acceptance check against REAL services.

Uploads one file of each supported type (via Vercel Blob when BLOB_READ_WRITE_TOKEN
is set, otherwise a local stand-in), ingests it through the real API routes
into Pinecone (OCR through Groq), then reads the stored chunks back from
Pinecone and checks their metadata. It also checks that bad files get clear
errors. All namespaces and blobs it creates are deleted at the end.

    cd backend && .venv/bin/python -m scripts.live_check_ingest
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.retrieval.pinecone_store import get_vector_store  # noqa: E402
from app.security.session import parse_session  # noqa: E402
from app.storage.blob import BlobInfo, get_blob_store, set_blob_store  # noqa: E402
from tests.factories import make_docx, make_jpg, make_pdf, make_png, make_xlsx  # noqa: E402
from tests.helpers import ingest_all  # noqa: E402

REQUIRED_META = {"document_id", "file_type", "kind", "chunk_index", "chunk_text", "label"}


class LocalBlobStore:
    """Stand-in when no Blob token is configured; URLs mimic the real store."""

    def __init__(self) -> None:
        self.files: dict[str, tuple[bytes, dt.datetime]] = {}
        store = get_settings().resolved_blob_store_id or "localstore"
        self.base = f"https://{store}.private.blob.vercel-storage.com/"

    async def upload(self, pathname: str, data: bytes) -> str:
        url = self.base + pathname
        self.files[url] = (data, dt.datetime.now(dt.timezone.utc))
        return url

    async def head(self, url):
        data, ts = self.files[url]
        return BlobInfo(url=url, pathname=url[len(self.base):], size=len(data), uploaded_at=ts)

    async def get_bytes(self, url):
        return self.files[url][0]

    async def put_json(self, pathname, data):
        return await self.upload(pathname + ".json", json.dumps(data).encode())

    async def get_json(self, url):
        return json.loads(self.files[url][0])

    async def delete(self, urls):
        for u in urls:
            self.files.pop(u, None)

    async def list(self, prefix):
        return []


async def upload(path: str, data: bytes) -> str:
    store = get_blob_store()
    if isinstance(store, LocalBlobStore):
        return await store.upload(path, data)
    from vercel import blob

    result = await blob.put_blob(path, data, access=get_settings().blob_access, add_random_suffix=True)
    return result.url


def fetch_docs(namespace: str, document_id: str) -> list[dict]:
    store = get_vector_store()
    index = store.ensure_index_sync()
    # Fetch-by-filter lags behind fresh upserts; list IDs by prefix and fetch by ID instead.
    ids = [entry.id for entry in index.documents.list(namespace=namespace, prefix=f"{document_id}:")]
    out = []
    for i in range(0, len(ids), 100):
        resp = index.documents.fetch(namespace=namespace, ids=ids[i : i + 100])
        out.extend(d.to_dict() for d in resp.documents.values())
    return out


def main() -> int:
    s = get_settings()
    missing = [k for k, v in {"GROQ_API_KEY": s.groq_api_key, "PINECONE_API_KEY": s.pinecone_api_key}.items() if not v]
    if missing:
        print("Missing:", ", ".join(missing))
        return 2
    if not s.blob_read_write_token:
        print("BLOB_READ_WRITE_TOKEN not set: using a local stand-in for Blob (Pinecone and Groq are real).")
        set_blob_store(LocalBlobStore())

    from app.main import app

    client = TestClient(app)
    samples = [
        ("report.pdf", make_pdf(scanned_page=True), "pdf"),
        ("policy.docx", make_docx(), "docx"),
        ("sales.xlsx", make_xlsx(), "xlsx"),
        ("invoice.png", make_png(), "png"),
        ("notes.jpg", make_jpg(), "jpg"),
    ]
    failures: list[str] = []
    created: list[tuple[str, str]] = []  # (doc_id, token)

    try:
        for filename, data, file_type in samples:
            t0 = time.time()
            url = asyncio.run(upload(f"uploads/livecheck-{filename}", data))
            r = client.post("/api/documents", json={"blob_url": url, "filename": filename, "size_bytes": len(data)})
            if r.status_code != 201:
                failures.append(f"{filename}: register failed {r.status_code} {r.text}")
                continue
            body = r.json()
            events = ingest_all(client, body["document_id"], body["session_token"], max_calls=8)
            last_name, last = events[-1]
            if last_name != "ready":
                failures.append(f"{filename}: ingest ended with {last_name} {last}")
                continue
            session = parse_session(last["session_token"])
            created.append((session.doc_id, last["session_token"]))
            docs = fetch_docs(session.namespace, session.doc_id)
            problems = []
            if len(docs) != last["chunk_count"]:
                problems.append(f"fetched {len(docs)} docs, expected {last['chunk_count']}")
            for d in docs:
                missing_meta = REQUIRED_META - set(d)
                if missing_meta:
                    problems.append(f"{d.get('_id')}: missing {sorted(missing_meta)}")
                if d.get("document_id") != session.doc_id or d.get("file_type") != file_type:
                    problems.append(f"{d.get('_id')}: wrong document_id/file_type")
            if file_type == "pdf" and {d.get("page") for d in docs} != {1, 2, 3}:
                problems.append(f"pages {sorted({d.get('page') for d in docs if d.get('page')})} != [1,2,3]")
            if file_type == "xlsx" and {d.get("sheet") for d in docs} != {"Orders", "Targets"}:
                problems.append("sheet metadata wrong")
            ocr_text = " ".join(d.get("chunk_text", "") for d in docs if d.get("kind") in ("ocr", "image"))
            if file_type == "png" and "1,250.00" not in ocr_text:
                problems.append(f"OCR missed the invoice total: {ocr_text[:200]!r}")
            if file_type == "pdf" and "February" not in ocr_text:
                problems.append(f"OCR missed scanned page text: {ocr_text[:200]!r}")
            status = "OK " if not problems else "FAIL"
            print(f"[{status}] {filename:12} chunks={last['chunk_count']:3} kinds={sorted({d.get('kind') for d in docs})} "
                  f"summary={last['summary']} ({time.time() - t0:.1f}s)")
            for p in problems:
                failures.append(f"{filename}: {p}")
                print("       -", p)

        # Bad files must produce clear errors.
        bad = [
            ("notes.txt", b"plain text", "unsupported_file_type"),
            ("empty.pdf", b"", "empty_file"),
            ("fake.pdf", make_png(), "file_type_mismatch"),
            ("broken.docx", b"PK\x03\x04broken", "unsupported_file_type"),
        ]
        for filename, data, expected in bad:
            url = asyncio.run(upload(f"uploads/livecheck-{filename}", data)) if data else None
            if url is None:
                # Blob refuses zero-byte uploads on some stores; exercise the validator directly.
                from app.errors import AppError
                from app.ingestion.sniff import validate_file

                try:
                    validate_file(data, filename, s.max_file_bytes)
                    code = "none"
                except AppError as exc:
                    code = exc.code
            else:
                r = client.post("/api/documents", json={"blob_url": url, "filename": filename, "size_bytes": len(data)})
                if r.status_code != 201:
                    code = r.json()["error"]["code"]
                else:
                    body = r.json()
                    ev = ingest_all(client, body["document_id"], body["session_token"])
                    code = ev[-1][1].get("code", ev[-1][0])
                    created.append((body["document_id"], body["session_token"]))
                asyncio.run(get_blob_store().delete([url]))
            ok = code == expected
            print(f"[{'OK ' if ok else 'FAIL'}] bad file {filename:12} -> {code}")
            if not ok:
                failures.append(f"bad file {filename}: got {code}, expected {expected}")

    finally:
        for doc_id, token in created:
            client.delete(f"/api/documents/{doc_id}", headers={"Authorization": f"Bearer {token}"})
        print("\nCleaned up", len(created), "documents.")
    if failures:
        print("\nFAILURES:")
        for f in failures:
            print(" -", f)
        return 1
    print("\nAll Phase 1 live checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
