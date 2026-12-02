"""Dynamic query rewriting: turn the user's question into a validated, structured retrieval plan.

The LLM only *proposes* a plan. Everything it returns is checked against real data here: document ids
and names must belong to the user, dates must parse, and nothing can become a database query except
through the whitelisted filter builder in retrieval.py. On any failure we fall back to the original query.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime

from app.services.ai_schemas import MetadataFilters, RewritePlan, TimeConstraints
from app.services.llm import LLMError, LLMProvider
from app.services.prompts import REWRITE_SYSTEM, build_rewrite_prompt

logger = logging.getLogger(__name__)


@dataclass
class RewriteResult:
    plan: RewritePlan
    applied: bool  # True when the LLM plan was used and changed the query or filters
    used_llm: bool
    warnings: list[str] = field(default_factory=list)


def fallback_plan(question: str, selected_document_ids: list[str]) -> RewritePlan:
    return RewritePlan(
        original_query=question,
        rewritten_query=question,
        intent="document_question",
        selected_document_ids=list(selected_document_ids),
    )


def _valid_iso(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        return None


def sanitise_plan(plan: RewritePlan, question: str, documents: list[dict], selected_ids: list[str]) -> tuple[RewritePlan, list[str]]:
    """Drop anything in the plan that is not backed by real data."""
    warnings: list[str] = []
    owned = {d["id"]: d for d in documents}
    by_name = {d["filename"].lower(): d["id"] for d in documents}

    ids = [i for i in plan.selected_document_ids if i in owned]
    if len(ids) != len(plan.selected_document_ids):
        warnings.append("Ignored document ids proposed by the rewriter that do not exist.")
    names = []
    for name in plan.metadata_filters.document_names:
        doc_id = by_name.get(name.lower())
        if doc_id:
            names.append(owned[doc_id]["filename"])
            if doc_id not in ids:
                ids.append(doc_id)
        else:
            warnings.append(f"Ignored unknown document name '{name}' from the rewriter.")
    if selected_ids:  # an explicit user selection always wins over the model
        ids = [i for i in selected_ids if i in owned]

    pages = [p for p in plan.metadata_filters.page_numbers if 1 <= p <= 100000]

    tc = plan.time_constraints
    start, end = _valid_iso(tc.start_date), _valid_iso(tc.end_date)
    if (tc.start_date and not start) or (tc.end_date and not end):
        warnings.append("Ignored an invalid date proposed by the rewriter.")
    time_constraints = TimeConstraints(
        start_date=start, end_date=end, applies_to=tc.applies_to if (start or end) else None, source_text=tc.source_text
    )

    rewritten = plan.rewritten_query.strip() or question
    clean = plan.model_copy(
        update={
            "original_query": question,
            "rewritten_query": rewritten[:1000],
            "selected_document_ids": ids,
            "metadata_filters": MetadataFilters(
                content_types=plan.metadata_filters.content_types, document_names=names, page_numbers=pages
            ),
            "time_constraints": time_constraints,
            "search_keywords": [k.strip()[:60] for k in plan.search_keywords if k.strip()][:12],
        }
    )
    if clean.clarification_needed and not clean.clarification_question:
        clean.clarification_question = "Could you say a little more about what you mean?"
    return clean, warnings


def rewrite_query(
    llm: LLMProvider,
    *,
    question: str,
    history: list[dict],
    memories: list[dict],
    documents: list[dict],
    selected_document_ids: list[str],
    enabled: bool,
    today: date | None = None,
) -> RewriteResult:
    if not enabled:
        return RewriteResult(fallback_plan(question, selected_document_ids), applied=False, used_llm=False)
    today = today or datetime.now().date()
    try:
        raw = llm.generate_structured(
            REWRITE_SYSTEM,
            build_rewrite_prompt(question, history, memories, documents, selected_document_ids, today),
            RewritePlan,
        )
    except LLMError as exc:
        logger.warning("Query rewriting failed, using the original query: %s", exc)
        return RewriteResult(
            fallback_plan(question, selected_document_ids),
            applied=False,
            used_llm=False,
            warnings=["Query rewriting failed, so the original question was used."],
        )
    plan, warnings = sanitise_plan(raw, question, documents, selected_document_ids)
    applied = (
        plan.rewritten_query.strip().lower() != question.strip().lower()
        or bool(plan.resolved_references)
        or plan.selected_document_ids != list(selected_document_ids)
        or bool(plan.metadata_filters.content_types or plan.metadata_filters.page_numbers)
        or bool(plan.time_constraints.start_date or plan.time_constraints.end_date)
    )
    return RewriteResult(plan, applied=applied, used_llm=True, warnings=warnings)
