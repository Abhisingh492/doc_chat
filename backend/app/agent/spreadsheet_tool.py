"""Spreadsheet query tool.

The model never writes code. It fills a `SheetPlan` (pydantic-validated JSON)
that picks from fixed operations: filter → group → aggregate → sort → limit.
A small interpreter runs the plan over the structured copy saved at ingestion.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.ingestion.chunking import table_to_markdown
from app.ingestion.models import SheetData

FilterOp = Literal["eq", "ne", "gt", "gte", "lt", "lte", "contains", "in"]
AggFunc = Literal["sum", "avg", "min", "max", "count", "count_distinct"]
Scalar = str | int | float | bool


class SheetPlanError(ValueError):
    """The plan does not fit the sheet (unknown column, bad value, ...)."""


class Filter(BaseModel):
    column: str = Field(max_length=200)
    op: FilterOp
    value: Scalar | list[Scalar]


class Aggregation(BaseModel):
    column: str = Field(max_length=200)
    func: AggFunc


class Sort(BaseModel):
    by: str = Field(max_length=200)
    order: Literal["asc", "desc"] = "desc"


class SheetPlan(BaseModel):
    answerable: bool = True
    sheet: str = Field(default="", max_length=200)
    filters: list[Filter] = Field(default_factory=list, max_length=10)
    group_by: list[str] = Field(default_factory=list, max_length=2)
    aggregations: list[Aggregation] = Field(default_factory=list, max_length=6)
    select: list[str] = Field(default_factory=list, max_length=12)
    sort: Sort | None = None
    limit: int = Field(default=20, ge=1, le=100)

    @field_validator("limit", mode="before")
    @classmethod
    def _limit(cls, v: Any) -> Any:
        return 20 if v in (None, "", 0) else v


def parse_plan(data: dict[str, Any]) -> SheetPlan:
    try:
        return SheetPlan.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first.get("loc", []))
        raise SheetPlanError(f"Invalid plan at '{where}': {first.get('msg')}") from None


@dataclass
class SheetResult:
    sheet: str
    columns: list[str]
    rows: list[list[Any]]
    matched_rows: int
    total_rows: int
    plan: SheetPlan
    notes: list[str] = field(default_factory=list)

    def to_markdown(self) -> str:
        head = (
            f"Computed from sheet '{self.sheet}': {self.matched_rows} of {self.total_rows} rows matched"
            + (" (filters: " + "; ".join(_describe_filter(f) for f in self.plan.filters) + ")" if self.plan.filters else "")
            + "."
        )
        body = table_to_markdown(self.columns, [[_fmt(v) for v in r] for r in self.rows]) if self.rows else "(no rows)"
        notes = ("\n" + "\n".join(self.notes)) if self.notes else ""
        return f"{head}\n{body}{notes}"

    def to_json(self) -> dict[str, Any]:
        return {
            "sheet": self.sheet,
            "columns": self.columns,
            "rows": [[_fmt_json(v) for v in r] for r in self.rows],
            "matched_rows": self.matched_rows,
            "total_rows": self.total_rows,
            "plan": self.plan.model_dump(),
        }


def _describe_filter(f: Filter) -> str:
    return f"{f.column} {f.op} {f.value}"


def _fmt_json(v: Any) -> Any:
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return None
        r = round(v, 6)
        return int(r) if r.is_integer() else r
    return v


def _fmt(v: Any) -> str:
    v = _fmt_json(v)
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:,.6f}".rstrip("0").rstrip(".")
    if isinstance(v, int) and not isinstance(v, bool):
        return f"{v:,}"
    return str(v)


# --- schema description for the planner prompt ---------------------------------
def describe_sheets(sheets: list[SheetData], *, max_distinct: int = 15) -> str:
    parts = []
    for sh in sheets:
        lines = [f"Sheet '{sh.name}' ({len(sh.rows)} rows{', truncated' if sh.truncated else ''}). Columns:"]
        for i, col in enumerate(sh.columns):
            ctype = sh.types.get(col, "text")
            values = [r[i] for r in sh.rows if i < len(r) and r[i] is not None]
            if ctype == "number" and values:
                nums = [v for v in values if isinstance(v, (int, float))]
                info = f"min {_fmt(min(nums))}, max {_fmt(max(nums))}" if nums else ""
            elif ctype == "date" and values:
                info = f"from {min(map(str, values))} to {max(map(str, values))}"
            else:
                distinct = list(dict.fromkeys(str(v) for v in values))
                if len(distinct) <= max_distinct * 2:
                    info = "values: " + ", ".join(distinct[:max_distinct]) + (" …" if len(distinct) > max_distinct else "")
                else:
                    info = f"{len(distinct)} distinct, e.g. " + ", ".join(distinct[:5])
            lines.append(f"- {col} ({ctype}) {info}".rstrip())
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


# --- interpreter -------------------------------------------------------------
def _resolve(name: str, options: list[str], what: str) -> str:
    if name in options:
        return name
    folded = {o.casefold().strip(): o for o in options}
    key = name.casefold().strip()
    if key in folded:
        return folded[key]
    raise SheetPlanError(f"Unknown {what} '{name}'. Available: {', '.join(options)}")


def _to_number(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        text = v.strip().replace(",", "").replace("$", "").replace("€", "").replace("£", "").replace("%", "")
        try:
            return float(text)
        except ValueError:
            return None
    return None


def _to_date(v: Any) -> str | None:
    if v is None:
        return None
    text = str(v).strip()
    try:
        return dt.date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        return None


def _matches(cell: Any, op: str, target: Any, ctype: str) -> bool:
    if op == "in":
        targets = target if isinstance(target, list) else [target]
        return any(_matches(cell, "eq", t, ctype) for t in targets)
    if op == "contains":
        return cell is not None and str(target).casefold() in str(cell).casefold()
    if cell is None:
        return op == "ne"
    if ctype == "number":
        a, b = _to_number(cell), _to_number(target)
        if a is None or b is None:
            raise SheetPlanError(f"Value '{target}' is not a number.")
    elif ctype == "date":
        a, b = _to_date(cell), _to_date(target)
        if b is None:
            raise SheetPlanError(f"Value '{target}' is not a date (use YYYY-MM-DD).")
        if a is None:
            return False
    elif ctype == "bool":
        a = bool(cell)
        b = str(target).strip().lower() in ("true", "1", "yes") if not isinstance(target, bool) else target
    else:
        a, b = str(cell).casefold().strip(), str(target).casefold().strip()
        if op in ("gt", "gte", "lt", "lte"):
            na, nb = _to_number(cell), _to_number(target)
            if na is not None and nb is not None:
                a, b = na, nb
    if op == "eq":
        return a == b
    if op == "ne":
        return a != b
    if op == "gt":
        return a > b
    if op == "gte":
        return a >= b
    if op == "lt":
        return a < b
    if op == "lte":
        return a <= b
    raise SheetPlanError(f"Unsupported operator '{op}'.")  # pragma: no cover


def _aggregate(func: str, values: list[Any], ctype: str) -> Any:
    present = [v for v in values if v is not None and v != ""]
    if func == "count":
        return len(present)
    if func == "count_distinct":
        return len({str(v) for v in present})
    if func in ("min", "max") and ctype != "number":
        if not present:
            return None
        keyed = [str(v) for v in present]
        return min(keyed) if func == "min" else max(keyed)
    nums = [n for n in (_to_number(v) for v in present) if n is not None]
    if not nums:
        return None
    if func == "sum":
        return math.fsum(nums)
    if func == "avg":
        return math.fsum(nums) / len(nums)
    if func == "min":
        return min(nums)
    if func == "max":
        return max(nums)
    raise SheetPlanError(f"Unsupported aggregation '{func}'.")  # pragma: no cover


def execute_plan(plan: SheetPlan, sheets: list[SheetData]) -> SheetResult:
    if not sheets:
        raise SheetPlanError("This document has no spreadsheet data.")
    names = [s.name for s in sheets]
    sheet_name = plan.sheet or names[0]
    sheet = sheets[names.index(_resolve(sheet_name, names, "sheet"))]
    cols = sheet.columns
    idx = {c: i for i, c in enumerate(cols)}

    def col(name: str) -> str:
        return _resolve(name, cols, "column")

    filters = [(col(f.column), f.op, f.value) for f in plan.filters]
    rows = sheet.rows
    for c, op, value in filters:
        if op in ("gt", "gte", "lt", "lte") and sheet.types.get(c) not in ("number", "date") and _to_number(value) is None:
            raise SheetPlanError(f"Operator '{op}' needs a numeric or date column; '{c}' is text.")
        if op == "in" and not isinstance(value, list):
            value = [value]
        rows = [r for r in rows if _matches(r[idx[c]] if idx[c] < len(r) else None, op, value, sheet.types.get(c, "text"))]
    matched = len(rows)

    if plan.aggregations:
        group_cols = [col(g) for g in plan.group_by]
        aggs: list[tuple[str, str, str]] = []  # (alias, func, column)
        for a in plan.aggregations:
            c = "*" if a.column.strip() == "*" else col(a.column)
            if c == "*" and a.func != "count":
                raise SheetPlanError("Only 'count' can use column '*'.")
            if a.func in ("sum", "avg") and c != "*" and sheet.types.get(c) != "number":
                # Allow text columns that hold numbers (e.g. "$1,200"); reject clearly non-numeric ones.
                sample = [r[idx[c]] for r in rows[:50] if idx[c] < len(r) and r[idx[c]] not in (None, "")]
                if sample and all(_to_number(v) is None for v in sample):
                    raise SheetPlanError(f"Cannot {a.func} column '{c}': it is not numeric.")
            alias = f"{a.func}_{'rows' if c == '*' else c}"
            aggs.append((alias, a.func, c))

        groups: dict[tuple, list[list[Any]]] = {}
        for r in rows:
            key = tuple(r[idx[g]] if idx[g] < len(r) else None for g in group_cols)
            groups.setdefault(key, []).append(r)
        if not group_cols:
            groups = {(): rows}

        out_cols = group_cols + [a[0] for a in aggs]
        out_rows: list[list[Any]] = []
        for key, members in groups.items():
            values = []
            for _, func, c in aggs:
                if c == "*":
                    values.append(len(members))
                else:
                    values.append(_aggregate(func, [m[idx[c]] if idx[c] < len(m) else None for m in members], sheet.types.get(c, "text")))
            out_rows.append(list(key) + values)
    else:
        selected = [col(c) for c in plan.select] if plan.select else cols
        out_cols = selected
        out_rows = [[r[idx[c]] if idx[c] < len(r) else None for c in selected] for r in rows]

    if plan.sort:
        try:
            key_col = _resolve(plan.sort.by, out_cols, "sort column")
        except SheetPlanError:
            # Sorting by a source column not in the output: allowed for row listings only.
            key_col = None
            if plan.aggregations:
                raise
        if key_col is not None:
            k = out_cols.index(key_col)

            def sort_key(r: list[Any]):
                v = r[k]
                n = _to_number(v)
                return (v is None, n if n is not None else str(v).casefold())

            out_rows.sort(key=sort_key, reverse=plan.sort.order == "desc")
            if plan.sort.order == "desc":  # keep empty cells last
                out_rows.sort(key=lambda r: r[k] is None)

    notes = []
    if len(out_rows) > plan.limit:
        notes.append(f"Showing the first {plan.limit} of {len(out_rows)} result rows.")
    if sheet.truncated:
        notes.append("Note: this sheet was truncated at ingestion; results cover the stored rows only.")
    return SheetResult(
        sheet=sheet.name,
        columns=out_cols,
        rows=out_rows[: plan.limit],
        matched_rows=matched,
        total_rows=len(sheet.rows),
        plan=plan,
        notes=notes,
    )
