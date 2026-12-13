"""Pinecone Documents API (2026-07) access.

One index, one namespace per uploaded document. The `chunk_text` field is set
up for both full-text search (BM25) and integrated dense embedding
(llama-text-embed-v2), so Pinecone embeds at upsert and query time. Pinecone
does not combine BM25 and dense scores in one request, so `dense_search` and
`text_search` are separate calls, and the caller fuses them (RRF).
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.config import get_settings
from app.errors import UpstreamError

log = logging.getLogger("docchat.pinecone")

TEXT_FIELD = "chunk_text"
RETURN_FIELDS = [
    TEXT_FIELD, "document_id", "file_type", "kind", "chunk_index", "page", "sheet", "section",
    "label", "injection_suspect",
]


@dataclass
class Hit:
    id: str
    score: float
    fields: dict[str, Any] = field(default_factory=dict)

    @property
    def text(self) -> str:
        return str(self.fields.get(TEXT_FIELD, ""))


_INT_FIELDS = ("page", "chunk_index")


def _normalise_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Pinecone returns stored integers as floats (1 -> 1.0); restore them."""
    for key in _INT_FIELDS:
        value = fields.get(key)
        if isinstance(value, float) and value.is_integer():
            fields[key] = int(value)
    return fields


class VectorStore(Protocol):
    async def upsert(self, namespace: str, documents: list[dict[str, Any]]) -> int: ...
    async def dense_search(self, namespace: str, query: str, top_k: int) -> list[Hit]: ...
    async def text_search(self, namespace: str, query: str, top_k: int) -> list[Hit]: ...
    async def rerank(self, query: str, hits: list[Hit], top_n: int) -> list[Hit]: ...
    async def count(self, namespace: str) -> int: ...
    async def delete_namespace(self, namespace: str) -> None: ...
    async def list_namespaces(self, prefix: str) -> list[str]: ...


class PineconeStore:
    def __init__(self) -> None:
        from pinecone import Pinecone

        s = get_settings()
        self.settings = s
        self.pc = Pinecone(api_key=s.pinecone_api_key)
        self._index = None

    # -- control plane -------------------------------------------------------
    def _schema(self):
        from pinecone import SchemaBuilder

        return (
            SchemaBuilder()
            .add_string_field(
                TEXT_FIELD,
                full_text_search={"language": "en", "stemming": True, "stop_words": True},
                embed={"model": self.settings.embed_model},
            )
            .build()
        )

    def ensure_index_sync(self):
        if self._index is not None:
            return self._index
        name = self.settings.pinecone_index_name
        if not self.pc.indexes.exists(name=name):
            log.info("Creating Pinecone index %s", name)
            self.pc.indexes.create(
                name=name,
                schema=self._schema(),
                deployment={
                    "deployment_type": "managed",
                    "cloud": self.settings.pinecone_cloud,
                    "region": self.settings.pinecone_region,
                },
                read_capacity={"mode": "OnDemand"},
                timeout=180,
            )
        self._index = self.pc.index(name=name)
        return self._index

    async def _run(self, fn, *args, **kwargs):
        try:
            return await asyncio.to_thread(fn, *args, **kwargs)
        except UpstreamError:
            raise
        except Exception as exc:
            from pinecone import ApiError, NotFoundError

            if isinstance(exc, NotFoundError):
                raise
            status = getattr(exc, "status_code", None) if isinstance(exc, ApiError) else None
            log.warning("Pinecone error (%s): %s", status, exc)
            raise UpstreamError("The search service is unavailable right now. Please retry.") from exc

    # -- data plane ----------------------------------------------------------
    async def upsert(self, namespace: str, documents: list[dict[str, Any]]) -> int:
        def _do() -> int:
            index = self.ensure_index_sync()
            total = 0
            batch = self.settings.pinecone_upsert_batch  # Pinecone max: 96 with integrated embedding
            for i in range(0, len(documents), batch):
                resp = index.documents.upsert(namespace=namespace, documents=documents[i : i + batch])
                total += int(getattr(resp, "upserted_count", 0) or 0)
            return total

        return await self._run(_do)

    async def _search(self, namespace: str, score_by: list[dict[str, Any]], top_k: int) -> list[Hit]:
        def _do() -> list[Hit]:
            index = self.ensure_index_sync()
            resp = index.documents.search(
                namespace=namespace, score_by=score_by, top_k=top_k, include_fields=RETURN_FIELDS
            )
            hits = []
            for doc in resp.matches:
                data = doc.to_dict() if hasattr(doc, "to_dict") else {}
                fields = _normalise_fields({k: v for k, v in data.items() if not k.startswith("_")})
                hits.append(Hit(id=doc.id, score=float(doc.score or 0.0), fields=fields))
            return hits

        try:
            return await self._run(_do)
        except Exception as exc:
            from pinecone import NotFoundError

            if isinstance(exc, NotFoundError):
                return []  # namespace not created yet or deleted
            raise

    async def dense_search(self, namespace: str, query: str, top_k: int) -> list[Hit]:
        return await self._search(namespace, [{"type": "embed", "fields": [TEXT_FIELD], "query": query}], top_k)

    async def text_search(self, namespace: str, query: str, top_k: int) -> list[Hit]:
        q = query.strip()[:2000]
        if not q:
            return []
        return await self._search(namespace, [{"type": "text", "fields": [TEXT_FIELD], "query": q}], top_k)

    async def rerank(self, query: str, hits: list[Hit], top_n: int) -> list[Hit]:
        """Raises on failure; the retriever decides how to fall back."""

        def _do() -> list[Hit]:
            result = self.pc.inference.rerank(
                model=self.settings.rerank_model,
                query=query,
                documents=[{"id": h.id, "text": h.text} for h in hits],
                rank_fields=["text"],
                top_n=min(top_n, len(hits)),
                return_documents=False,
                parameters={"truncate": "END"},
            )
            return [Hit(id=hits[r.index].id, score=float(r.score), fields=hits[r.index].fields) for r in result.data]

        return await asyncio.to_thread(_do)

    async def count(self, namespace: str) -> int:
        def _do() -> int:
            index = self.ensure_index_sync()
            try:
                return int(index.describe_namespace(name=namespace).record_count)
            except Exception as exc:
                from pinecone import NotFoundError

                if isinstance(exc, NotFoundError):
                    return 0
                raise

        return await self._run(_do)

    async def delete_namespace(self, namespace: str) -> None:
        def _do() -> None:
            index = self.ensure_index_sync()
            try:
                index.delete_namespace(name=namespace)
            except Exception as exc:
                from pinecone import NotFoundError

                if not isinstance(exc, NotFoundError):
                    raise

        await self._run(_do)

    async def list_namespaces(self, prefix: str) -> list[str]:
        def _do() -> list[str]:
            index = self.ensure_index_sync()
            names: list[str] = []
            for page in index.list_namespaces(prefix=prefix, limit=100):
                names.extend(ns.name for ns in page.namespaces)
            return names

        return await self._run(_do)


_store: VectorStore | None = None


def get_vector_store() -> VectorStore:
    global _store
    if _store is None:
        _store = PineconeStore()
    return _store


def set_vector_store(store: VectorStore | None) -> None:
    """Test hook."""
    global _store
    _store = store
