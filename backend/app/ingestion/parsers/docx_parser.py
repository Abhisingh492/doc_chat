"""DOCX: walk the body in order, keeping headings, paragraphs and tables."""

from __future__ import annotations

import io
import re

from app.errors import UnreadableFile
from app.ingestion.models import Block, ParsedDocument

_HEADING_RE = re.compile(r"^(heading|title)\s*(\d*)$", re.IGNORECASE)


def _heading_level(style_name: str) -> int | None:
    m = _HEADING_RE.match(style_name.strip())
    if not m:
        return None
    if m.group(1).lower() == "title":
        return 0
    return int(m.group(2) or 1)


def _clean(text: str) -> str:
    return re.sub(r"[ \t ]+", " ", text).strip()


def _table_rows(table) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in table.rows:
        cells: list[str] = []
        prev_tc = None
        for cell in row.cells:
            # Merged cells repeat the same underlying element; keep one copy.
            if cell._tc is prev_tc:
                continue
            prev_tc = cell._tc
            cells.append(_clean(cell.text).replace("\n", " "))
        if any(cells):
            rows.append(cells)
    return rows


def parse_docx(data: bytes) -> ParsedDocument:
    try:
        import docx
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        document = docx.Document(io.BytesIO(data))
    except Exception as exc:  # python-docx raises many types for corrupt files
        raise UnreadableFile("The Word document could not be read. It may be corrupt.") from exc

    blocks: list[Block] = []
    heading_stack: list[tuple[int, str]] = []

    def section_path() -> str | None:
        return " > ".join(t for _, t in heading_stack) or None

    body = document.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, document)
            text = _clean(para.text)
            if not text:
                continue
            style = para.style.name if para.style is not None else ""
            level = _heading_level(style)
            if level is not None:
                heading_stack[:] = [(lv, t) for lv, t in heading_stack if lv < level]
                heading_stack.append((level, text))
                blocks.append(Block(kind="heading", text=text, section=section_path()))
            else:
                blocks.append(Block(kind="text", text=text, section=section_path()))
        elif tag == "tbl":
            rows = _table_rows(Table(child, document))
            if not rows:
                continue
            header, body_rows = rows[0], rows[1:]
            blocks.append(
                Block(kind="table", header=header, rows=body_rows, section=section_path())
            )

    return ParsedDocument(blocks=blocks)
