"""Resumable ingestion: download → validate → parse/OCR → chunk → index → verify.

Each request works for at most INGEST_TIME_BUDGET_S. If work remains (usually
OCR paced by Groq's per-minute token limit), it yields a `continue` event with
a signed cursor, and the next request resumes from there. Chunk IDs are
deterministic, so re-processing a page after a failure overwrites rather than
duplicates.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import asdict, dataclass, field
from typing import Any, AsyncIterator

from app.config import get_settings
from app.errors import AppError, EmptyFile, FileTypeMismatch, RateLimited
from app.ingestion.chunking import Chunker
from app.ingestion.models import Block, Chunk
from app.ingestion.ocr import ocr_image
from app.ingestion.sniff import validate_file
from app.observability.tracing import Obs
from app.retrieval.pinecone_store import get_vector_store
from app.security.guardrails import detect_injection
from app.security.session import Session, sign_blob, verify_blob
from app.storage.blob import STRUCTURED_PREFIX, get_blob_store

log = logging.getLogger("docchat.ingest")

Event = tuple[str, dict[str, Any]]


@dataclass
class Cursor:
    phase: str = "parse"  # "parse" | "verify"
    next_page: int = 0
    chunk_index: int = 0
    chunk_count: int = 0
    ocr_used: int = 0
    ocr_pages: list[int] | None = None  # 0-based pages allowed to OCR; None = not scanned yet
    pages_total: int = 0
    section: str | None = None
    injection_flags: int = 0
    structured_url: str = ""
    sections: int = 0
    probe_id: str = ""  # last indexed chunk: a search for it proves the index is queryable
    probe_text: str = ""
    sheets: list[str] = field(default_factory=list)

    def to_token(self, doc_id: str) -> str:
        return sign_blob({"doc": doc_id, **asdict(self)}, "cursor")

    @classmethod
    def from_token(cls, token: str | None, doc_id: str) -> "Cursor":
        if not token:
            return cls()
        data = verify_blob(token, "cursor")
        if data.pop("doc", None) != doc_id:
            from app.errors import InvalidSession

            raise InvalidSession("Ingestion cursor does not belong to this document.")
        return cls(**data)


def _progress(stage: str, message: str, progress: float, **extra: Any) -> Event:
    return "progress", {"stage": stage, "message": message, "progress": round(min(max(progress, 0.0), 1.0), 3), **extra}


def _ocr_heading(text: str) -> str | None:
    """First line of OCR text, if it looks like a heading (short, no sentence punctuation)."""
    for line in text.splitlines():
        line = line.strip().lstrip("#").strip().strip("*").strip()
        if not line:
            continue
        if len(line) <= 80 and not line.endswith((".", ",", ";", ":")) and not line.startswith("|"):
            return line[:200]
        return None
    return None


def _flag_injections(chunks: list[Chunk]) -> int:
    flagged = 0
    for c in chunks:
        result = detect_injection(c.text)
        if result.flagged:
            c.injection_suspect = True
            c.extra["injection_reasons"] = result.reasons
            flagged += 1
    return flagged


class Ingestor:
    def __init__(self, session: Session, cursor: Cursor, trace: Obs) -> None:
        self.s = get_settings()
        self.session = session
        self.cursor = cursor
        self.trace = trace
        self.store = get_vector_store()
        self.blob = get_blob_store()
        self.started = time.monotonic()
        self.deadline = self.started + self.s.ingest_time_budget_s
        self.chunker = Chunker(
            doc_id=session.doc_id,
            target_tokens=self.s.chunk_target_tokens,
            overlap_tokens=self.s.chunk_overlap_tokens,
            max_tokens=self.s.chunk_max_tokens,
            start_index=cursor.chunk_index,
        )
        self.warnings: list[dict[str, str]] = []

    def time_left(self) -> float:
        return self.deadline - time.monotonic()

    async def _index(self, chunks: list[Chunk]) -> None:
        if not chunks:
            return
        flagged = _flag_injections(chunks)
        if flagged and self.cursor.injection_flags == 0:
            self.warnings.append(
                {
                    "code": "prompt_injection_suspected",
                    "message": "Some passages contain instruction-like text. They are treated strictly as document data.",
                }
            )
        self.cursor.injection_flags += flagged
        docs = [c.to_document(document_id=self.session.doc_id, file_type=self.session.file_type) for c in chunks]
        with self.trace.span("index.upsert", input={"chunks": len(docs)}) as span:
            started = time.monotonic()
            await self.store.upsert(self.session.namespace, docs)
            span.update(output={"upserted": len(docs), "flagged": flagged},
                        metadata={"latency_ms": int((time.monotonic() - started) * 1000)})
        self.cursor.chunk_count += len(docs)
        self.cursor.chunk_index = self.chunker.index
        self.cursor.sections += len({c.section for c in chunks if c.section})
        self.cursor.probe_id, self.cursor.probe_text = chunks[-1].chunk_id, chunks[-1].text[:300]

    def _drain_warnings(self) -> list[Event]:
        events = [("warning", w) for w in self.warnings]
        self.warnings = []
        return events

    # -- entry point ---------------------------------------------------------
    async def run(self) -> AsyncIterator[Event]:
        if self.cursor.phase == "verify":
            async for ev in self._verify():
                yield ev
            return

        yield _progress("downloading", "Fetching the uploaded file", 0.02)
        with self.trace.span("download") as span:
            data = await self.blob.get_bytes(self.session.blob_url)
            span.update(output={"bytes": len(data)})

        yield _progress("validating", "Checking the file", 0.05)
        with self.trace.span("validate", as_type="guardrail") as span:
            detected = validate_file(data, self.session.filename, self.s.max_file_bytes)
            span.update(output={"detected_type": detected})
        if detected != self.session.file_type:
            raise FileTypeMismatch("The file content does not match the registered file type.")

        if self.cursor.phase == "parse":
            ft = self.session.file_type
            if ft == "pdf":
                async for ev in self._pdf(data):
                    yield ev
                    if ev[0] == "continue":
                        return
            elif ft == "docx":
                async for ev in self._docx(data):
                    yield ev
            elif ft == "xlsx":
                async for ev in self._xlsx(data):
                    yield ev
            else:
                async for ev in self._image(data):
                    yield ev
            for ev in self._drain_warnings():
                yield ev
            self.cursor.phase = "verify"

        async for ev in self._verify():
            yield ev

    # -- PDF -----------------------------------------------------------------
    async def _pdf(self, data: bytes) -> AsyncIterator[Event]:
        from app.ingestion.parsers.pdf_parser import PdfDocument

        with PdfDocument(data) as pdf:
            cur = self.cursor
            cur.pages_total = pdf.page_count
            if cur.ocr_pages is None:
                yield _progress("parsing", f"Scanning {pdf.page_count} pages", 0.08)
                scanned = await asyncio.to_thread(
                    lambda: [i for i in range(pdf.page_count) if pdf.page_text_chars(i) < self.s.ocr_min_text_chars]
                )
                cur.ocr_pages = scanned[: self.s.max_ocr_pages]
                if len(scanned) > self.s.max_ocr_pages:
                    skipped = [p + 1 for p in scanned[self.s.max_ocr_pages:]]
                    self.warnings.append(
                        {
                            "code": "ocr_page_limit",
                            "message": (
                                f"{len(scanned)} pages have no text layer; only the first "
                                f"{self.s.max_ocr_pages} were OCR'd. Skipped pages: "
                                + ", ".join(map(str, skipped[:20]))
                                + ("…" if len(skipped) > 20 else "")
                            ),
                        }
                    )
            pdf.set_section(cur.section)
            pending: list[Chunk] = []
            start_page = cur.next_page

            for i in range(cur.next_page, pdf.page_count):
                page_no = i + 1
                needs_ocr_now = i in (cur.ocr_pages or [])
                reserve = self.s.ocr_time_reserve_s if needs_ocr_now else 8.0
                if self.time_left() < reserve and i > cur.next_page:
                    await self._index(pending)
                    cur.next_page = i
                    cur.section = pdf.section
                    for ev in self._drain_warnings():
                        yield ev
                    yield "continue", {"cursor": cur.to_token(self.session.doc_id)}
                    return

                frac = 0.1 + 0.75 * (i / max(1, pdf.page_count))
                result = await asyncio.to_thread(pdf.extract_page, i)
                blocks = result.blocks
                if result.needs_ocr:
                    if needs_ocr_now:
                        yield _progress("ocr", f"Reading scanned page {page_no} of {pdf.page_count}", frac,
                                        pages_done=i, pages_total=pdf.page_count)
                        jpeg = await asyncio.to_thread(pdf.render_page_jpeg, i)
                        try:
                            text, description, _ = await ocr_image(
                                jpeg, context=f"Page {page_no} of a PDF document.", describe_fully=False,
                                obs=self.trace, deadline=self.deadline, name=f"ocr.page_{page_no}",
                            )
                        except RateLimited:
                            if i == start_page:
                                raise  # no progress at all in this request: surface the error
                            # Out of time waiting for the per-minute limit: resume here next request.
                            await self._index(pending)
                            cur.next_page = i
                            cur.section = pdf.section
                            for ev in self._drain_warnings():
                                yield ev
                            yield "continue", {"cursor": cur.to_token(self.session.doc_id)}
                            return
                        cur.ocr_used += 1
                        blocks = []
                        heading = _ocr_heading(text)
                        if heading:  # a scanned page starts its own section (e.g. "BOARD APPROVAL")
                            pdf.set_section(heading)
                        if text:
                            blocks.append(Block(kind="ocr", text=text, page=page_no, section=pdf.section))
                        if description:
                            blocks.append(Block(kind="ocr", text=f"[Visual content] {description}", page=page_no, section=pdf.section))
                    # pages over the OCR limit are skipped (already warned)
                else:
                    yield _progress("parsing", f"Reading page {page_no} of {pdf.page_count}", frac,
                                    pages_done=i, pages_total=pdf.page_count)

                pending.extend(self.chunker.add_blocks(blocks))
                if len(pending) >= 90:
                    yield _progress("indexing", f"Indexing pages up to {page_no}", frac)
                    await self._index(pending)
                    pending = []
                    cur.next_page = i + 1
                    cur.section = pdf.section

            yield _progress("indexing", "Indexing the last pages", 0.86)
            await self._index(pending)
            cur.next_page = pdf.page_count
            cur.section = pdf.section

    # -- DOCX ----------------------------------------------------------------
    async def _docx(self, data: bytes) -> AsyncIterator[Event]:
        from app.ingestion.parsers.docx_parser import parse_docx

        yield _progress("parsing", "Reading headings, paragraphs and tables", 0.2)
        with self.trace.span("parse.docx") as span:
            parsed = await asyncio.to_thread(parse_docx, data)
            span.update(output={"blocks": len(parsed.blocks)})
        yield _progress("chunking", "Splitting into passages", 0.45)
        chunks = self.chunker.add_blocks(parsed.blocks)
        yield _progress("indexing", f"Indexing {len(chunks)} passages", 0.6)
        await self._index(chunks)

    # -- XLSX ----------------------------------------------------------------
    async def _xlsx(self, data: bytes) -> AsyncIterator[Event]:
        from app.ingestion.parsers.xlsx_parser import parse_xlsx

        yield _progress("parsing", "Reading sheets", 0.2)
        with self.trace.span("parse.xlsx") as span:
            parsed = await asyncio.to_thread(parse_xlsx, data, max_cells=self.s.max_sheet_cells)
            span.update(output={"sheets": [sh.name for sh in parsed.sheets]})
        self.warnings.extend(parsed.warnings)
        if parsed.sheets:
            yield _progress("parsing", "Saving a structured copy for calculations", 0.35)
            pathname = f"{STRUCTURED_PREFIX}{self.session.created_at}-{self.session.doc_id}.json"
            self.cursor.structured_url = await self.blob.put_json(
                pathname, {"sheets": [sh.to_json() for sh in parsed.sheets]}
            )
            self.cursor.sheets = [sh.name for sh in parsed.sheets]
        yield _progress("chunking", "Splitting rows into passages", 0.45)
        chunks = self.chunker.add_blocks(parsed.blocks)
        yield _progress("indexing", f"Indexing {len(chunks)} passages", 0.6)
        await self._index(chunks)

    # -- PNG / JPG -------------------------------------------------------------
    async def _image(self, data: bytes) -> AsyncIterator[Event]:
        from app.ingestion.parsers.image_parser import prepare_image

        yield _progress("ocr", "Reading and describing the image", 0.2)
        jpeg, size = await asyncio.to_thread(prepare_image, data)
        text, description, _ = await ocr_image(
            jpeg, context=f"An uploaded image file named '{self.session.filename}' ({size[0]}x{size[1]} px).",
            describe_fully=True, obs=self.trace, deadline=self.deadline, name="ocr.image",
        )
        self.cursor.ocr_used = 1
        blocks: list[Block] = []
        if description:
            blocks.append(Block(kind="image", text=f"Image description: {description}", section="Image description"))
        if text:
            blocks.append(Block(kind="ocr", text=text, section="Text in image"))
        yield _progress("chunking", "Splitting into passages", 0.6)
        chunks = self.chunker.add_blocks(blocks)
        yield _progress("indexing", f"Indexing {len(chunks)} passages", 0.7)
        await self._index(chunks)

    # -- verify ----------------------------------------------------------------
    async def _verify(self) -> AsyncIterator[Event]:
        cur = self.cursor
        if cur.chunk_count == 0:
            raise EmptyFile("No readable text was found in this file.")
        yield _progress("finalizing", "Waiting for the search index to be ready", 0.9)
        poll = self.s.index_poll_interval_s
        verify_until = min(self.deadline, time.monotonic() + self.s.index_ready_timeout_s)
        with self.trace.span("index.verify", input={"expected": cur.chunk_count}) as span:
            while True:
                indexed = await self.store.count(self.session.namespace)
                if indexed >= cur.chunk_count:
                    span.update(output={"indexed": indexed})
                    break
                # record_count is eventually consistent and can lag well behind search.
                # If a BM25 search already finds the last chunk we wrote, the document is queryable.
                if cur.probe_id and cur.probe_text:
                    hits = await self.store.text_search(self.session.namespace, cur.probe_text, 10)
                    if any(h.id == cur.probe_id for h in hits):
                        span.update(output={"indexed": indexed, "search_probe": "ok"})
                        break
                if time.monotonic() + poll > verify_until:
                    span.update(output={"indexed": indexed, "continued": True})
                    yield "continue", {"cursor": cur.to_token(self.session.doc_id)}
                    return
                yield _progress("finalizing", f"Indexed {indexed} of {cur.chunk_count} passages", 0.92,
                                pages_done=indexed, pages_total=cur.chunk_count)
                await asyncio.sleep(poll)
                poll = min(poll * 1.5, 5.0)

        self.session.ready = True
        self.session.chunk_count = cur.chunk_count
        self.session.structured_url = cur.structured_url
        summary: dict[str, Any] = {"ocr_pages": cur.ocr_used, "sections": cur.sections}
        if self.session.file_type == "pdf":
            summary["pages"] = cur.pages_total
        if cur.sheets:
            summary["sheets"] = cur.sheets
        yield "ready", {
            "document_id": self.session.doc_id,
            "chunk_count": cur.chunk_count,
            "session_token": self.session.to_token(),
            "summary": summary,
        }


async def run_ingest(session: Session, cursor_token: str | None, trace: Obs) -> AsyncIterator[Event]:
    cursor = Cursor.from_token(cursor_token, session.doc_id)
    ingestor = Ingestor(session, cursor, trace)
    try:
        async for ev in ingestor.run():
            yield ev
    except AppError:
        raise
    except Exception:
        log.exception("Ingestion failed")
        raise
