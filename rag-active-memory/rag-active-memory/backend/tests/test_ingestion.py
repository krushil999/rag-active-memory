"""1. Document text extraction  2. Chunking and metadata preservation."""

import io

import docx
import pytest
from fpdf import FPDF

from app.services.chunking import build_chunk_metadata, chunk_document
from app.services.extraction import ExtractionError, detect_content_type, extract_text


def make_pdf(pages: list[str]) -> bytes:
    pdf = FPDF()
    for text in pages:
        pdf.add_page()
        pdf.set_font("Helvetica", size=11)
        pdf.multi_cell(0, 6, text)
    return bytes(pdf.output())


def make_docx(paragraphs: list[str]) -> bytes:
    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_pdf_extraction_keeps_page_numbers():
    data = make_pdf(["Alpha page talks about rockets.", "Beta page talks about oceans."])
    doc = extract_text(data, "pdf")
    assert doc.page_count == 2
    assert [p.page_number for p in doc.pages] == [1, 2]
    assert "rockets" in doc.pages[0].text and "oceans" in doc.pages[1].text


def test_docx_txt_md_extraction():
    assert "Hello DOCX" in extract_text(make_docx(["Hello DOCX", "Second para"]), "docx").full_text
    assert extract_text("Plain text ✓".encode(), "txt").full_text == "Plain text ✓"
    assert "# Title" in extract_text(b"# Title\n\nBody", "md").full_text


@pytest.mark.parametrize(
    "data,ctype",
    [(b"not a pdf", "pdf"), (b"PK\x03\x04garbage", "docx"), (b"abc\x00\x01", "txt"), (b"", "txt")],
)
def test_invalid_content_is_rejected(data, ctype):
    with pytest.raises(ExtractionError):
        extract_text(data, ctype)


def test_unsupported_extension_rejected():
    with pytest.raises(ExtractionError):
        detect_content_type("malware.exe")
    assert detect_content_type("Notes.MD") == "md"


def test_chunking_overlaps_and_preserves_metadata():
    data = make_pdf([" ".join(f"word{i}" for i in range(300)), "Second page short text."])
    doc = extract_text(data, "pdf")
    chunks = chunk_document(doc, chunk_size=300, chunk_overlap=60)
    assert len(chunks) >= 3
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert chunks[-1].page_number == 2 and chunks[0].page_number == 1
    # overlap: the end of chunk 0 appears at the start of chunk 1
    tail = chunks[0].text.split()[-3:]
    assert all(w in chunks[1].text for w in tail)

    meta = build_chunk_metadata(chunks[0], document_id="d" * 32, document_name="a.pdf", content_type="pdf",
                                upload_timestamp=123, owner_id="u1")
    assert meta == {"document_id": "d" * 32, "document_name": "a.pdf", "chunk_index": 0, "upload_timestamp": 123,
                    "content_type": "pdf", "owner_id": "u1", "page_number": 1}


def test_chunk_overlap_must_be_smaller():
    doc = extract_text(b"some text", "txt")
    with pytest.raises(ValueError):
        chunk_document(doc, 100, 100)
