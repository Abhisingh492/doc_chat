"""LLM-judged answer metrics (DeepEval), with a Groq model as the judge.

- Faithfulness (DeepEval FaithfulnessMetric): are the answer's claims supported
  by the retrieved context?
- Answer relevancy (DeepEval AnswerRelevancyMetric): does it address the question?
- Correctness (DeepEval GEval): does it agree with the expected answer?

The judge defaults to a different Groq model (JUDGE_MODEL) from the app's
model. Groq quotas are per model, so judging does not use up the app's daily
quota. Results are cached by (answer, contexts, expected, judge, metric version).

Ragas metrics were considered ("where useful" in the spec) but not used. The
DeepEval metrics above already cover faithfulness and relevancy, and Ragas'
wrappers would add LangChain dependencies and extra judge calls that the free
tier cannot afford.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from docchat_evals.cache import JsonCache, key_for
from docchat_evals.config import eval_settings

log = logging.getLogger("evals.judge")
METRIC_VERSION = "v1"

CORRECTNESS_STEPS = [
    "Compare the facts in 'actual output' with 'expected output' for the question in 'input'.",
    "Heavily penalise any fact, number, date or name in 'actual output' that contradicts 'expected output'.",
    "Penalise missing key facts from 'expected output'; extra correct detail is acceptable.",
    "Ignore citation markers like [S1], formatting and wording differences.",
]


def _judge_model():
    from app.llm.groq_client import get_llm
    from deepeval.models import DeepEvalBaseLLM

    class GroqJudge(DeepEvalBaseLLM):
        """DeepEval judge backed by the app's throttled Groq client (async only)."""

        def __init__(self, model_id: str) -> None:
            self.model_id = model_id
            self.usage = {"input_tokens": 0, "output_tokens": 0, "calls": 0}
            super().__init__(model_id)

        def load_model(self):
            return get_llm()

        def get_model_name(self) -> str:
            return f"groq/{self.model_id}"

        def generate(self, prompt: str, schema=None, **kwargs):  # pragma: no cover - async path only
            raise NotImplementedError("Use async metrics (a_measure).")

        async def a_generate(self, prompt: str, schema=None, **kwargs):
            llm = get_llm()
            messages = [
                {"role": "system", "content": "You are a careful, strict evaluator. Follow the instructions exactly."
                 + (" Respond with a single JSON object only." if schema is not None else "")},
                {"role": "user", "content": prompt + (
                    "\n\nReturn JSON matching this schema:\n" + json.dumps(schema.model_json_schema())
                    if schema is not None else "")},
            ]
            if schema is not None:
                data, result = await llm.complete_json(messages, model=self.model_id, max_tokens=eval_settings().judge_max_tokens,
                                                       json_mode=True, name="judge")
                self._count(result)
                try:
                    return schema.model_validate(data)
                except Exception:
                    return json.dumps(data)
            result = await llm.complete(messages, model=self.model_id, max_tokens=eval_settings().judge_max_tokens, name="judge")
            self._count(result)
            return result.text

        def _count(self, result) -> None:
            self.usage["input_tokens"] += result.usage.input_tokens
            self.usage["output_tokens"] += result.usage.output_tokens
            self.usage["calls"] += 1

    return GroqJudge(eval_settings().judge_model)


class Judge:
    def __init__(self, use_cache: bool = True) -> None:
        import deepeval

        self.model = _judge_model()
        self.cache = JsonCache("judge", enabled=use_cache)
        self.version = f"{METRIC_VERSION}-deepeval{deepeval.__version__}-{self.model.model_id}"

    async def score(self, question: str, answer: str, expected: str, contexts: list[str]) -> dict[str, Any]:
        from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric, GEval
        from deepeval.test_case import LLMTestCase, SingleTurnParams

        key = key_for(self.version, question, answer, expected, contexts)
        cached = self.cache.get(key)
        if cached is not None:
            return cached

        case = LLMTestCase(input=question, actual_output=answer, expected_output=expected, retrieval_context=contexts or [""])
        metrics = {
            "faithfulness": FaithfulnessMetric(model=self.model, include_reason=False, async_mode=True,
                                               truths_extraction_limit=12),
            "answer_relevancy": AnswerRelevancyMetric(model=self.model, include_reason=False, async_mode=True),
            "correctness": GEval(
                name="Correctness", evaluation_steps=CORRECTNESS_STEPS, model=self.model, async_mode=True,
                evaluation_params=[SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT, SingleTurnParams.EXPECTED_OUTPUT],
            ),
        }
        scores: dict[str, Any] = {}
        for name, metric in metrics.items():  # sequential: stays inside the judge model's TPM
            # Each metric is cached on its own, so a run cut short by the daily token quota
            # keeps every metric it finished and the next run only pays for the rest.
            metric_key = key_for(key, name)
            hit = self.cache.get(metric_key)
            if hit is not None:
                scores[name] = hit["score"]
                continue
            try:
                await metric.a_measure(case, _show_indicator=False)
                scores[name] = round(float(metric.score), 4) if metric.score is not None else None
            except Exception as exc:
                from app.errors import QuotaExhausted

                if isinstance(exc, QuotaExhausted):
                    raise
                log.warning("Judge metric %s failed: %s", name, exc)
                scores[name] = None
            if scores[name] is not None:
                self.cache.put(metric_key, {"score": scores[name]})
        if all(v is not None for v in scores.values()):
            self.cache.put(key, scores)
        return scores
