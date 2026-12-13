"""Run the real API with in-memory fakes (no API keys needed).

For UI development and the browser smoke test (frontend/scripts/e2e-mock.mjs):
Pinecone, Vercel Blob and Groq are replaced by the fakes in tests/fakes.py and
a scripted LLM. All routes, validation, chunking, the agent graph and SSE are
the real code. One extra route, POST /__mock/blob, stands in for the Vercel
Blob upload API so the browser upload flow can be exercised end to end.

    cd backend && .venv/bin/python -m scripts.mock_server  # serves on :8100

MOCK_LATENCY_MS (default 0) adds simulated service latency so the live orchestration
graph has something to show: dense search waits that long, BM25 about 0.7x (both
concurrently, as in production), rerank 0.5x, each LLM call 1x, and the answer streams
in small timed chunks.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PORT = int(os.environ.get("MOCK_PORT", "8100"))
LATENCY_S = float(os.environ.get("MOCK_LATENCY_MS", "0")) / 1000
os.environ.update(
    {
        "APP_ENV": "mock",
        "SESSION_SECRET": "mock-server-secret",
        "BLOB_READ_WRITE_TOKEN": "vercel_blob_rw_mockstore_secretvalue",
        "FRONTEND_ORIGINS": os.environ.get("MOCK_FRONTEND_ORIGINS", "http://localhost:3100,http://localhost:3000"),
        "GROQ_API_KEY": "",
        "PINECONE_API_KEY": "",
        "LANGFUSE_PUBLIC_KEY": "",
        "LANGFUSE_SECRET_KEY": "",
    }
)

import uvicorn  # noqa: E402
from fastapi import Request  # noqa: E402

import app.agent.graph as graph_mod  # noqa: E402
import app.ingestion.ocr as ocr_mod  # noqa: E402
from app.main import app  # noqa: E402
from app.retrieval.pinecone_store import set_vector_store  # noqa: E402
from app.storage.blob import set_blob_store  # noqa: E402
from tests.fakes import FakeBlobStore, FakeLLM, FakeVectorStore  # noqa: E402

SHEET_WORDS = re.compile(r"\b(total|sum|average|avg|how many|count|highest|lowest|most|least|compare|max|min)\b", re.I)


def handler(name: str, messages: list[dict]) -> str:
    system = messages[0]["content"] if messages else ""
    user = messages[-1]["content"] if messages else ""
    if isinstance(user, list):
        user = " ".join(p.get("text", "") for p in user if isinstance(p, dict))
    if "QUOTA_TEST" in user:  # lets the browser test exercise the real quota-exhausted path
        from app.errors import QuotaExhausted

        raise QuotaExhausted("The free AI quota for today is used up. Please try again later.", retry_after_s=1800)
    if name.startswith("ocr"):
        return json.dumps({"text": "MOCK OCR: Total due $1,250.00", "description": "A mock description of the image."})
    if name == "llm.understand":
        q = user.split("Latest question: ")[-1].strip()
        route = "spreadsheet" if ('"spreadsheet" if answering' in system and SHEET_WORDS.search(q)) else "document"
        return json.dumps({"standalone_question": q, "route": route})
    if name == "llm.grade":
        ok = "<passage" in user
        return json.dumps({"sufficient": ok, "reason": "mock grader", "better_query": "" if ok else "details"})
    if name.startswith("llm.sheet_plan"):
        sheet = re.search(r"Sheet '([^']+)'", user)
        num = re.search(r"^- (.+?) \(number\)", user, re.M)
        return json.dumps({
            "answerable": bool(num), "sheet": sheet.group(1) if sheet else "",
            "filters": [], "group_by": [], "aggregations": [{"column": num.group(1), "func": "sum"}] if num else [],
            "select": [], "sort": None, "limit": 20,
        })
    if name.startswith("llm.answer"):
        m = re.search(r'<passage id="(S\d+)"[^>]*>\n(.*?)\n</passage>', user, re.S)
        if not m:
            return "NOT_FOUND"
        snippet = re.sub(r"\s+", " ", re.sub(r"^(?:(?:Sheet|Section): .*\n)+", "", m.group(2))).strip()[:220]
        return f"**Mock answer.** The most relevant passage says: “{snippet}” [{m.group(1)}]"
    return "{}"


store, blob, llm = FakeVectorStore(), FakeBlobStore("mockstore"), FakeLLM(handler)


def _slow(fn, factor: float):
    async def wrapped(*args, **kwargs):
        await asyncio.sleep(LATENCY_S * factor)
        return await fn(*args, **kwargs)

    return wrapped


def _slow_stream(fn):
    async def wrapped(*args, **kwargs):
        await asyncio.sleep(LATENCY_S)
        async for chunk in fn(*args, **kwargs):
            await asyncio.sleep(LATENCY_S / 25)
            yield chunk

    return wrapped


if LATENCY_S > 0:
    store.dense_search = _slow(store.dense_search, 1.0)
    store.text_search = _slow(store.text_search, 0.7)
    store.rerank = _slow(store.rerank, 0.5)
    llm.complete = _slow(llm.complete, 1.0)
    llm.stream = _slow_stream(llm.stream)
set_vector_store(store)
set_blob_store(blob)
graph_mod.get_llm = lambda: llm
ocr_mod.get_llm = lambda: llm


@app.post("/__mock/blob")
async def mock_blob_put(request: Request, pathname: str) -> dict:
    data = await request.body()
    url = blob.add(pathname, data)
    return {
        "url": url,
        "downloadUrl": url + "?download=1",
        "pathname": pathname,
        "contentType": request.headers.get("x-content-type", "application/octet-stream"),
        "contentDisposition": f'attachment; filename="{pathname.rsplit("/", 1)[-1]}"',
        "etag": '"mock"',
    }


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
