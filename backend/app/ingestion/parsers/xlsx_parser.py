"""XLSX: keep sheets, headers and rows; build the structured copy for querying."""

from __future__ import annotations

import datetime as dt
import io
from typing import Any

from app.errors import UnreadableFile
from app.ingestion.models import Block, ParsedDocument, SheetData


def _cell(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return int(value) if isinstance(value, float) and value.is_integer() else value
    if isinstance(value, (dt.datetime, dt.date)):
        if isinstance(value, dt.datetime) and value.time() == dt.time(0, 0):
            return value.date().isoformat()
        return value.isoformat()
    if isinstance(value, dt.time):
        return value.isoformat()
    text = str(value).strip()
    return text or None


def _infer_type(values: list[Any]) -> str:
    seen = [v for v in values if v is not None]
    if not seen:
        return "text"
    if all(isinstance(v, bool) for v in seen):
        return "bool"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in seen):
        return "number"
    if all(isinstance(v, str) and _looks_like_date(v) for v in seen):
        return "date"
    return "text"


def _looks_like_date(text: str) -> bool:
    try:
        dt.date.fromisoformat(text[:10])
        return True
    except ValueError:
        return False


def _unique_headers(raw: list[Any]) -> list[str]:
    headers: list[str] = []
    counts: dict[str, int] = {}
    for i, value in enumerate(raw):
        name = str(value).strip() if value not in (None, "") else f"Column {i + 1}"
        key = name.lower()
        counts[key] = counts.get(key, 0) + 1
        if counts[key] > 1:
            name = f"{name} ({counts[key]})"
        headers.append(name)
    return headers


def parse_xlsx(data: bytes, *, max_cells: int) -> ParsedDocument:
    try:
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise UnreadableFile("The spreadsheet could not be read. It may be corrupt.") from exc

    blocks: list[Block] = []
    sheets: list[SheetData] = []
    warnings: list[dict[str, str]] = []
    cells_left = max_cells

    try:
        for ws in wb.worksheets:
            raw_rows: list[list[Any]] = []
            truncated = False
            for row in ws.iter_rows(values_only=True):
                values = [_cell(v) for v in row]
                if not any(v is not None for v in values):
                    continue
                if cells_left - len(values) < 0:
                    truncated = True
                    break
                cells_left -= len(values)
                raw_rows.append(values)
            if not raw_rows:
                continue

            width = max(len(r) for r in raw_rows)
            # Trim columns that are empty in every row.
            keep = [c for c in range(width) if any(c < len(r) and r[c] is not None for r in raw_rows)]
            table = [[r[c] if c < len(r) else None for c in keep] for r in raw_rows]
            header = _unique_headers(table[0])
            body = table[1:]
            types = {h: _infer_type([r[i] for r in body]) for i, h in enumerate(header)}
            sheet = SheetData(name=ws.title, columns=header, types=types, rows=body, truncated=truncated)
            sheets.append(sheet)
            if truncated:
                warnings.append(
                    {
                        "code": "sheet_truncated",
                        "message": f"Sheet '{ws.title}' was cut off at the {max_cells:,}-cell limit.",
                    }
                )

            summary = (
                f"Sheet '{ws.title}' has {len(body)} data rows and columns: "
                + ", ".join(f"{h} ({types[h]})" for h in header)
                + "."
            )
            blocks.append(Block(kind="text", text=summary, sheet=ws.title, section="Sheet overview"))
            blocks.append(
                Block(
                    kind="sheet_rows",
                    sheet=ws.title,
                    header=header,
                    rows=[["" if v is None else str(v) for v in r] for r in body],
                )
            )
    finally:
        wb.close()

    return ParsedDocument(blocks=blocks, sheets=sheets, warnings=warnings)
