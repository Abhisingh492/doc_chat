"""Eval settings and paths. Reads the same .env files as the backend."""

from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

EVALS_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = EVALS_DIR.parent
BACKEND_DIR = REPO_DIR / "backend"
FILES_DIR = EVALS_DIR / "sample_docs" / "files"
DATASET_PATH = EVALS_DIR / "dataset.json"
THRESHOLDS_PATH = EVALS_DIR / "thresholds.json"
RESULTS_DIR = EVALS_DIR / "results"

# Evals import the backend app directly (same code path as production).
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Never send eval content to DeepEval's telemetry or cloud.
os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "true")


class EvalSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_DIR / ".env"), str(BACKEND_DIR / ".env")), extra="ignore"
    )

    langsmith_api_key: str = ""
    langsmith_endpoint: str = "https://api.smith.langchain.com"
    eval_dataset_name: str = "docchat-eval-v1"
    judge_model: str = "openai/gpt-oss-20b"
    judge_max_tokens: int = 1500  # per judge call
    eval_sleep_s: float = 1.0  # pause between questions, on top of the Groq throttle
    eval_item_timeout_s: float = 300.0  # watchdog per question (agent run, and judge scoring separately)
    eval_cache_dir: str = str(EVALS_DIR / ".cache")
    eval_namespace_prefix: str = "eval"
    eval_k: int = 5  # cut-off for hit rate / MRR

    @property
    def cache_dir(self) -> Path:
        p = Path(self.eval_cache_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def langsmith_enabled(self) -> bool:
        return bool(self.langsmith_api_key)


@lru_cache
def eval_settings() -> EvalSettings:
    return EvalSettings()
