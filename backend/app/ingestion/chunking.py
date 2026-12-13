"""Structure-aware chunking.

Rules:
- Chunks never cross a page (PDF), sheet (XLSX) or heading boundary.
- Prose is packed to about `target` tokens with a small sentence-level overlap.
- A table that fits in `max_tokens` stays whole. A larger table is split by
  rows, and every piece repeats the header row.
- Each chunk starts with its section path, which helps both BM25 and dense
  search find context-dependent passages.

Token counts are estimated (about 4 characters per token) to avoid shipping a
tokenizer. This is fine for sizing chunks, which only needs to be roughly right.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from app.ingestion.models import Block, Chunk

_SENTENCE_RE = re.compile(r"(?<=[.!?;:])\s+")


def estimate_tokens(text: str) -> int:
    return max(1, math.ceil(len(text) / 4))


def _md_row(cells: list[str]) -> str:
    return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"


def table_to_markdown(header: list[str], rows: list[list[str]]) -> str:
    width = max([len(header)] + [len(r) for r in rows]) if (header or rows) else 0
    header = header + [""] * (width - len(header))
    lines = [_md_row(header), "| " + " | ".join(["---"] * width) + " |"]
    for r in rows:
        lines.append(_md_row(r + [""] * (width - len(r))))
    return "\n".join(lines)


def _split_long_text(text: str, limit: int) -> list[str]:
    """Split one long paragraph into sentence groups of at most `limit` tokens."""
    sentences = [s for s in _SENTENCE_RE.split(text) if s.strip()]
    pieces: list[str] = []
    buf: list[str] = []
    for s in sentences:
        if estimate_tokens(s) > limit:  # a single huge "sentence": hard wrap
            if buf:
                pieces.append(" ".join(buf))
                buf = []
            step = limit * 4
            pieces.extend(s[i : i + step] for i in range(0, len(s), step))
            continue
        if buf and estimate_tokens(" ".join(buf + [s])) > limit:
            pieces.append(" ".join(buf))
            buf = []
        buf.append(s)
    if buf:
        pieces.append(" ".join(buf))
    return pieces


def _tail_overlap(text: str, overlap_tokens: int) -> str:
    if overlap_tokens <= 0:
        return ""
    sentences = [s for s in _SENTENCE_RE.split(text) if s.strip()]
    tail: list[str] = []
    for s in reversed(sentences):
        if estimate_tokens(" ".join([s] + tail)) > overlap_tokens:
            break
        tail.insert(0, s)
    return " ".join(tail)


@dataclass
class _Buffer:
    page: int | None = None
    sheet: str | None = None
    section: str | None = None
    kind: str = "text"
    parts: list[str] = field(default_factory=list)

    def tokens(self) -> int:
        return estimate_tokens("\n".join(self.parts)) if self.parts else 0


class Chunker:
    def __init__(
        self,
        *,
        doc_id: str,
        target_tokens: int = 500,
        overlap_tokens: int = 60,
        max_tokens: int = 800,
        start_index: int = 0,
    ) -> None:
        self.doc_id = doc_id
        self.target = target_tokens
        self.overlap = overlap_tokens
        self.max_tokens = max_tokens
        self.index = start_index
        self._local: dict[str, int] = {}
        self.chunks: list[Chunk] = []

    # -- helpers ---------------------------------------------------------
    def _scope(self, page: int | None, sheet: str | None) -> str:
        if page is not None:
            return f"p{page}"
        if sheet is not None:
            return "s" + re.sub(r"[^A-Za-z0-9]", "", sheet)[:24]
        return "b"

    def _emit(self, text: str, *, kind: str, page: int | None, sheet: str | None, section: str | None) -> None:
        text = text.strip()
        if not text:
            return
        header = []
        if sheet:
            header.append(f"Sheet: {sheet}")
        if section and not text.startswith(section):
            header.append(f"Section: {section}")
        body = ("\n".join(header) + "\n\n" + text) if header else text
        scope = self._scope(page, sheet)
        local = self._local.get(scope, 0)
        self._local[scope] = local + 1
        self.chunks.append(
            Chunk(
                chunk_id=f"{self.doc_id}:{scope}:c{local}",
                text=body,
                kind=kind,
                chunk_index=self.index,
                page=page,
                sheet=sheet,
                section=section,
            )
        )
        self.index += 1

    def _flush(self, buf: _Buffer, *, keep_overlap: bool) -> _Buffer:
        new = _Buffer(page=buf.page, sheet=buf.sheet, section=buf.section, kind=buf.kind)
        if buf.parts:
            text = "\n".join(buf.parts)
            self._emit(text, kind=buf.kind, page=buf.page, sheet=buf.sheet, section=buf.section)
            if keep_overlap:
                tail = _tail_overlap(text, self.overlap)
                if tail:
                    new.parts.append(tail)
        return new

    def _emit_table(self, block: Block, kind: str) -> None:
        header = block.header or []
        rows = block.rows or []
        prefix = f"{block.caption}\n" if block.caption else ""
        whole = prefix + table_to_markdown(header, rows)
        if estimate_tokens(whole) <= self.max_tokens:
            section = block.section
            if kind == "sheet_rows" and rows:
                section = f"Rows 2–{len(rows) + 1}"
            self._emit(whole, kind=kind, page=block.page, sheet=block.sheet, section=section)
            return
        header_tokens = estimate_tokens(table_to_markdown(header, []))
        budget = max(50, self.target - header_tokens)
        group: list[list[str]] = []
        start = 0
        used = 0
        for i, row in enumerate(rows):
            row_tokens = estimate_tokens(_md_row(row))
            if group and used + row_tokens > budget:
                self._emit_rows(block, kind, header, group, start)
                group, used, start = [], 0, i
            group.append(row)
            used += row_tokens
        if group:
            self._emit_rows(block, kind, header, group, start)

    def _emit_rows(self, block: Block, kind: str, header: list[str], group: list[list[str]], start: int) -> None:
        if kind == "sheet_rows":
            # Spreadsheet row numbers: header is row 1.
            section = f"Rows {start + 2}–{start + 1 + len(group)}"
        else:
            section = block.section
        text = table_to_markdown(header, group)
        if block.caption:
            text = f"{block.caption} (continued)\n{text}" if start else f"{block.caption}\n{text}"
        self._emit(text, kind=kind, page=block.page, sheet=block.sheet, section=section)

    # -- main --------------------------------------------------------------
    def add_blocks(self, blocks: list[Block]) -> list[Chunk]:
        start = len(self.chunks)
        buf = _Buffer()
        for block in blocks:
            boundary = (block.page, block.sheet) != (buf.page, buf.sheet)
            if block.kind == "heading":
                buf = self._flush(buf, keep_overlap=False)
                buf = _Buffer(page=block.page, sheet=block.sheet, section=block.section or block.text)
                buf.parts.append(block.text)
                continue
            if block.kind in ("table", "sheet_rows"):
                buf = self._flush(buf, keep_overlap=False)
                self._emit_table(block, "table" if block.kind == "table" else "sheet_rows")
                buf = _Buffer(page=block.page, sheet=block.sheet, section=block.section)
                continue

            kind = block.kind if block.kind in ("ocr", "image") else "text"
            if boundary or block.section != buf.section or kind != buf.kind:
                # A heading-only buffer keeps its heading for the next paragraph.
                heading_only = len(buf.parts) == 1 and buf.section == block.section and not boundary
                if not heading_only:
                    buf = self._flush(buf, keep_overlap=False)
                buf.page, buf.sheet, buf.section, buf.kind = block.page, block.sheet, block.section, kind

            for piece in (
                _split_long_text(block.text, self.target)
                if estimate_tokens(block.text) > self.target
                else [block.text]
            ):
                if buf.parts and buf.tokens() + estimate_tokens(piece) > self.target:
                    buf = self._flush(buf, keep_overlap=True)
                buf.parts.append(piece)
        self._flush(buf, keep_overlap=False)
        return self.chunks[start:]
