"""Intermediate representation shared by parsers and the chunker."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

BlockKind = Literal["heading", "text", "table", "ocr", "image", "sheet_rows"]


@dataclass
class Block:
    kind: BlockKind
    text: str = ""
    page: int | None = None  # 1-based, PDFs only
    sheet: str | None = None  # XLSX only
    section: str | None = None  # nearest heading path
    # Tables keep their rows so the chunker can split them and repeat the header.
    header: list[str] | None = None
    rows: list[list[str]] | None = None
    caption: str | None = None


@dataclass
class Chunk:
    chunk_id: str
    text: str
    kind: str
    chunk_index: int
    page: int | None = None
    sheet: str | None = None
    section: str | None = None
    injection_suspect: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def label(self) -> str:
        if self.page is not None:
            base = f"Page {self.page}"
        elif self.sheet:
            base = f"Sheet {self.sheet}"
        elif self.kind in ("image", "ocr"):
            base = "Image"
        elif self.section:
            return self.section  # DOCX: the heading path is the location
        else:
            base = "Document"
        return f"{base} · {self.section}" if self.section else base

    def to_document(self, *, document_id: str, file_type: str) -> dict[str, Any]:
        """Shape stored in Pinecone. Undeclared fields become filterable metadata;
        Pinecone rejects nulls, so absent values are simply left out."""
        doc: dict[str, Any] = {
            "_id": self.chunk_id,
            "chunk_text": self.text,
            "document_id": document_id,
            "file_type": file_type,
            "kind": self.kind,
            "chunk_index": self.chunk_index,
            "label": self.label()[:200],
            "injection_suspect": self.injection_suspect,
        }
        if self.page is not None:
            doc["page"] = self.page
        if self.sheet:
            doc["sheet"] = self.sheet[:100]
        if self.section:
            doc["section"] = self.section[:300]
        return doc


@dataclass
class SheetData:
    """Structured copy of one worksheet, used by the spreadsheet query tool."""

    name: str
    columns: list[str]
    types: dict[str, str]  # column -> "number" | "date" | "text" | "bool"
    rows: list[list[Any]]
    truncated: bool = False

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "columns": self.columns,
            "types": self.types,
            "rows": self.rows,
            "truncated": self.truncated,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "SheetData":
        return cls(
            name=data["name"],
            columns=list(data["columns"]),
            types=dict(data["types"]),
            rows=[list(r) for r in data["rows"]],
            truncated=bool(data.get("truncated", False)),
        )


@dataclass
class ParsedDocument:
    blocks: list[Block]
    pages: int | None = None
    ocr_pages: int = 0
    sheets: list[SheetData] = field(default_factory=list)
    warnings: list[dict[str, str]] = field(default_factory=list)
