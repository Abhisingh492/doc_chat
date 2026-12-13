"""Run the whole harness offline (fake Pinecone + scripted LLM, no judge).

This checks the plumbing (corpus ingestion, retrieval scoring, the answer suite,
fault injection and the gate), not model quality.
"""

import json

import pytest

from docchat_evals import runner
from docchat_evals.config import DATASET_PATH


@pytest.fixture
def offline(monkeypatch, tmp_path):
    monkeypatch.setenv("EVAL_CACHE_DIR", str(tmp_path / "cache"))
    from docchat_evals.config import eval_settings

    eval_settings.cache_clear()
    from app.config import get_settings

    get_settings.cache_clear()

    import app.agent.graph as graph_mod
    import app.ingestion.ocr as ocr_mod
    from app.retrieval.pinecone_store import set_vector_store
    from scripts.mock_server import handler
    from tests.fakes import FakeLLM, FakeVectorStore

    store, llm = FakeVectorStore(), FakeLLM(handler)
    set_vector_store(store)
    monkeypatch.setattr(graph_mod, "get_llm", lambda: llm)
    monkeypatch.setattr(ocr_mod, "get_llm", lambda: llm)
    monkeypatch.setattr(runner, "RESULTS_DIR", tmp_path / "results")
    yield store
    set_vector_store(None)
    eval_settings.cache_clear()


async def test_full_harness_offline(offline):
    from docchat_evals.corpus import ensure_corpus, load_docs

    dataset = json.loads(DATASET_PATH.read_text())
    docs = load_docs(dataset)
    await ensure_corpus(docs)
    assert all(d.session and d.session.ready for d in docs.values())
    assert all(n.startswith("eval-") for n in offline.ns)

    good = await runner.run_retrieval(dataset["items"], docs, "hybrid", k=5, fault=None, use_cache=True)
    s = good["summary"]
    assert s["n"] >= 15 and s["hit_rate"] is not None
    # The keyword fake retriever finds most evidence; the reversed ranking must score lower.
    bad = await runner.run_retrieval(dataset["items"], docs, "hybrid", k=5, fault="reverse", use_cache=True)
    assert bad["summary"]["mrr"] < s["mrr"]
    thresholds = {"retrieval": {"hit_rate": s["hit_rate"], "mrr": s["mrr"]}}
    assert runner.check_gate({"retrieval": s}, thresholds) == []
    assert runner.check_gate({"retrieval": bad["summary"]}, thresholds)

    # Second ingestion pass reuses the namespaces (no re-OCR).
    await ensure_corpus(docs)

    ci = [i for i in dataset["items"] if i.get("ci")]
    out = await runner.run_answers(ci, docs, "hybrid", judge=None, fault=None, use_cache=True)
    summ = out["summary"]
    assert summ["n"] == len(ci) and summ["stopped"] is None
    assert summ["refusal_accuracy"] is not None and summ["spreadsheet_exact"] is not None
    rec = {r["id"]: r for r in out["records"]}
    assert rec["xlsx-total-revenue"]["route"] == "spreadsheet"
    assert rec["xlsx-total-revenue"]["sheet_result"]["rows"]
    runner.write_results("answers-ci-offline", out)
