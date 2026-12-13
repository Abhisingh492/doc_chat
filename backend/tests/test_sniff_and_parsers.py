import io
import zipfile

import pytest

from app.errors import EmptyFile, FileTooLarge, FileTypeMismatch, UnreadableFile, UnsupportedFileType
from app.ingestion.parsers.docx_parser import parse_docx
from app.ingestion.parsers.image_parser import prepare_image
from app.ingestion.parsers.pdf_parser import PdfDocument
from app.ingestion.parsers.xlsx_parser import parse_xlsx
from app.ingestion.sniff import sniff_type, validate_file
from tests.factories import make_docx, make_jpg, make_pdf, make_png, make_xlsx

MB = 1024 * 1024


@pytest.mark.parametrize(
    "factory,expected",
    [(make_pdf, "pdf"), (make_docx, "docx"), (make_xlsx, "xlsx"), (make_png, "png"), (make_jpg, "jpg")],
)
def test_sniff_detects_real_types(factory, expected):
    assert sniff_type(factory()) == expected


def test_sniff_rejects_unknown_and_plain_zip():
    assert sniff_type(b"hello world") is None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("readme.txt", "x")
    assert sniff_type(buf.getvalue()) is None


def test_validate_by_content_not_extension():
    png = make_png()
    with pytest.raises(FileTypeMismatch):
        validate_file(png, "report.pdf", 10 * MB)
    with pytest.raises(UnsupportedFileType):
        validate_file(b"#!/bin/sh\necho hi", "script.pdf", 10 * MB)
    with pytest.raises(UnsupportedFileType):
        validate_file(png, "image.gif", 10 * MB)
    assert validate_file(png, "Scan.PNG", 10 * MB) == "png"
    assert validate_file(make_jpg(), "photo.jpeg", 10 * MB) == "jpg"


def test_validate_size_and_empty():
    with pytest.raises(EmptyFile):
        validate_file(b"", "a.pdf", 10 * MB)
    with pytest.raises(FileTooLarge):
        validate_file(b"%PDF-" + b"0" * 2048, "a.pdf", 1024)


def test_zip_bomb_is_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<w/>")
        zf.writestr("word/bomb.xml", "0" * (60 * MB))
    with pytest.raises(UnreadableFile):
        validate_file(buf.getvalue(), "bomb.docx", 10 * MB)


def test_docx_keeps_headings_paragraphs_tables():
    parsed = parse_docx(make_docx())
    kinds = [b.kind for b in parsed.blocks]
    assert kinds == ["heading", "text", "heading", "text", "table"]
    table = parsed.blocks[-1]
    assert table.header == ["Item", "Allowance"]
    assert table.rows == [["Laptop", "Provided"], ["Stipend", "$500"]]
    assert table.section == "Remote Work Policy > Equipment"


def test_docx_corrupt():
    with pytest.raises(UnreadableFile):
        parse_docx(b"PK\x03\x04garbage")


def test_xlsx_structured_copy_and_blocks():
    parsed = parse_xlsx(make_xlsx(), max_cells=10_000)
    names = [s.name for s in parsed.sheets]
    assert names == ["Orders", "Targets"]
    orders = parsed.sheets[0]
    assert orders.columns == ["Region", "Product", "Units", "Revenue"]
    assert orders.types["Revenue"] == "number" and orders.types["Region"] == "text"
    assert orders.rows[3] == ["East", "Battery", 7, 4200.5]
    assert any(b.kind == "sheet_rows" and b.sheet == "Orders" for b in parsed.blocks)


def test_xlsx_cell_limit_warns():
    parsed = parse_xlsx(make_xlsx(), max_cells=12)
    assert any(w["code"] == "sheet_truncated" for w in parsed.warnings)


def test_pdf_text_tables_and_sections():
    with PdfDocument(make_pdf()) as pdf:
        assert pdf.page_count == 2
        p1 = pdf.extract_page(0)
        assert not p1.needs_ocr
        texts = " ".join(b.text for b in p1.blocks if b.kind in ("text", "heading"))
        assert "Revenue grew 18 percent" in texts
        tables = [b for b in p1.blocks if b.kind == "table"]
        assert tables and tables[0].header == ["Quarter", "Revenue"]
        assert ["Q3", "1.1M"] in tables[0].rows
        # Table text is not duplicated in the running text.
        assert "1.1M" not in texts
        p2 = pdf.extract_page(1)
        assert p2.blocks[0].kind == "heading" and p2.blocks[0].text == "Outlook"
        assert all(b.page == 2 for b in p2.blocks)


def test_pdf_scanned_page_needs_ocr_and_renders():
    with PdfDocument(make_pdf(scanned_page=True)) as pdf:
        assert pdf.page_count == 3
        assert pdf.extract_page(2).needs_ocr
        assert pdf.page_text_chars(2) == 0
        jpeg = pdf.render_page_jpeg(2)
        assert jpeg[:3] == b"\xff\xd8\xff"


def test_pdf_corrupt():
    with pytest.raises(UnreadableFile):
        PdfDocument(b"%PDF-1.4 not really a pdf")


def test_image_prepare_and_corrupt():
    jpeg, size = prepare_image(make_png())
    assert jpeg[:3] == b"\xff\xd8\xff" and size == (900, 500)
    with pytest.raises(UnreadableFile):
        prepare_image(b"\x89PNG\r\n\x1a\nbroken")
