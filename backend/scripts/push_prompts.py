"""Seed or update the app's prompts in Langfuse Prompt Management.

The local definitions in app/llm/prompts.py are the source of truth. Each
prompt that differs from the version currently labelled LANGFUSE_PROMPT_LABEL
is created as a new version with that label. At runtime the app fetches the
labelled version (cached) and falls back to the local copy if Langfuse is
unavailable.

    cd backend && .venv/bin/python -m scripts.push_prompts [--dry-run]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402
from app.llm.prompts import PROMPTS  # noqa: E402
from app.observability.tracing import get_langfuse  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    s = get_settings()
    client = get_langfuse()
    if client is None:
        print("Langfuse is not configured (LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY).")
        return 2
    label = s.langfuse_prompt_label
    for name, messages in PROMPTS.items():
        try:
            current = client.get_prompt(name, type="chat", label=label, cache_ttl_seconds=0, max_retries=0)
            same = [{"role": m["role"], "content": m["content"]} for m in current.prompt] == messages
        except Exception:
            current, same = None, False
        if same:
            print(f"= {name}: unchanged (v{current.version})")
            continue
        if args.dry_run:
            print(f"~ {name}: would create a new version labelled '{label}'")
            continue
        created = client.create_prompt(
            name=name, type="chat", prompt=messages, labels=[label], tags=["docchat"],
            commit_message="Synced from app/llm/prompts.py",
        )
        print(f"+ {name}: created v{created.version} labelled '{label}'")
    client.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
