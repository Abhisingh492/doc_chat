"""The DeepEval metrics must run end to end with our custom Groq judge.

A fake LLM answers each DeepEval prompt with a minimal instance of the JSON
schema the judge appends to the prompt. This checks the integration (schema
handling, async measuring, caching), not the judgement itself.
"""

import json
import re

import pytest


def _instance(schema: dict, defs: dict):
    if "$ref" in schema:
        return _instance(defs[schema["$ref"].split("/")[-1]], defs)
    if "anyOf" in schema:
        return _instance(next(s for s in schema["anyOf"] if s.get("type") != "null"), defs)
    if "enum" in schema:
        return "yes" if "yes" in schema["enum"] else schema["enum"][0]
    t = schema.get("type")
    if t == "object":
        return {k: _instance(v, defs) for k, v in schema.get("properties", {}).items()}
    if t == "array":
        return [_instance(schema.get("items", {"type": "string"}), defs)]
    if t == "integer":
        return 8
    if t == "number":
        return 8.0
    if t == "boolean":
        return True
    return "yes"


def schema_handler(name, messages):
    prompt = messages[-1]["content"]
    m = re.search(r"Return JSON matching this schema:\n(\{.*\})\s*$", prompt, re.S)
    if not m:
        return "A short plain-text reason."
    schema = json.loads(m.group(1))
    return json.dumps(_instance(schema, schema.get("$defs", {})))


@pytest.fixture
def judge(monkeypatch, tmp_path):
    monkeypatch.setenv("EVAL_CACHE_DIR", str(tmp_path))
    from docchat_evals.config import eval_settings

    eval_settings.cache_clear()
    import app.llm.groq_client as gc
    from tests.fakes import FakeLLM

    llm = FakeLLM(schema_handler)
    monkeypatch.setattr(gc, "get_llm", lambda: llm)
    from docchat_evals.judge import Judge

    j = Judge(use_cache=True)
    yield j, llm
    eval_settings.cache_clear()


async def test_deepeval_metrics_run_with_custom_judge(judge):
    j, llm = judge
    scores = await j.score(
        "How much is the stipend?", "The stipend is $400 [S1].", "A one-time payment of $400.",
        ["| Home office stipend | Company | $400 one-time payment |"],
    )
    assert set(scores) == {"faithfulness", "answer_relevancy", "correctness"}
    assert all(isinstance(v, float) and 0.0 <= v <= 1.0 for v in scores.values()), scores
    calls = len(llm.calls)
    assert calls >= 3 and j.model.usage["calls"] == calls
    # Same inputs again: served from cache, no new judge calls.
    again = await j.score(
        "How much is the stipend?", "The stipend is $400 [S1].", "A one-time payment of $400.",
        ["| Home office stipend | Company | $400 one-time payment |"],
    )
    assert again == scores and len(llm.calls) == calls


async def test_partial_judging_is_cached_per_metric(judge):
    """A quota error after the first metric must not throw away the finished metric."""
    from app.errors import QuotaExhausted

    j, llm = judge
    calls = {"n": 0}
    original = llm.handler

    def flaky(name, messages):
        calls["n"] += 1
        if calls["n"] > 3:  # enough for faithfulness, then the "quota" runs out
            raise QuotaExhausted("quota", retry_after_s=60)
        return original(name, messages)

    llm.handler = flaky
    args = ("Q?", "Answer [S1].", "Expected.", ["context"])
    with pytest.raises(QuotaExhausted):
        await j.score(*args)
    first_attempt_calls = calls["n"]
    llm.handler = original
    scores = await j.score(*args)
    assert set(scores) == {"faithfulness", "answer_relevancy", "correctness"}
    # The second attempt did not redo faithfulness (cached on its own).
    redo = [n for n, m in llm.calls[first_attempt_calls:] if "truths" in str(m).lower()]
    assert not redo
