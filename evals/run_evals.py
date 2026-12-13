"""DocChat evaluation CLI.

Examples (run from the repo root with the backend venv):

  # Retrieval metrics only (no LLM calls), hybrid mode, with the gate:
  backend/.venv/bin/python evals/run_evals.py --suite retrieval --mode hybrid --gate

  # CI answer-quality subset, reranking off, with the gate:
  backend/.venv/bin/python evals/run_evals.py --suite answers --subset ci --mode hybrid --gate

  # Retrieval comparison table (dense vs hybrid vs hybrid + rerank):
  backend/.venv/bin/python evals/run_evals.py --suite compare

  # Full run (all questions, reranking on):
  backend/.venv/bin/python evals/run_evals.py --suite all --subset full --mode hybrid_rerank

  # Prove the gate catches broken retrieval:
  backend/.venv/bin/python evals/run_evals.py --suite retrieval --mode hybrid --fault reverse --gate
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from docchat_evals.config import (  # noqa: E402
    DATASET_PATH,
    RESULTS_DIR,
    THRESHOLDS_PATH,
    eval_settings,
)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--suite", choices=["retrieval", "answers", "compare", "all"], default="all")
    p.add_argument("--subset", choices=["ci", "full"], default="full", help="answer questions: CI subset or all")
    p.add_argument("--mode", choices=["dense", "hybrid", "hybrid_rerank"], default="hybrid",
                   help="retrieval mode for the retrieval and answers suites (CI uses hybrid: reranking off)")
    p.add_argument("--k", type=int, default=None, help="cut-off for hit rate / MRR (default EVAL_K or 5)")
    p.add_argument("--fault", choices=["reverse", "empty"], default=None, help="deliberately break retrieval")
    p.add_argument("--gate", action="store_true", help="exit 1 if any metric is below evals/thresholds.json")
    p.add_argument("--no-judge", action="store_true", help="skip LLM-judged metrics (faithfulness, relevancy, correctness)")
    p.add_argument("--no-langsmith", action="store_true", help="do not sync the dataset or record experiments")
    p.add_argument("--no-cache", action="store_true", help="recompute everything")
    p.add_argument("--reingest", action="store_true", help="re-index the sample documents")
    p.add_argument("--only", nargs="*", default=None, help="run only these item ids")
    return p.parse_args()


async def main() -> int:
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    # Diagnostics for stalls: `kill -USR1 <pid>` prints every thread's Python stack to stderr.
    import faulthandler
    import signal

    faulthandler.register(signal.SIGUSR1, all_threads=True)
    for noisy in ("httpx", "httpcore", "langsmith", "deepeval", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    from app.config import get_settings

    from docchat_evals import runner
    from docchat_evals.corpus import ensure_corpus, load_docs

    settings, es = get_settings(), eval_settings()
    k = args.k or es.eval_k
    missing = [n for n, v in {"GROQ_API_KEY": settings.groq_api_key, "PINECONE_API_KEY": settings.pinecone_api_key}.items() if not v]
    if missing:
        print("Missing required environment variables:", ", ".join(missing))
        return 2

    dataset = json.loads(DATASET_PATH.read_text())
    thresholds = json.loads(THRESHOLDS_PATH.read_text())
    items = dataset["items"]
    if args.only:
        items = [i for i in items if i["id"] in set(args.only)]
    docs = load_docs(dataset)
    needed = {i["doc"] for i in items}
    docs = {key: d for key, d in docs.items() if key in needed}
    await ensure_corpus(docs, reingest=args.reingest)

    use_ls = es.langsmith_enabled and not args.no_langsmith
    if use_ls:
        from docchat_evals.langsmith_sync import sync_dataset

        sync_dataset(dataset)
    elif not args.no_langsmith:
        print("LANGSMITH_API_KEY not set: results are saved locally only.")

    tag = f"{args.mode}{'-FAULT-' + args.fault if args.fault else ''}"
    gate_results: dict[str, dict] = {}
    use_cache = not args.no_cache

    if args.suite in ("retrieval", "all"):
        out = await runner.run_retrieval(items, docs, args.mode, k=k, fault=args.fault, use_cache=use_cache)
        runner.write_results(f"retrieval-{tag}", out)
        gate_results["retrieval"] = out["summary"]
        print("\nRETRIEVAL", json.dumps(out["summary"], indent=2))
        for r in out["records"]:
            if not r["hit"]:
                print(f"  miss: {r['id']:26} top={r['top'][:3]}")
        if use_ls:
            from docchat_evals.langsmith_sync import record_experiment

            await record_experiment(f"retrieval-{tag}", out["records"], ["hit", "rr"],
                                    {"suite": "retrieval", "mode": args.mode, "k": k, "fault": args.fault}, dataset)

    if args.suite == "compare":
        summaries = []
        for mode in runner.MODES:
            out = await runner.run_retrieval(items, docs, mode, k=k, fault=args.fault, use_cache=use_cache)
            runner.write_results(f"retrieval-{mode}", out)
            summaries.append(out["summary"])
            if use_ls:
                from docchat_evals.langsmith_sync import record_experiment

                await record_experiment(f"retrieval-{mode}", out["records"], ["hit", "rr"],
                                        {"suite": "retrieval", "mode": mode, "k": k}, dataset)
        table = runner.comparison_markdown(summaries, len(items))
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        (RESULTS_DIR / "retrieval_comparison.md").write_text(table + "\n")
        (RESULTS_DIR / "retrieval_comparison.json").write_text(json.dumps(summaries, indent=2))
        print("\n" + table)

    if args.suite in ("answers", "all"):
        subset = [i for i in items if i.get("ci")] if args.subset == "ci" else items
        judge = None
        if not args.no_judge:
            from docchat_evals.judge import Judge

            judge = Judge(use_cache=use_cache)
        out = await runner.run_answers(subset, docs, args.mode, judge=judge, fault=args.fault, use_cache=use_cache)
        name = f"answers-{args.subset}-{tag}" + ("-nojudge" if args.no_judge else "")
        runner.write_results(name, out)
        gate_results[f"answers_{args.subset}"] = out["summary"]
        print("\nANSWERS", json.dumps(out["summary"], indent=2))
        if use_ls:
            from docchat_evals.langsmith_sync import record_experiment

            await record_experiment(name, out["records"],
                                    ["refusal_correct", "value_match", "injection_pass", "correctness", "faithfulness", "answer_relevancy"],
                                    {"suite": "answers", "subset": args.subset, "mode": args.mode, "fault": args.fault,
                                     "judge_model": es.judge_model, "llm_model": settings.llm_model}, dataset)

    if args.gate:
        failures = runner.check_gate(gate_results, thresholds)
        if failures:
            print("\nGATE FAILED:")
            for f in failures:
                print("  -", f)
            return 1
        print("\nGATE PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
