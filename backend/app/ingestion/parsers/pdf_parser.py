"""PDF: per-page text and tables (pdfplumber); page rendering for OCR (pypdfium2).

Pages are processed one at a time so ingestion can stop after any page and
resume in the next request.
"""

from __future__ import annotations

import io
import re
import statistics
from dataclasses import dataclass

from app.config import get_settings
from app.errors import UnreadableFile
from app.ingestion.models import Block


def _clean(text: str) -> str:
    text = text.replace(" ", " ")
    return re.sub(r"[ \t]+", " ", text).strip()


def _cell(value: object) -> str:
    return _clean(str(value)).replace("\n", " ") if value is not None else ""


@dataclass
class PageResult:
    blocks: list[Block]
    needs_ocr: bool
    char_count: int


class PdfDocument:
    def __init__(self, data: bytes) -> None:
        try:
            import pdfplumber

            self._pdf = pdfplumber.open(io.BytesIO(data))
            self.page_count = len(self._pdf.pages)
        except Exception as exc:
            msg = str(exc).lower()
            if "password" in msg or "encrypt" in msg:
                raise UnreadableFile("The PDF is password-protected and cannot be read.") from exc
            raise UnreadableFile("The PDF could not be read. It may be corrupt.") from exc
        if self.page_count == 0:
            raise UnreadableFile("The PDF has no pages.")
        self._data = data
        self._section: str | None = None  # carries across pages

    def close(self) -> None:
        try:
            self._pdf.close()
        except Exception:
            pass

    def __enter__(self) -> "PdfDocument":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------
    def page_text_chars(self, index: int) -> int:
        """Cheap pre-scan used to count how many pages will need OCR."""
        try:
            text = self._pdf.pages[index].extract_text() or ""
        except Exception:
            return 0
        return len(re.sub(r"\s", "", text))

    def set_section(self, section: str | None) -> None:
        self._section = section

    @property
    def section(self) -> str | None:
        return self._section

    def extract_page(self, index: int) -> PageResult:
        page_no = index + 1
        try:
            page = self._pdf.pages[index]
            found = [t for t in page.find_tables() if t.bbox]
        except Exception as exc:
            raise UnreadableFile(f"Page {page_no} of the PDF could not be read.") from exc

        # Keep only real tables (>= 2 rows and >= 2 columns). Anything else stays
        # in the running text, so no characters are lost.
        tables = []
        table_rows: list[list[list[str]]] = []
        for t in found:
            try:
                rows = [[_cell(c) for c in row] for row in t.extract()]
            except Exception:
                continue
            rows = [r for r in rows if any(r)]
            if len(rows) >= 2 and max(len(r) for r in rows) >= 2:
                tables.append(t)
                table_rows.append(rows)

        def outside_tables(obj: dict) -> bool:
            if obj.get("object_type") != "char":
                return True
            x = (obj["x0"] + obj["x1"]) / 2
            y = (obj["top"] + obj["bottom"]) / 2
            return not any(t.bbox[0] <= x <= t.bbox[2] and t.bbox[1] <= y <= t.bbox[3] for t in tables)

        try:
            text_page = page.filter(outside_tables) if tables else page
            lines = text_page.extract_text_lines(return_chars=True)
        except Exception:
            lines = []

        items: list[tuple[float, Block]] = []
        sizes = [c["size"] for ln in lines for c in ln.get("chars", []) if c.get("size")]
        body_size = statistics.median(sizes) if sizes else 0.0

        para: list[str] = []
        para_top = 0.0
        last_bottom: float | None = None

        def flush_para() -> None:
            nonlocal para
            if para:
                text = _clean(" ".join(para))
                if text:
                    items.append((para_top, Block(kind="text", text=text, page=page_no)))
                para = []

        for ln in lines:
            text = _clean(ln.get("text", ""))
            if not text:
                continue
            chars = ln.get("chars", [])
            size = statistics.mean([c["size"] for c in chars if c.get("size")] or [body_size])
            is_heading = (
                body_size > 0 and size >= body_size * get_settings().pdf_heading_font_ratio and len(text) <= 120 and not text.endswith(".")
            )
            gap = (ln["top"] - last_bottom) if last_bottom is not None else 0.0
            line_h = max(1.0, ln["bottom"] - ln["top"])
            if is_heading:
                flush_para()
                items.append((ln["top"], Block(kind="heading", text=text, page=page_no)))
            else:
                if para and gap > line_h * 0.9:
                    flush_para()
                if not para:
                    para_top = ln["top"]
                para.append(text)
            last_bottom = ln["bottom"]
        flush_para()

        for t, rows in zip(tables, table_rows, strict=True):
            items.append((t.bbox[1], Block(kind="table", header=rows[0], rows=rows[1:], page=page_no)))

        items.sort(key=lambda it: it[0])
        blocks: list[Block] = []
        for _, block in items:
            if block.kind == "heading":
                self._section = block.text[:200]
            block.section = self._section
            blocks.append(block)

        char_count = sum(len(re.sub(r"\s", "", b.text)) for b in blocks) + sum(
            len("".join(c for row in (b.rows or []) for c in row)) for b in blocks
        )
        return PageResult(blocks=blocks, needs_ocr=char_count < get_settings().ocr_min_text_chars, char_count=char_count)

    def render_page_jpeg(self, index: int) -> bytes:
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(self._data)
        try:
            page = pdf[index]
            width, height = page.get_size()
            scale = min(3.0, get_settings().ocr_image_max_px / max(width, height, 1))
            image = page.render(scale=scale).to_pil().convert("RGB")
            buf = io.BytesIO()
            image.save(buf, format="JPEG", quality=85)
            return buf.getvalue()
        finally:
            pdf.close()
