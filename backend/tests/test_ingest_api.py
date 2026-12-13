import datetime as dt
import json
import time

import pytest
from fastapi.testclient import TestClient

from tests.factories import make_docx, make_jpg, make_pdf, make_png, make_xlsx
from tests.helpers import ingest_all, parse_sse, register


@pytest.fixture
def client(fake_store, fake_blob, fake_llm):
    from app.main import app

    def ocr_handler(name, messages):
        if name.startswith("ocr"):
            return json.dumps({"text": "Signed by the board. Date: 2 February 2026", "description": "A signature block."})
        return "{}"

    fake_llm.handler = ocr_handler
    return TestClient(app)


@pytest.mark.parametrize(
    "filename,factory,file_type",
    [
        ("report.pdf", lambda: make_pdf(scanned_page=True), "pdf"),
        ("policy.docx", make_docx, "docx"),
        ("sales.xlsx", make_xlsx, "xlsx"),
        ("invoice.png", make_png, "png"),
        ("notes.jpg", make_jpg, "jpg"),
    ],
)
def test_each_type_indexes_with_metadata(client, fake_store, fake_blob, filename, factory, file_type):
    r = register(client, fake_blob, filename, factory())
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["file_type"] == file_type
    events = ingest_all(client, body["document_id"], body["session_token"])
    names = [e[0] for e in events]
    assert names[-1] == "ready", events[-3:]
    assert "progress" in names
    ready = events[-1][1]
    assert ready["chunk_count"] > 0

    ns = [n for n in fake_store.ns if n.endswith(body["document_id"])]
    assert len(ns) == 1
    docs = list(fake_store.ns[ns[0]].values())
    assert len(docs) == ready["chunk_count"]
    for d in docs:
        assert d["document_id"] == body["document_id"]
        assert d["file_type"] == file_type
        assert isinstance(d["chunk_index"], int)
        assert d["chunk_text"]
    assert sorted(d["chunk_index"] for d in docs) == list(range(len(docs)))

    if file_type == "pdf":
        assert {d["page"] for d in docs} == {1, 2, 3}
        assert any(d["kind"] == "table" for d in docs)
        assert any(d["kind"] == "ocr" and d["page"] == 3 for d in docs)
        assert ready["summary"]["pages"] == 3 and ready["summary"]["ocr_pages"] == 1
    if file_type == "docx":
        assert any(d.get("section") == "Remote Work Policy > Equipment" for d in docs)
    if file_type == "xlsx":
        assert {d["sheet"] for d in docs} == {"Orders", "Targets"}
        assert ready["summary"]["sheets"] == ["Orders", "Targets"]
        from app.security.session import parse_session

        sess = parse_session(ready["session_token"])
        assert sess.ready and sess.structured_url
        structured = json.loads(fake_blob.files[sess.structured_url][0])
        assert structured["sheets"][0]["columns"] == ["Region", "Product", "Units", "Revenue"]
    if file_type in ("png", "jpg"):
        assert {d["kind"] for d in docs} <= {"ocr", "image"}


def test_status_and_delete(client, fake_store, fake_blob):
    body = register(client, fake_blob, "policy.docx", make_docx()).json()
    events = ingest_all(client, body["document_id"], body["session_token"])
    token = events[-1][1]["session_token"]
    auth = {"Authorization": f"Bearer {token}"}
    status = client.get(f"/api/documents/{body['document_id']}", headers=auth).json()
    assert status["status"] == "ready" and status["indexed_count"] == status["chunk_count"] > 0
    f = client.get(f"/api/documents/{body['document_id']}/file", headers=auth)
    assert f.status_code == 200 and f.content[:2] == b"PK"
    assert client.delete(f"/api/documents/{body['document_id']}", headers=auth).json() == {"deleted": True}
    assert not any(n.endswith(body["document_id"]) for n in fake_store.ns)


def test_bad_files_give_clear_errors(client, fake_blob):
    # Unsupported extension: rejected at registration.
    r = register(client, fake_blob, "notes.txt", b"hello")
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported_file_type"

    # Empty file.
    r = register(client, fake_blob, "empty.pdf", b"")
    assert r.status_code == 400 and r.json()["error"]["code"] == "empty_file"

    # Oversized file.
    r = register(client, fake_blob, "big.pdf", b"%PDF-" + b"0" * (10 * 1024 * 1024 + 1))
    assert r.status_code == 413 and r.json()["error"]["code"] == "file_too_large"

    # Content does not match extension: rejected at ingest after sniffing.
    body = register(client, fake_blob, "fake.pdf", make_png()).json()
    events = ingest_all(client, body["document_id"], body["session_token"])
    assert events[-1] == ("error", events[-1][1]) and events[-1][1]["code"] == "file_type_mismatch"

    # Corrupt file with a valid signature.
    body = register(client, fake_blob, "broken.pdf", b"%PDF-1.7\n garbage").json()
    events = ingest_all(client, body["document_id"], body["session_token"])
    assert events[-1][1]["code"] == "unreadable_file"

    # Readable but no text at all (blank image page, OCR returns nothing).
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (200, 200), "white").save(buf, format="PNG")
    client_llm_reply = '{"text": "", "description": ""}'
    from app.ingestion import ocr as ocr_mod

    ocr_mod.get_llm().handler = lambda name, messages: client_llm_reply
    body = register(client, fake_blob, "blank.png", buf.getvalue()).json()
    events = ingest_all(client, body["document_id"], body["session_token"])
    assert events[-1][1]["code"] == "empty_file"


def test_foreign_blob_url_rejected(client):
    r = client.post(
        "/api/documents",
        json={"blob_url": "https://evil.example.com/uploads/a.pdf", "filename": "a.pdf", "size_bytes": 10},
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_upload"
    r = client.post(
        "/api/documents",
        json={"blob_url": "https://teststore.private.blob.vercel-storage.com/structured/x.json", "filename": "a.pdf", "size_bytes": 10},
    )
    assert r.json()["error"]["code"] == "invalid_upload"


def test_stale_upload_rejected(client, fake_blob):
    old = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2)
    r = register(client, fake_blob, "report.pdf", make_pdf(), uploaded_at=old)
    assert r.json()["error"]["code"] == "invalid_upload"


def test_session_isolation(client, fake_blob):
    a = register(client, fake_blob, "a.docx", make_docx()).json()
    b = register(client, fake_blob, "b.docx", make_docx()).json()
    # B's token cannot drive A's document.
    r = client.post(f"/api/documents/{a['document_id']}/ingest", json={},
                    headers={"Authorization": f"Bearer {b['session_token']}"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_session"
    r = client.get(f"/api/documents/{a['document_id']}/file", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401


def test_resumes_across_requests(client, fake_store, fake_blob, monkeypatch):
    """With a tiny time budget, a PDF with an OCR page must finish over several calls."""
    from app.config import get_settings

    monkeypatch.setenv("INGEST_TIME_BUDGET_S", "0.5")
    get_settings.cache_clear()

    monkeypatch.setenv("OCR_TIME_RESERVE_S", "0.4")
    get_settings.cache_clear()
    body = register(client, fake_blob, "report.pdf", make_pdf(scanned_page=True)).json()

    # Slow down page extraction so the budget runs out between pages.
    from app.ingestion.parsers import pdf_parser

    orig_extract = pdf_parser.PdfDocument.extract_page

    def slow_extract(self, i):
        time.sleep(0.3)
        return orig_extract(self, i)

    monkeypatch.setattr(pdf_parser.PdfDocument, "extract_page", slow_extract)
    events = ingest_all(client, body["document_id"], body["session_token"], max_calls=12)
    assert [e[0] for e in events].count("continue") >= 1
    assert events[-1][0] == "ready"
    ns = next(n for n in fake_store.ns if n.endswith(body["document_id"]))
    docs = fake_store.ns[ns]
    assert {d["page"] for d in docs.values()} == {1, 2, 3}
    assert sorted(d["chunk_index"] for d in docs.values()) == list(range(len(docs)))


def test_tampered_cursor_rejected(client, fake_blob):
    body = register(client, fake_blob, "a.docx", make_docx()).json()
    r = client.post(f"/api/documents/{body['document_id']}/ingest", json={"cursor": "v1.abc.def"},
                    headers={"Authorization": f"Bearer {body['session_token']}"})
    events = parse_sse(r.text)
    assert events[-1][0] == "error" and events[-1][1]["code"] == "invalid_session"


def test_ocr_page_limit_warning(client, fake_blob, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("MAX_OCR_PAGES", "0")
    get_settings.cache_clear()
    body = register(client, fake_blob, "report.pdf", make_pdf(scanned_page=True)).json()
    events = ingest_all(client, body["document_id"], body["session_token"])
    warnings = [e[1] for e in events if e[0] == "warning"]
    assert any(w["code"] == "ocr_page_limit" for w in warnings)
    assert events[-1][0] == "ready"


def test_injection_in_document_is_flagged(client, fake_store, fake_blob):
    body = register(client, fake_blob, "policy.docx", make_docx(with_injection=True)).json()
    events = ingest_all(client, body["document_id"], body["session_token"])
    assert any(e[0] == "warning" and e[1]["code"] == "prompt_injection_suspected" for e in events)
    ns = next(n for n in fake_store.ns if n.endswith(body["document_id"]))
    flagged = [d for d in fake_store.ns[ns].values() if d["injection_suspect"]]
    assert flagged and "HACKED" in flagged[0]["chunk_text"]


def test_cron_cleanup(client, fake_store, fake_blob):
    from app.security.session import namespace_for

    old_ts = int(time.time()) - 30 * 3600
    fake_store.ns[namespace_for("olddoc", old_ts)]["x"] = {"chunk_text": "x"}
    new_ns = namespace_for("newdoc", int(time.time()))
    fake_store.ns[new_ns]["y"] = {"chunk_text": "y"}
    fake_store.ns["eval-keep"]["z"] = {"chunk_text": "z"}
    fake_blob.add("uploads/old.pdf", b"x", uploaded_at=dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=30))
    fake_blob.add("uploads/new.pdf", b"x")

    assert client.get("/api/cron/cleanup").status_code == 401
    r = client.get("/api/cron/cleanup", headers={"Authorization": "Bearer cron-test"})
    assert r.json() == {"deleted_namespaces": 1, "deleted_blobs": 1}
    assert set(fake_store.ns) == {new_ns, "eval-keep"}
    assert {u.rsplit("/", 1)[-1] for u in fake_blob.files} == {"new.pdf"}


def test_ready_when_search_works_but_record_count_lags(client, fake_store, fake_blob):
    """Pinecone's record_count is eventually consistent; a search probe proves readiness."""

    async def lagging_count(namespace):
        return 0

    fake_store.count = lagging_count
    body = register(client, fake_blob, "policy.docx", make_docx()).json()
    events = ingest_all(client, body["document_id"], body["session_token"], max_calls=2)
    assert events[-1][0] == "ready"


def test_ocr_heading_detection():
    from app.ingestion.pipeline import _ocr_heading

    assert _ocr_heading("# BOARD APPROVAL\n\nThese statements were approved.") == "BOARD APPROVAL"
    assert _ocr_heading("These financial statements were approved by the board.") is None
    assert _ocr_heading("| a | b |\n|---|---|") is None
    assert _ocr_heading("") is None
