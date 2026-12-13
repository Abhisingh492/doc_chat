import pytest

from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.pinecone_store import Hit
from app.retrieval.retriever import reset_rerank_breaker, retrieve


def h(i: str, score: float = 1.0) -> Hit:
    return Hit(id=i, score=score, fields={"chunk_text": f"text {i}", "label": i})


def test_rrf_rewards_agreement_and_uses_ranks_only():
    dense = [h("a", 0.99), h("b", 0.98), h("c", 0.5)]
    bm25 = [h("c", 42.0), h("a", 30.0), h("d", 1.0)]
    fused = reciprocal_rank_fusion([dense, bm25], k=60)
    assert [x.id for x in fused] == ["a", "c", "b", "d"]
    assert fused[0].score == pytest.approx(1 / 61 + 1 / 62)
    # Raw scores do not matter: scaling BM25 changes nothing.
    bm25_scaled = [Hit(id=x.id, score=x.score * 1000, fields=x.fields) for x in bm25]
    assert [x.id for x in reciprocal_rank_fusion([dense, bm25_scaled])] == [x.id for x in fused]


def test_rrf_handles_empty_and_duplicates():
    assert reciprocal_rank_fusion([[], []]) == []
    fused = reciprocal_rank_fusion([[h("a"), h("a"), h("b")]])
    assert [x.id for x in fused] == ["a", "b"]


def test_rrf_tie_break_is_stable():
    fused = reciprocal_rank_fusion([[h("x")], [h("y")]])
    assert [x.id for x in fused] == ["x", "y"]


async def _seed(store):
    await store.upsert(
        "ns",
        [
            {"_id": "1", "chunk_text": "Revenue grew 18 percent in 2025", "label": "Page 1"},
            {"_id": "2", "chunk_text": "Offices opened in Lisbon and Austin", "label": "Page 1"},
            {"_id": "3", "chunk_text": "Outlook: revenue of 5 million expected in 2026", "label": "Page 2"},
        ],
    )


async def test_hybrid_rerank_and_fallback(fake_store):
    reset_rerank_breaker()
    await _seed(fake_store)
    r = await retrieve("ns", "revenue 2026 outlook", mode="hybrid_rerank", final_k=2)
    assert r.rerank_status == "ok" and r.hits[0].id == "3"
    assert {x.id for x in r.dense} and {x.id for x in r.bm25}

    fake_store.fail_rerank = True
    r = await retrieve("ns", "revenue 2026 outlook", mode="hybrid_rerank", final_k=2)
    assert r.rerank_status.startswith("fallback") and len(r.hits) == 2
    assert [x.id for x in r.hits] == [x.id for x in r.fused[:2]]

    # Quota-style failure opens the circuit: later calls skip reranking entirely.
    class QuotaError(Exception):
        status_code = 429

    async def quota(*a, **k):
        raise QuotaError("monthly rerank limit reached")

    fake_store.rerank = quota
    await retrieve("ns", "revenue", mode="hybrid_rerank")
    calls_before = fake_store.rerank_calls
    r = await retrieve("ns", "revenue", mode="hybrid_rerank")
    assert r.rerank_status == "skipped:circuit_open" and fake_store.rerank_calls == calls_before
    reset_rerank_breaker()


async def test_dense_and_hybrid_modes(fake_store):
    await _seed(fake_store)
    r = await retrieve("ns", "Lisbon offices", mode="dense")
    assert r.bm25 == [] and r.hits[0].id == "2" and r.rerank_status == "off"
    r = await retrieve("ns", "Lisbon offices", mode="hybrid")
    assert r.hits[0].id == "2" and r.rerank_status == "off"
