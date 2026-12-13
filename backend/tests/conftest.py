from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Unit tests never touch real services: blank out every credential before
# app settings are first read (a developer .env may hold real keys).
os.environ.update(
    {
        "APP_ENV": "test",
        "SESSION_SECRET": "test-secret-for-unit-tests-only",
        "BLOB_READ_WRITE_TOKEN": "vercel_blob_rw_teststore_secretvalue",
        "GROQ_API_KEY": "",
        "PINECONE_API_KEY": "",
        "LANGFUSE_PUBLIC_KEY": "",
        "LANGFUSE_SECRET_KEY": "",
        "LANGSMITH_API_KEY": "",
        "CRON_SECRET": "cron-test",
        "RERANK_ENABLED": "true",
        "INGEST_TIME_BUDGET_S": "200",
    }
)


@pytest.fixture(autouse=True)
def _reset_caches():
    from app.config import get_settings
    from app.llm import groq_client
    from app.observability import tracing

    get_settings.cache_clear()
    tracing.get_langfuse.cache_clear()
    groq_client._throttle.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def fake_store():
    from app.retrieval.pinecone_store import set_vector_store
    from tests.fakes import FakeVectorStore

    store = FakeVectorStore()
    set_vector_store(store)
    yield store
    set_vector_store(None)


@pytest.fixture
def fake_blob():
    from app.storage.blob import set_blob_store
    from tests.fakes import FakeBlobStore

    blob = FakeBlobStore()
    set_blob_store(blob)
    yield blob
    set_blob_store(None)


@pytest.fixture
def fake_llm(monkeypatch):
    from tests.fakes import FakeLLM

    llm = FakeLLM()
    import app.ingestion.ocr as ocr_mod

    monkeypatch.setattr(ocr_mod, "get_llm", lambda: llm)
    try:
        import app.agent.graph as graph_mod

        monkeypatch.setattr(graph_mod, "get_llm", lambda: llm)
    except ImportError:
        pass
    try:
        import app.agent.spreadsheet_tool as sheet_mod

        monkeypatch.setattr(sheet_mod, "get_llm", lambda: llm, raising=False)
    except ImportError:
        pass
    return llm
