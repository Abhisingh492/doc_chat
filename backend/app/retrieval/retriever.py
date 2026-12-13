"""Hybrid retrieval: dense + BM25 → RRF → optional rerank, with fallbacks.

Modes (also used by the retrieval comparison in evals):
- "dense":          integrated-embedding search only
- "hybrid":         dense + BM25 fused with RRF
- "hybrid_rerank":  hybrid, then bge-reranker-v2-m3 over the fused candidates

Reranking is switchable (RERANK_ENABLED). If it fails (for example the Starter
plan's 500 requests/month are used up), the fused ranking is returned and a
process-level circuit breaker skips reranking for a while, instead of paying
the failed call on every question.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Literal

from app.config import get_settings
from app.observability.tracing import Obs
from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.pinecone_store import Hit, get_vector_store

log = logging.getLogger("docchat.retrieval")

Mode = Literal["dense", "hybrid", "hybrid_rerank"]
# Progress callback for the live orchestration graph: (stage, status, detail).
# Stages: dense, bm25, fuse, rerank. Statuses: running, done, skipped, failed.
StageCallback = Callable[[str, str, str | None], None]
_rerank_disabled_until = 0.0


def _noop_stage(stage: str, status: str, detail: str | None) -> None:
    return None


async def _staged(on_stage: StageCallback, stage: str, call: Awaitable[list[Hit]]) -> list[Hit]:
    try:
        hits = await call
    except Exception:
        on_stage(stage, "failed", None)
        raise
    on_stage(stage, "done", f"{len(hits)} hits")
    return hits


@dataclass
class RetrievalResult:
    query: str
    mode: str
    hits: list[Hit]
    rerank_status: str = "off"  # off | ok | fallback:<reason> | skipped:circuit_open
    dense: list[Hit] = field(default_factory=list)
    bm25: list[Hit] = field(default_factory=list)
    fused: list[Hit] = field(default_factory=list)
    timings_ms: dict[str, int] = field(default_factory=dict)


def default_mode() -> Mode:
    return "hybrid_rerank" if get_settings().rerank_enabled else "hybrid"


def _summ(hits: list[Hit], n: int = 10) -> list[dict]:
    return [{"id": h.id, "score": round(h.score, 4), "label": h.fields.get("label")} for h in hits[:n]]


def reset_rerank_breaker() -> None:
    global _rerank_disabled_until
    _rerank_disabled_until = 0.0


async def retrieve(
    namespace: str,
    query: str,
    *,
    mode: Mode | None = None,
    top_k: int | None = None,
    final_k: int | None = None,
    obs: Obs | None = None,
    on_stage: StageCallback | None = None,
) -> RetrievalResult:
    global _rerank_disabled_until
    s = get_settings()
    mode = mode or default_mode()
    top_k = top_k or s.retrieval_top_k
    final_k = final_k or s.final_top_k
    store = get_vector_store()
    obs = obs or Obs(None)
    stage = on_stage or _noop_stage
    span = obs.child("retrieve", as_type="retriever", input={"query": query, "mode": mode, "top_k": top_k})
    timings: dict[str, int] = {}
    try:
        t0 = time.monotonic()
        if mode == "dense":
            stage("dense", "running", None)
            stage("bm25", "skipped", "dense-only mode")
            dense = await _staged(stage, "dense", store.dense_search(namespace, query, top_k))
            bm25: list[Hit] = []
            fused = dense
            stage("fuse", "skipped", "dense-only mode")
        else:
            # Both searches start together and run concurrently (each is a Pinecone call in a worker thread).
            stage("dense", "running", None)
            stage("bm25", "running", None)
            dense, bm25 = await asyncio.gather(
                _staged(stage, "dense", store.dense_search(namespace, query, top_k)),
                _staged(stage, "bm25", store.text_search(namespace, query, top_k)),
            )
            fused = reciprocal_rank_fusion([dense, bm25], k=s.rrf_k)[:top_k]
            stage("fuse", "done", f"{len(fused)} candidates (RRF k={s.rrf_k})")
        timings["search"] = int((time.monotonic() - t0) * 1000)

        result = RetrievalResult(query=query, mode=mode, hits=fused[:final_k], dense=dense, bm25=bm25, fused=fused)
        if mode != "hybrid_rerank":
            stage("rerank", "skipped", "reranking off")
        elif not fused:
            stage("rerank", "skipped", "nothing to rerank")
        elif time.monotonic() < _rerank_disabled_until:
            result.rerank_status = "skipped:circuit_open"
            stage("rerank", "skipped", "paused after a quota error, fused order kept")
        else:
            stage("rerank", "running", None)
            t1 = time.monotonic()
            try:
                result.hits = await store.rerank(query, fused, final_k)
                result.rerank_status = "ok"
                stage("rerank", "done", f"top {len(result.hits)}")
            except Exception as exc:  # quota, network, model errors: fall back
                reason = type(exc).__name__
                status = getattr(exc, "status_code", None)
                if status in (402, 403, 429) or "quota" in str(exc).lower() or "limit" in str(exc).lower():
                    _rerank_disabled_until = time.monotonic() + s.rerank_cooldown_s
                log.warning("Rerank failed (%s); using fused ranking", exc)
                result.rerank_status = f"fallback:{reason}"
                result.hits = fused[:final_k]
                stage("rerank", "skipped", "unavailable, fused order kept")
            timings["rerank"] = int((time.monotonic() - t1) * 1000)
        result.timings_ms = timings
        span.end(
            output={"final": _summ(result.hits), "rerank_status": result.rerank_status},
            metadata={
                "dense": _summ(dense),
                "bm25": _summ(bm25),
                "fused": _summ(fused),
                "timings_ms": timings,
                "mode": mode,
            },
        )
        return result
    except Exception as exc:
        span.end(level="ERROR", status_message=str(exc)[:300])
        raise
