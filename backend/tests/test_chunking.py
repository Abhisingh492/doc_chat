from app.ingestion.chunking import Chunker, estimate_tokens, table_to_markdown
from app.ingestion.models import Block
from app.ingestion.parsers.docx_parser import parse_docx
from tests.factories import make_docx


def _chunker(**kw):
    return Chunker(doc_id="doc1", target_tokens=kw.pop("target", 500), overlap_tokens=kw.pop("overlap", 60),
                   max_tokens=kw.pop("max_tokens", 800), **kw)


def test_heading_starts_chunk_and_sections_are_kept():
    chunks = _chunker().add_blocks(parse_docx(make_docx()).blocks)
    assert chunks[0].text.startswith("Remote Work Policy")
    assert chunks[0].section == "Remote Work Policy"
    equipment = [c for c in chunks if c.section == "Remote Work Policy > Equipment"]
    assert any("stipend of $500" in c.text for c in equipment)
    table = [c for c in chunks if c.kind == "table"]
    assert len(table) == 1 and "| Stipend | $500 |" in table[0].text
    assert table[0].text.startswith("Section: Remote Work Policy > Equipment")
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_long_prose_splits_near_target_with_overlap():
    sentences = [f"Sentence number {i} talks about solar panel output and storage." for i in range(200)]
    blocks = [Block(kind="text", text=" ".join(sentences[i : i + 10]), page=1) for i in range(0, 200, 10)]
    chunks = _chunker(target=120, overlap=30).add_blocks(blocks)
    assert len(chunks) > 5
    for c in chunks:
        assert estimate_tokens(c.text) <= 120 + 40  # target plus overlap slack
    # Consecutive chunks share overlap text.
    tail = chunks[0].text.split(". ")[-1][:30]
    assert tail in chunks[1].text


def test_chunks_never_cross_pages():
    blocks = [Block(kind="text", text="Alpha " * 20, page=1), Block(kind="text", text="Beta " * 20, page=2)]
    chunks = _chunker().add_blocks(blocks)
    assert [c.page for c in chunks] == [1, 2]
    assert chunks[0].chunk_id == "doc1:p1:c0" and chunks[1].chunk_id == "doc1:p2:c0"


def test_small_table_kept_whole():
    block = Block(kind="table", header=["A", "B"], rows=[["1", "2"], ["3", "4"]], page=3)
    chunks = _chunker().add_blocks([block])
    assert len(chunks) == 1
    assert chunks[0].text == table_to_markdown(["A", "B"], [["1", "2"], ["3", "4"]])


def test_large_table_split_repeats_header():
    rows = [[f"Row {i}", f"Value {i * 7}", "some longer description text here"] for i in range(400)]
    block = Block(kind="sheet_rows", header=["Name", "Value", "Notes"], rows=rows, sheet="Data")
    chunks = _chunker(target=300, max_tokens=400).add_blocks([block])
    assert len(chunks) > 3
    for c in chunks:
        assert "| Name | Value | Notes |" in c.text
        assert c.text.startswith("Sheet: Data")
        assert c.section.startswith("Rows ")
    # Every row appears exactly once across the pieces.
    joined = "\n".join(c.text for c in chunks)
    for i in (0, 199, 399):
        assert joined.count(f"| Row {i} |") == 1
    assert chunks[0].section == f"Rows 2–{1 + sum(1 for r in chunks[0].text.splitlines() if r.startswith('| Row '))}"


def test_resume_keeps_global_index():
    c1 = _chunker()
    c1.add_blocks([Block(kind="text", text="page one", page=1)])
    c2 = _chunker(start_index=c1.index)
    out = c2.add_blocks([Block(kind="text", text="page two", page=2)])
    assert out[0].chunk_index == 1 and out[0].chunk_id == "doc1:p2:c0"
