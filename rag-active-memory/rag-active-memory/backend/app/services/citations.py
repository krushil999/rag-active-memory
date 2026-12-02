"""Turn the model's [S1]-style source labels into verified, human-readable citations.

The model only ever sees short labels (S1, S2, ...). We map them back to real retrieved chunks here,
so a citation can only point at a chunk that was actually retrieved. Unknown labels are removed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.vector_store import RetrievedChunk

_MARKER = re.compile(r"\[\s*(S\d+(?:\s*[,;]\s*S\d+)*)\s*\]")


def format_citation(document_name: str, page_number: int | None, chunk_index: int) -> str:
    if page_number:
        return f"[{document_name}, page {page_number}]"
    return f"[{document_name}, chunk {chunk_index}]"


@dataclass
class CitationResult:
    text: str
    used_labels: list[str]
    invalid_labels: list[str]


def resolve_citations(answer: str, sources: dict[str, RetrievedChunk]) -> CitationResult:
    used: list[str] = []
    invalid: list[str] = []

    def repl(match: re.Match) -> str:
        labels = [s.strip() for s in re.split(r"[,;]", match.group(1))]
        rendered: list[str] = []
        for label in labels:
            chunk = sources.get(label)
            if chunk is None:
                invalid.append(label)
                continue
            if label not in used:
                used.append(label)
            cite = format_citation(chunk.document_name, chunk.page_number, chunk.chunk_index)
            if cite not in rendered:
                rendered.append(cite)
        return " ".join(rendered)

    text = _MARKER.sub(repl, answer)
    text = re.sub(r"[ \t]+([.,;:])", r"\1", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return CitationResult(text=text.strip(), used_labels=used, invalid_labels=invalid)
