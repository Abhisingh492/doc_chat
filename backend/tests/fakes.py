"""In-memory fakes for Pinecone, Vercel Blob and Groq used by unit and e2e tests."""

from __future__ import annotations

import datetime as dt
import json
import re
from collections import defaultdict
from typing import Any

from app.llm.groq_client import LLMResult, Usage
from app.retrieval.pinecone_store import Hit
from app.storage.blob import BlobInfo

_WORD = re.compile(r"[a-z0-9]+")


def _terms(text: str) -> list[str]:
    return _WORD.findall(text.lower())


class FakeVectorStore:
    def __init__(self) -> None:
        self.ns: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
        self.rerank_calls = 0
        self.fail_rerank = False

    async def upsert(self, namespace: str, documents: list[dict[str, Any]]) -> int:
        for d in documents:
            self.ns[namespace][d["_id"]] = dict(d)
        return len(documents)

    def _rank(self, namespace: str, query: str, top_k: int, *, bm25: bool) -> list[Hit]:
        q = set(_terms(query))
        scored = []
        for doc_id, doc in self.ns.get(namespace, {}).items():
            words = _terms(doc["chunk_text"])
            if bm25:
                score = sum(words.count(t) for t in q)
            else:
                score = len(q & set(words)) / (len(q) or 1)
            if score > 0:
                fields = {k: v for k, v in doc.items() if not k.startswith("_")}
                scored.append(Hit(id=doc_id, score=float(score), fields=fields))
        scored.sort(key=lambda h: (-h.score, h.id))
        return scored[:top_k]

    async def dense_search(self, namespace: str, query: str, top_k: int) -> list[Hit]:
        return self._rank(namespace, query, top_k, bm25=False)

    async def text_search(self, namespace: str, query: str, top_k: int) -> list[Hit]:
        return self._rank(namespace, query, top_k, bm25=True)

    async def rerank(self, query: str, hits: list[Hit], top_n: int) -> list[Hit]:
        self.rerank_calls += 1
        if self.fail_rerank:
            raise RuntimeError("rerank quota exhausted")
        q = set(_terms(query))
        ranked = sorted(hits, key=lambda h: -len(q & set(_terms(h.text))))
        return [Hit(id=h.id, score=1.0 / (i + 1), fields=h.fields) for i, h in enumerate(ranked[:top_n])]

    async def count(self, namespace: str) -> int:
        return len(self.ns.get(namespace, {}))

    async def delete_namespace(self, namespace: str) -> None:
        self.ns.pop(namespace, None)

    async def list_namespaces(self, prefix: str) -> list[str]:
        return [n for n in self.ns if n.startswith(prefix)]


class FakeBlobStore:
    def __init__(self, store_id: str = "teststore") -> None:
        self.files: dict[str, tuple[bytes, dt.datetime]] = {}
        self._n = 0
        self.base = f"https://{store_id}.private.blob.vercel-storage.com/"

    def add(self, pathname: str, data: bytes, *, uploaded_at: dt.datetime | None = None) -> str:
        url = self.base + pathname
        self.files[url] = (data, uploaded_at or dt.datetime.now(dt.timezone.utc))
        return url

    async def head(self, url: str) -> BlobInfo:
        from app.errors import NotFound

        if url not in self.files:
            raise NotFound("missing")
        data, ts = self.files[url]
        return BlobInfo(url=url, pathname=url[len(self.base):], size=len(data), uploaded_at=ts)

    async def get_bytes(self, url: str) -> bytes:
        from app.errors import NotFound

        if url not in self.files:
            raise NotFound("missing")
        return self.files[url][0]

    async def put_json(self, pathname: str, data: Any) -> str:
        self._n += 1
        return self.add(f"{pathname}-{self._n}", json.dumps(data).encode())

    async def get_json(self, url: str) -> Any:
        return json.loads(await self.get_bytes(url))

    async def delete(self, urls: list[str]) -> None:
        for u in urls:
            self.files.pop(u, None)

    async def list(self, prefix: str) -> list[BlobInfo]:
        out = []
        for url, (data, ts) in self.files.items():
            path = url[len(self.base):]
            if path.startswith(prefix):
                out.append(BlobInfo(url=url, pathname=path, size=len(data), uploaded_at=ts))
        return out


class FakeLLM:
    """Scripted LLM. `handler(name, messages) -> str` decides each reply."""

    def __init__(self, handler=None) -> None:
        self.calls: list[tuple[str, list[dict[str, Any]]]] = []
        self.handler = handler or (lambda name, messages: "{}")

    def _reply(self, name: str, messages: list[dict[str, Any]]) -> str:
        self.calls.append((name, messages))
        return self.handler(name, messages)

    async def complete(self, messages, *, name: str = "llm", model: str | None = None, **_: Any) -> LLMResult:
        text = self._reply(name, messages)
        return LLMResult(text=text, model=model or "fake", usage=Usage(100, 20), cost_usd=0.0)

    async def complete_json(self, messages, **kwargs: Any):
        from app.llm.groq_client import parse_json_object

        result = await self.complete(messages, **kwargs)
        return parse_json_object(result.text), result

    async def stream(self, messages, *, name: str = "llm.stream", result_holder=None, model=None, **_: Any):
        text = self._reply(name, messages)
        for i in range(0, len(text), 12):
            yield text[i : i + 12]
        if result_holder is not None:
            result_holder.append(LLMResult(text=text, model=model or "fake", usage=Usage(200, 40)))
