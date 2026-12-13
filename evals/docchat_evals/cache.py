"""Content-addressed JSON cache. If none of a step's inputs changed, its result is reused
and costs no Groq or Pinecone quota."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from docchat_evals.config import eval_settings


def key_for(*parts: Any) -> str:
    blob = json.dumps(parts, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()[:40]


class JsonCache:
    def __init__(self, namespace: str, enabled: bool = True) -> None:
        self.dir: Path = eval_settings().cache_dir / namespace
        self.dir.mkdir(parents=True, exist_ok=True)
        self.enabled = enabled
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> Any | None:
        if not self.enabled:
            return None
        path = self.dir / f"{key}.json"
        if path.exists():
            self.hits += 1
            return json.loads(path.read_text())
        self.misses += 1
        return None

    def put(self, key: str, value: Any) -> None:
        (self.dir / f"{key}.json").write_text(json.dumps(value, ensure_ascii=False, indent=1, default=str))


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
