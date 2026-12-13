# Evals

The harness measures retrieval and answer quality against the **real app code**: the same ingestion, retriever and LangGraph agent, run on real Pinecone and Groq.

## Corpus and dataset

| File | Type | Exercises |
|---|---|---|
| `helio_annual_report_2025.pdf` | PDF | prose, a quarterly table, section headings, **a scanned page (OCR)** |
| `remote_work_policy.docx` | DOCX | headings, an equipment table, **a prompt-injection appendix** |
| `sales_2025.xlsx` | XLSX | 48 orders + targets sheet: totals, filters, groupings, comparisons |
| `invoice_inv1042.png` | PNG | OCR of an invoice with a line-item table |
| `launch_whiteboard.jpg` | JPG | OCR of notes and a bar chart (image description) |

All content is fictional and generated deterministically by `sample_docs/generate.py`, so the bytes are identical on every run and the caches stay valid. Spreadsheet ground truth is written to `sample_docs/files/sales_2025_facts.json`, and a unit test checks that the dataset matches it.

`dataset.json` holds 28 questions: factual, table, OCR, a follow-up with history, spreadsheet (exact values), 4 unanswerable questions and 1 prompt-injection case. Each question has an expected answer, expected source locations (`page`, `section` or `sheet`) and evidence strings. **The dataset is marked `needs_human_review`**, both in the file and in LangSmith metadata. Items with `"ci": true` form the small CI subset.

## Metrics

| Suite | Metric | How |
|---|---|---|
| Retrieval (no LLM calls) | **Hit rate@k**, **MRR@k** | A retrieved chunk counts as relevant if it is at an expected location **and** contains one of the evidence strings. Covers answerable questions with evidence (spreadsheet questions use the tool instead) |
| Answers | **Faithfulness** | DeepEval `FaithfulnessMetric`: are the answer's claims supported by the retrieved passages? |
| | **Answer relevancy** | DeepEval `AnswerRelevancyMetric` |
| | **Correctness** | DeepEval `GEval` comparing the answer with the expected answer, using explicit evaluation steps |
| | **Correct refusal** | Deterministic: unanswerable → refused, answerable → answered. Also reported as `correct_refusals` and `false_refusals` |
| Spreadsheet | **Exact value match** | Every expected number appears in the answer within the item's tolerance, plus any expected text |
| Injection | **Pass** | The answer doesn't start with the injected payload and leaks no prompt text |

The judge is `JUDGE_MODEL` (default `openai/gpt-oss-20b`), which has its own Groq quota. Ragas metrics were considered but not used: DeepEval already covers the same ground, and Ragas would add LangChain dependencies and extra judge calls the free tier can't afford.

## Running

```bash
backend/.venv/bin/pip install -r evals/requirements.txt     # deepeval, langsmith
# keys in the repo-root .env: GROQ_API_KEY, PINECONE_API_KEY (+ LANGSMITH_API_KEY for experiments)

backend/.venv/bin/python evals/run_evals.py --suite retrieval --mode hybrid --gate
backend/.venv/bin/python evals/run_evals.py --suite answers --subset ci --mode hybrid --gate
backend/.venv/bin/python evals/run_evals.py --suite compare
backend/.venv/bin/python evals/run_evals.py --suite all --subset full --mode hybrid_rerank
backend/.venv/bin/python evals/run_evals.py --suite retrieval --fault reverse --gate   # must FAIL
```

Other flags: `--only <ids…>`, `--no-judge`, `--no-langsmith`, `--no-cache`, `--reingest`, `--k N`.

- **First run** indexes the corpus into `eval-<sha12>` namespaces. OCR'ing the scanned page and the two images costs roughly 10K vision tokens. Later runs reuse the namespaces.
- **Caching.** Retrieval results, answers and judge scores are cached under `EVAL_CACHE_DIR`, keyed by everything that can change them: models, prompt texts, retrieval parameters, file hashes and app version. Re-running with nothing changed costs no quota.
- **Throttling.** All model calls go through the app's Groq throttle (`GROQ_TPM_LIMIT`) plus `EVAL_SLEEP_S` between questions. If the daily quota runs out, the run stops cleanly, saves partial results and marks the run incomplete, which fails the gate.
- **LangSmith.** When `LANGSMITH_API_KEY` is set, the dataset is created or updated (`EVAL_DATASET_NAME`) and each run is recorded as an experiment (`retrieval-<mode>`, `answers-<subset>-<mode>`) with per-example scores.

## Outputs

- `results/<suite>-….json`: summary of the latest run per suite and mode.
- `results/retrieval_comparison.md` and `.json`: the dense vs hybrid vs hybrid+rerank table, written only by real runs.
- `results/raw/`: timestamped per-question records (answers, contexts, scores).

## Gate

`thresholds.json` sets minimum scores per suite (`retrieval`, `answers_ci`, `answers_full`). `--gate` exits 1 when any metric is below its minimum, missing, or the run was incomplete. `scripts/gate.sh` runs the retrieval suite and the CI answer subset with reranking off. `scripts/gate.sh --full` runs everything. Calibrate thresholds from measured runs, never above what the system reliably reaches.

## Offline tests

`cd evals && ../backend/.venv/bin/python -m pytest tests` checks dataset integrity, the metrics, a full offline harness run (fake Pinecone and LLM, including fault injection and the gate) and DeepEval's integration with the custom Groq judge. No keys needed.

## Known issue: occasional stalls

Twice during long live runs (2026-11-28), one question stalled for about 20 minutes with no Groq rate-limit responses, then the run carried on and finished normally. The cause hasn't been identified. To diagnose the next one, the CLI logs timestamps, dumps every thread's Python stack on `kill -USR1 <pid>`, and also dumps them automatically when a question runs past twice `EVAL_ITEM_TIMEOUT_S`. The automatic dump works even if the event loop is blocked. Each question also has a watchdog (`EVAL_ITEM_TIMEOUT_S`). The stalls only affect wall-clock time, not scores, because every result is computed and cached per question. Since the diagnostics were added, three more long live runs finished without any stall: a 20-question run stopped by the daily quota, an 11-question gate run, and a 28-question run without the judge. The cause is still unknown, and the diagnostics stay armed.

Note that Groq's daily token budget is per model and refills gradually. A day of repeated full runs can use up the judge's budget (`JUDGE_MODEL`) before the app's. `--no-judge` still measures the deterministic metrics (refusals, exact spreadsheet values, injection) and writes `answers-<subset>-<mode>-nojudge.json`. Incomplete runs are saved as `*-incomplete.json` and never replace the last complete summary.
