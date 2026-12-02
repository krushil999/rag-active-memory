"""Safe text extraction for PDF, DOCX, TXT and Markdown files.

Uploaded files are only ever *parsed* as data. Nothing is executed, and each file's bytes are
checked against its claimed type before parsing.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass

ALLOWED_EXTENSIONS = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".md": "md", ".markdown": "md"}


class ExtractionError(ValueError):
    """Raised when a file is invalid, unsupported, or contains no extractable text."""


@dataclass
class PageText:
    text: str
    page_number: int | None  # 1-based for PDFs; None when the format has no pages


@dataclass
class ExtractedDocument:
    pages: list[PageText]
    page_count: int | None

    @property
    def full_text(self) -> str:
        return "\n\n".join(p.text for p in self.pages if p.text)


def detect_content_type(filename: str) -> str:
    lower = filename.lower()
    for ext, ctype in ALLOWED_EXTENSIONS.items():
        if lower.endswith(ext):
            return ctype
    raise ExtractionError(
        "Unsupported file type. Allowed types: PDF, DOCX, TXT, Markdown (.md)."
    )


def validate_content(data: bytes, content_type: str) -> None:
    """Check that the bytes really look like the claimed type (magic numbers, structure)."""
    if not data:
        raise ExtractionError("The file is empty.")
    if content_type == "pdf":
        if not data[:1024].lstrip().startswith(b"%PDF-"):
            raise ExtractionError("This file does not look like a valid PDF.")
    elif content_type == "docx":
        if not data.startswith(b"PK"):
            raise ExtractionError("This file does not look like a valid DOCX document.")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                if "word/document.xml" not in zf.namelist():
                    raise ExtractionError("DOCX archive is missing word/document.xml.")
        except zipfile.BadZipFile as exc:
            raise ExtractionError("This file is not a valid DOCX archive.") from exc
    else:  # txt / md
        if b"\x00" in data[:8192]:
            raise ExtractionError("Text files must not contain binary data.")


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            text = data.decode(encoding)
            if encoding == "utf-16" and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
                continue
            return text
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    lines = [line.rstrip() for line in text.split("\n")]
    out: list[str] = []
    blank = 0
    for line in lines:
        if line.strip():
            blank = 0
            out.append(line)
        else:
            blank += 1
            if blank <= 1:
                out.append("")
    return "\n".join(out).strip()


def extract_text(data: bytes, content_type: str) -> ExtractedDocument:
    validate_content(data, content_type)

    if content_type == "pdf":
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError

        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise ExtractionError("Encrypted PDFs are not supported.")
            pages = [
                PageText(_clean(page.extract_text() or ""), idx + 1)
                for idx, page in enumerate(reader.pages)
            ]
        except PdfReadError as exc:
            raise ExtractionError(f"Could not read the PDF: {exc}") from exc
        result = ExtractedDocument(pages=pages, page_count=len(pages))

    elif content_type == "docx":
        import docx  # python-docx

        try:
            document = docx.Document(io.BytesIO(data))
        except Exception as exc:  # python-docx raises several unrelated types
            raise ExtractionError(f"Could not read the DOCX file: {exc}") from exc
        parts = [p.text for p in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text.strip() for cell in row.cells))
        # DOCX has no fixed pagination; page numbers are not available.
        result = ExtractedDocument(pages=[PageText(_clean("\n".join(parts)), None)], page_count=None)

    elif content_type in ("txt", "md"):
        result = ExtractedDocument(pages=[PageText(_clean(_decode_text(data)), None)], page_count=None)

    else:
        raise ExtractionError(f"Unsupported content type: {content_type}")

    if not result.full_text.strip():
        raise ExtractionError(
            "No extractable text was found. Scanned PDFs need OCR, which this version does not do."
        )
    return result
