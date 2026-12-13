"""Docs can't drift from the code.

Every setting must be listed in .env.example, docs/configuration.md and the in-app handbook
(frontend/src/app/docs/_content.tsx). The handbook must not name settings that don't exist, and
the defaults its tables show must match the code.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_SRC = ROOT / "frontend" / "src"
HANDBOOK = FRONTEND_SRC / "app" / "docs" / "_content.tsx"

# Upper-case names the handbook may mention that are not app settings.
NON_SETTING_NAMES = {
    "NOT_FOUND",  # the answer model's refusal sentinel
    "SKIP_EVALS",  # switch read by scripts/gate.sh
    "VERCEL_TOKEN",  # credential read by the Vercel setup/deploy scripts
}

_NAME_RE = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")
# Backend table row: ["NAME / NAME", "default / default", "effect"]
_BACKEND_ROW_RE = re.compile(r'\["([A-Z0-9_ /]+)", "([^"]+)"')
# Frontend table row: ["NAME", "Default 10; ..."]
_FRONTEND_ROW_RE = re.compile(r'\["([A-Z0-9_]+)", "Default ([^;\s"]+)')
# `process.env.X ?? "10"` or `num(process.env.X, 4000)`
_FRONTEND_DEFAULT_RE = re.compile(r'process\.env\.([A-Z0-9_]+)\s*(?:\?\?\s*"([^"]*)"|,\s*([0-9.]+)\s*\))')


def _defaults() -> dict[str, object]:
    sys.path.insert(0, str(ROOT / "evals"))
    from docchat_evals.config import EvalSettings

    from app.config import Settings

    return {(f.alias or n).upper(): f.default for cls in (Settings, EvalSettings) for n, f in cls.model_fields.items()}


def _names() -> list[str]:
    return list(_defaults())


def _frontend_source() -> str:
    """Frontend code, without the handbook itself (a doc must not count as its own source)."""
    docs_dir = HANDBOOK.parent
    return "".join(p.read_text() for p in sorted(FRONTEND_SRC.rglob("*.ts*")) if docs_dir not in p.parents)


def _frontend_env_vars() -> set[str]:
    return set(re.findall(r"process\.env\.([A-Z0-9_]+)", _frontend_source()))


def _frontend_defaults() -> dict[str, str]:
    return {name: quoted or number for name, quoted, number in _FRONTEND_DEFAULT_RE.findall(_frontend_source())}


def _same(default: object, documented: str) -> bool:
    if isinstance(default, bool):
        return documented.lower() == str(default).lower()
    if isinstance(default, (int, float)):
        try:
            return float(documented) == float(default)
        except ValueError:
            return False
    return documented == str(default)


def _same_text(code: str, documented: str) -> bool:
    try:
        return float(code) == float(documented)
    except ValueError:
        return code.lower() == documented.lower()


# --- checks (pure functions of the handbook text, so they can be tried on a modified copy) ----
def handbook_missing(text: str) -> list[str]:
    """Settings the handbook never mentions."""
    names = set(_names()) | _frontend_env_vars()
    return sorted(n for n in names if not re.search(rf"\b{n}\b", text))


def handbook_unknown(text: str) -> list[str]:
    """Setting-like names in the handbook that no code reads (renamed or removed settings)."""
    known = set(_names()) | _frontend_env_vars() | NON_SETTING_NAMES
    return sorted(set(_NAME_RE.findall(text)) - known)


def handbook_default_problems(text: str) -> tuple[list[str], int, int]:
    """Defaults in the handbook's tables that differ from the code. Also returns how many
    backend and frontend rows were compared, so a changed table format can't pass silently."""
    defaults, frontend = _defaults(), _frontend_defaults()
    problems: list[str] = []
    backend_rows = frontend_rows = 0
    for names, values in _BACKEND_ROW_RE.findall(text):
        keys, documented = names.split(" / "), values.split(" / ")
        if not all(k in defaults for k in keys) or any(" " in d for d in documented):
            continue  # not a "setting | default" row, e.g. a description column
        backend_rows += 1
        if len(keys) != len(documented):
            problems.append(f"{names}: {len(keys)} settings but {len(documented)} defaults")
            continue
        problems += [
            f"{k}: handbook says {d!r}, config default is {defaults[k]!r}"
            for k, d in zip(keys, documented, strict=True)
            if not _same(defaults[k], d)
        ]
    for name, documented in _FRONTEND_ROW_RE.findall(text):
        frontend_rows += 1
        if name not in frontend:
            problems.append(f"{name}: handbook gives a default, but the frontend code has no fallback")
        elif not _same_text(frontend[name], documented):
            problems.append(f"{name}: handbook says {documented!r}, frontend default is {frontend[name]!r}")
    return problems, backend_rows, frontend_rows


# --- tests ---------------------------------------------------------------------------
def test_every_backend_and_eval_setting_is_documented():
    env_example = (ROOT / ".env.example").read_text()
    docs = (ROOT / "docs" / "configuration.md").read_text()
    names = _names()
    assert names
    missing_env = [n for n in names if not re.search(rf"^#?\s*{n}=", env_example, re.M)]
    missing_doc = [n for n in names if n not in docs]
    assert not missing_env, f"missing in .env.example: {missing_env}"
    assert not missing_doc, f"missing in docs/configuration.md: {missing_doc}"


def test_every_frontend_env_var_is_documented():
    names = _frontend_env_vars()
    docs = (ROOT / "docs" / "configuration.md").read_text()
    example = (ROOT / "frontend" / ".env.example").read_text()
    assert names
    assert not [n for n in names if n not in docs], "frontend env var missing in docs/configuration.md"
    assert not [n for n in names if n not in example], "frontend env var missing in frontend/.env.example"


def test_handbook_lists_every_setting():
    missing = handbook_missing(HANDBOOK.read_text())
    assert not missing, f"missing in the docs handbook ({HANDBOOK.relative_to(ROOT)}): {missing}"


def test_handbook_names_no_unknown_settings():
    unknown = handbook_unknown(HANDBOOK.read_text())
    assert not unknown, (
        f"the docs handbook mentions names no code reads (renamed or removed?): {unknown}. "
        "If one is intentionally not a setting, add it to NON_SETTING_NAMES."
    )


def test_handbook_defaults_match_the_code():
    problems, backend_rows, frontend_rows = handbook_default_problems(HANDBOOK.read_text())
    assert backend_rows >= 15 and frontend_rows >= 8, (
        f"only {backend_rows} backend / {frontend_rows} frontend default rows found in the handbook; "
        "did the table format change?"
    )
    assert not problems, "the docs handbook shows wrong defaults:\n" + "\n".join(problems)
