"""LangSmith: keep the eval dataset in sync and record each run as an experiment.

The dataset is uploaded from evals/dataset.json (marked needs_human_review).
Each run is recorded with `aevaluate`: the target returns the result this
harness already computed (and cached) for that example, and the evaluators
report its scores. LangSmith therefore shows exactly the numbers in
evals/results/, with no extra model calls.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from docchat_evals.config import eval_settings

log = logging.getLogger("evals.langsmith")
_NS = uuid.UUID("6f1c9a52-8b2e-4c1e-9d55-3c0b2f8a7e10")


def client():
    from langsmith import Client

    s = eval_settings()
    return Client(api_url=s.langsmith_endpoint, api_key=s.langsmith_api_key)


def _example_payload(item: dict[str, Any], dataset: dict[str, Any]) -> dict[str, Any]:
    outputs = {k: item[k] for k in ("expected_answer", "expected_value", "expected_values", "expected_sources",
                                     "evidence", "tolerance") if k in item}
    return {
        "id": str(uuid.uuid5(_NS, f"{dataset['name']}:{item['id']}")),
        "inputs": {"item_id": item["id"], "doc": item["doc"], "question": item["question"],
                   "history": item.get("history") or []},
        "outputs": outputs,
        "metadata": {"item_id": item["id"], "type": item["type"], "doc": item["doc"], "ci": bool(item.get("ci")),
                     "review_status": dataset.get("review_status", "needs_human_review")},
    }


def sync_dataset(dataset: dict[str, Any]) -> str:
    c = client()
    name = eval_settings().eval_dataset_name
    if not c.has_dataset(dataset_name=name):
        c.create_dataset(
            name,
            description=f"DocChat eval set v{dataset['version']}. {dataset.get('review_note', '')}",
            metadata={"review_status": dataset.get("review_status", "needs_human_review"), "version": dataset["version"]},
        )
        log.info("Created LangSmith dataset %s", name)
    existing = {str(e.id): e for e in c.list_examples(dataset_name=name)}
    payloads = [_example_payload(i, dataset) for i in dataset["items"]]
    new = [p for p in payloads if p["id"] not in existing]
    changed = [p for p in payloads if p["id"] in existing and (
        existing[p["id"]].inputs != p["inputs"] or existing[p["id"]].outputs != p["outputs"]
        or (existing[p["id"]].metadata or {}).get("review_status") != p["metadata"]["review_status"])]
    if new:
        c.create_examples(dataset_name=name, examples=new)
    if changed:
        c.update_examples(dataset_name=name, updates=changed)
    stale = [eid for eid in existing if eid not in {p["id"] for p in payloads}]
    if stale:
        c.delete_examples(stale)
    log.info("LangSmith dataset %s: %d new, %d updated, %d removed", name, len(new), len(changed), len(stale))
    return name


async def record_experiment(prefix: str, records: list[dict[str, Any]], score_keys: list[str],
                            metadata: dict[str, Any], dataset: dict[str, Any]) -> str | None:
    from langsmith import aevaluate

    c = client()
    name = eval_settings().eval_dataset_name
    by_id = {r["id"]: r for r in records}
    examples = [e for e in c.list_examples(dataset_name=name) if (e.inputs or {}).get("item_id") in by_id]
    if not examples:
        return None

    async def target(inputs: dict[str, Any]) -> dict[str, Any]:
        rec = by_id[inputs["item_id"]]
        return {k: v for k, v in rec.items() if k not in ("contexts",)}

    def make_evaluator(key: str):
        def evaluator(run, example) -> dict[str, Any]:
            scores = (run.outputs or {}).get("scores") or run.outputs or {}
            value = scores.get(key)
            return {"key": key, "score": value} if value is not None else {"key": key, "score": None}

        evaluator.__name__ = f"score_{key}"
        return evaluator

    results = await aevaluate(
        target, data=examples, evaluators=[make_evaluator(k) for k in score_keys], experiment_prefix=prefix,
        metadata=metadata, max_concurrency=1, client=c,
        description=f"DocChat eval run ({prefix}); dataset review status: {dataset.get('review_status')}",
    )
    exp = getattr(results, "experiment_name", None)
    log.info("LangSmith experiment recorded: %s", exp)
    return exp
