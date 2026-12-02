"""Split extracted text into overlapping chunks while keeping page metadata."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.extraction import ExtractedDocument


@dataclass
class Chunk:
    text: str
    chunk_index: int
    page_number: int | None


_TOKEN = re.compile(r"\S+\s*")
_BOUNDARY = re.compile(r"([.!?:;]\s+|\n\s*)$")


def split_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Greedy word-based splitter with character budgets.

    Chunks prefer to end at a sentence or line boundary once they are 70% full, and each new chunk
    starts with roughly `chunk_overlap` characters (whole words) from the end of the previous one.
    """
    tokens = _TOKEN.findall(text)
    chunks: list[str] = []
    start = 0
    while start < len(tokens):
        length, end = 0, start
        while end < len(tokens) and (length + len(tokens[end]) <= chunk_size or end == start):
            length += len(tokens[end])
            end += 1
            if length >= chunk_size * 0.7 and _BOUNDARY.search(tokens[end - 1]):
                break
        chunks.append("".join(tokens[start:end]).strip())
        if end >= len(tokens):
            break
        # step back over whole words until we have about `chunk_overlap` characters of overlap
        back, overlap_len = end, 0
        while back > start + 1 and overlap_len + len(tokens[back - 1]) <= chunk_overlap:
            back -= 1
            overlap_len += len(tokens[back])
        start = back
    return [c for c in chunks if c]


def chunk_document(doc: ExtractedDocument, chunk_size: int, chunk_overlap: int) -> list[Chunk]:
    """Chunk each page separately so every chunk maps to exactly one page."""
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")
    chunks: list[Chunk] = []
    for page in doc.pages:
        if not page.text.strip():
            continue
        for piece in split_text(page.text, chunk_size, chunk_overlap):
            chunks.append(Chunk(text=piece, chunk_index=len(chunks), page_number=page.page_number))
    return chunks


def build_chunk_metadata(
    chunk: Chunk,
    *,
    document_id: str,
    document_name: str,
    content_type: str,
    upload_timestamp: int,
    owner_id: str,
) -> dict:
    """Metadata stored alongside each vector. Chroma metadata values must be scalars (no None)."""
    meta = {
        "document_id": document_id,
        "document_name": document_name,
        "chunk_index": chunk.chunk_index,
        "upload_timestamp": upload_timestamp,
        "content_type": content_type,
        "owner_id": owner_id,
        "page_number": chunk.page_number if chunk.page_number is not None else -1,
    }
    return meta
