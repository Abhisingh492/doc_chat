"""Detect the real file type from its bytes, not its name.

Only the five supported types are recognised. DOCX and XLSX are both ZIP
containers, so they are told apart by their OOXML part names. A ZIP is also
checked against decompression bombs before any parser opens it.
"""

from __future__ import annotations

import io
import zipfile

from app.api.schemas import EXTENSION_TO_TYPE
from app.errors import EmptyFile, FileTypeMismatch, UnreadableFile, UnsupportedFileType


def sniff_type(data: bytes) -> str | None:
    """Return 'pdf' | 'docx' | 'xlsx' | 'png' | 'jpg', or None when unsupported."""
    head = data[:16]
    if head.startswith(b"%PDF-") or b"%PDF-" in data[:1024]:
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = set(zf.namelist())
        except zipfile.BadZipFile:
            return None
        if "[Content_Types].xml" not in names:
            return None
        if "word/document.xml" in names:
            return "docx"
        if "xl/workbook.xml" in names:
            return "xlsx"
    return None


def check_zip_safety(data: bytes) -> None:
    from app.config import get_settings

    s = get_settings()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
    except zipfile.BadZipFile:
        raise UnreadableFile("The file is not a valid Office document.") from None
    if len(infos) > s.zip_max_entries:
        raise UnreadableFile("The document has too many internal parts to process safely.")
    total = sum(i.file_size for i in infos)
    compressed = max(1, sum(i.compress_size for i in infos))
    if total > s.zip_max_uncompressed_mb * 1024 * 1024 or total / compressed > s.zip_max_ratio:
        raise UnreadableFile("The document expands to an unsafe size and was rejected.")


def validate_file(data: bytes, filename: str, max_bytes: int) -> str:
    """Validate size and content type. Returns the detected file type."""
    from app.errors import FileTooLarge

    if not data:
        raise EmptyFile("The file is empty.")
    if len(data) > max_bytes:
        raise FileTooLarge(f"Files can be at most {max_bytes // (1024 * 1024)} MB.")

    detected = sniff_type(data)
    if detected is None:
        raise UnsupportedFileType(
            "Unsupported file type. Upload a PDF, DOCX, XLSX, PNG or JPG file."
        )
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    claimed = EXTENSION_TO_TYPE.get(ext)
    if claimed is None:
        raise UnsupportedFileType(
            "Unsupported file extension. Upload a PDF, DOCX, XLSX, PNG or JPG file."
        )
    if claimed != detected:
        raise FileTypeMismatch(
            f"The file is named '{ext}' but its content is {detected.upper()}. "
            "Rename it or upload the original file."
        )
    if detected in ("docx", "xlsx"):
        check_zip_safety(data)
    return detected
