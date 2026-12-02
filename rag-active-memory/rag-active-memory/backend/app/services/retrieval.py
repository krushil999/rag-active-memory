"""Metadata-aware retrieval and retrieval-quality evaluation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, time, timezone

from app.services.ai_schemas import RewritePlan
from app.services.embeddings import EmbeddingProvider
from app.services.vector_store import RetrievedChunk, VectorStore

_WORD = re.compile(r"[a-z0-9]+")
STOPWORDS = set(
    "a an the and or of to in on for with by is are was were be been it this that these those what which who whom "
    "how why when where do does did can could should would will about from as at into than then there their they "
    "you your i me my we our us he she his her its not no yes if so but also any all some more most other such".split()
)


def content_tokens(text: str) -> set[str]:
    return {t for t in _WORD.findall(text.lower()) if t not in STOPWORDS and len(t) > 2}


@dataclass
class RetrievalQuality:
    quality: str  # good | weak | none
    num_results: int
    num_above_threshold: int
    top_similarity: float | None
    mean_similarity: float | None
    keyword_coverage: float | None
    note: str


@dataclass
class FilterSpec:
    """Validated retrieval filters. Only these fields can ever reach the vector database."""

    owner_id: str
    document_ids: list[str] = field(default_factory=list)
    content_types: list[str] = field(default_factory=list)
    uploaded_after: datetime | None = None
    uploaded_before: datetime | None = None
    page_numbers: list[int] = field(default_factory=list)

    def to_where(self) -> dict:
        clauses: list[dict] = [{"owner_id": self.owner_id}]
        if self.document_ids:
            clauses.append({"document_id": {"$in": self.document_ids}})
        if self.content_types:
            clauses.append({"content_type": {"$in": self.content_types}})
        if self.uploaded_after:
            clauses.append({"upload_timestamp": {"$gte": int(self.uploaded_after.timestamp())}})
        if self.uploaded_before:
            clauses.append({"upload_timestamp": {"$lte": int(self.uploaded_before.timestamp())}})
        if self.page_numbers:
            clauses.append({"page_number": {"$in": self.page_numbers}})
        return clauses[0] if len(clauses) == 1 else {"$and": clauses}

    def describe(self) -> dict:
        out: dict = {}
        if self.document_ids:
            out["document_ids"] = self.document_ids
        if self.content_types:
            out["content_types"] = self.content_types
        if self.uploaded_after:
            out["uploaded_after"] = self.uploaded_after.isoformat()
        if self.uploaded_before:
            out["uploaded_before"] = self.uploaded_before.isoformat()
        if self.page_numbers:
            out["page_numbers"] = self.page_numbers
        return out

    def relaxed(self) -> "FilterSpec":
        """Same scope (owner and explicit documents), without model-derived narrowing."""
        return FilterSpec(owner_id=self.owner_id, document_ids=self.document_ids)


def build_filters(
    owner_id: str,
    plan: RewritePlan,
    *,
    request_filters,
    metadata_filters_enabled: bool,
) -> FilterSpec:
    spec = FilterSpec(owner_id=owner_id, document_ids=list(plan.selected_document_ids))
    if request_filters is not None:
        spec.content_types = list(request_filters.content_types)
        spec.uploaded_after = request_filters.uploaded_after
        spec.uploaded_before = request_filters.uploaded_before
        spec.page_numbers = list(request_filters.page_numbers)
    if metadata_filters_enabled:
        mf = plan.metadata_filters
        if mf.content_types and not spec.content_types:
            spec.content_types = list(mf.content_types)
        if mf.page_numbers and not spec.page_numbers:
            spec.page_numbers = list(mf.page_numbers)
        tc = plan.time_constraints
        if tc.applies_to == "document_upload":
            if tc.start_date and not spec.uploaded_after:
                spec.uploaded_after = datetime.combine(datetime.fromisoformat(tc.start_date).date(), time.min, timezone.utc)
            if tc.end_date and not spec.uploaded_before:
                spec.uploaded_before = datetime.combine(datetime.fromisoformat(tc.end_date).date(), time.max, timezone.utc)
    return spec


def _near_duplicate(a: str, b: str) -> bool:
    ta, tb = content_tokens(a), content_tokens(b)
    if not ta or not tb:
        return a.strip() == b.strip()
    return len(ta & tb) / len(ta | tb) >= 0.85


def dedupe(chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    kept: list[RetrievedChunk] = []
    for c in chunks:
        if not any(_near_duplicate(c.text, k.text) for k in kept):
            kept.append(c)
    return kept


def retrieve(store: VectorStore, embedder: EmbeddingProvider, query: str, spec: FilterSpec, top_k: int) -> list[RetrievedChunk]:
    embedding = embedder.embed_query(query)
    # Over-fetch so de-duplication still leaves top_k results.
    raw = store.query(embedding, top_k=top_k * 2, where=spec.to_where())
    raw.sort(key=lambda c: c.similarity, reverse=True)
    return dedupe(raw)[:top_k]


def evaluate_retrieval(chunks: list[RetrievedChunk], threshold: float, keywords: list[str]) -> RetrievalQuality:
    """Judge retrieval quality from similarity scores and keyword coverage.

    Scores are cosine *similarities* (converted from Chroma's cosine distance), compared against a
    minimum-similarity threshold. This is separate from answer confidence.
    """
    if not chunks:
        return RetrievalQuality("none", 0, 0, None, None, None, "No chunks matched the query and filters.")
    sims = [c.similarity for c in chunks]
    top = max(sims)
    above = [s for s in sims if s >= threshold]
    coverage = None
    kw_tokens = set().union(*(content_tokens(k) for k in keywords)) if keywords else set()
    if kw_tokens:
        text_tokens = set().union(*(content_tokens(c.text) for c in chunks))
        coverage = len(kw_tokens & text_tokens) / len(kw_tokens)

    if top < threshold * 0.75:
        quality, note = "none", f"Best similarity {top:.2f} is far below the threshold {threshold:.2f}."
    elif not above or (len(above) == 1 and top < threshold + 0.08):
        quality, note = "weak", f"Only {len(above)} chunk(s) reached the threshold {threshold:.2f} (best {top:.2f})."
    else:
        quality, note = "good", f"{len(above)} chunk(s) reached the threshold {threshold:.2f} (best {top:.2f})."
    if quality == "good" and coverage is not None and coverage == 0:
        quality, note = "weak", note + " None of the search keywords appear in the retrieved text."
    return RetrievalQuality(
        quality, len(chunks), len(above), round(top, 4), round(sum(sims) / len(sims), 4),
        None if coverage is None else round(coverage, 3), note,
    )
