#!/usr/bin/env bash
# Quality gate: run before every deploy (scripts/deploy.sh does this for you).
#
#   scripts/gate.sh          # quick gate: tests, lint, build, retrieval metrics, CI answer subset (rerank off)
#   scripts/gate.sh --full   # manual full run: all answers with reranking + retrieval comparison table
#
# Fails (exit 1) when any test fails or any metric is below evals/thresholds.json.
# Live evals need GROQ_API_KEY and PINECONE_API_KEY in .env; SKIP_EVALS=1 runs only the offline checks.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-$ROOT/backend/.venv/bin/python}"
FULL=0
[[ "${1:-}" == "--full" ]] && FULL=1

step() { printf '\n\033[1m==> [%s] %s\033[0m\n' "$(date +%H:%M:%S)" "$*"; }

step "Backend unit tests (pytest, external services mocked)"
(cd "$ROOT/backend" && "$PY" -m pytest)

step "Lint (ruff): backend and evals"
(cd "$ROOT/backend" && "$PY" -m ruff check app tests scripts)
(cd "$ROOT/evals" && "$PY" -m ruff check docchat_evals run_evals.py tests sample_docs)

step "Eval harness tests (offline)"
(cd "$ROOT/evals" && "$PY" -m pytest tests -q -p no:cacheprovider)

step "Frontend typecheck, lint and production build"
(cd "$ROOT/frontend" && npm run typecheck >/dev/null && npm run lint && npx next build >/dev/null && echo "build ok")

if [[ "${SKIP_EVALS:-0}" == "1" ]]; then
  echo "SKIP_EVALS=1: live eval metrics skipped (gate is NOT complete)."
  exit 0
fi

step "Retrieval metrics: hit rate and MRR, hybrid mode (no LLM calls)"
"$PY" "$ROOT/evals/run_evals.py" --suite retrieval --mode hybrid --gate

if [[ $FULL -eq 0 ]]; then
  step "Answer quality: CI subset, reranking off"
  RERANK_ENABLED=false "$PY" "$ROOT/evals/run_evals.py" --suite answers --subset ci --mode hybrid --gate
else
  step "Answer quality: full dataset, reranking on"
  "$PY" "$ROOT/evals/run_evals.py" --suite answers --subset full --mode hybrid_rerank --gate
  step "Retrieval comparison: dense vs hybrid vs hybrid + rerank"
  "$PY" "$ROOT/evals/run_evals.py" --suite compare
fi

printf '\n\033[1;32mGATE PASSED\033[0m\n'
