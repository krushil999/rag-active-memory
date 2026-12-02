"""Pydantic schemas for structured LLM outputs. Every LLM JSON response is validated against one of these."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Intent = Literal["document_question", "summarize_document", "conversation_recall", "general_chat"]
MemoryCategory = Literal["user_preference", "study_work_context", "project_info", "response_format", "other"]


class ResolvedReference(BaseModel):
    phrase: str = Field(description="The vague phrase from the user's question, e.g. 'the second document'")
    resolved_to: str = Field(description="What it refers to, taken only from the provided context")
    source: Literal["conversation", "memory", "document_list", "user_selection"]


class TimeConstraints(BaseModel):
    start_date: str | None = Field(default=None, description="ISO date YYYY-MM-DD, only if explicit or derivable")
    end_date: str | None = Field(default=None, description="ISO date YYYY-MM-DD, only if explicit or derivable")
    applies_to: Literal["document_upload", "conversation"] | None = None
    source_text: str | None = Field(default=None, description="The words in the question that imply the time range")


class MetadataFilters(BaseModel):
    content_types: list[Literal["pdf", "docx", "txt", "md"]] = Field(default_factory=list)
    document_names: list[str] = Field(default_factory=list, description="Exact names from the document list only")
    page_numbers: list[int] = Field(default_factory=list, description="Only when the user names specific pages")


class RewritePlan(BaseModel):
    original_query: str
    rewritten_query: str = Field(description="Explicit, self-contained search query preserving the original meaning")
    intent: Intent
    resolved_references: list[ResolvedReference] = Field(default_factory=list)
    time_constraints: TimeConstraints = Field(default_factory=TimeConstraints)
    metadata_filters: MetadataFilters = Field(default_factory=MetadataFilters)
    selected_document_ids: list[str] = Field(default_factory=list, description="IDs from the document list only")
    search_keywords: list[str] = Field(default_factory=list)
    clarification_needed: bool = False
    clarification_reason: str | None = None
    clarification_question: str | None = None


class AlternativeQuery(BaseModel):
    query: str = Field(description="A different phrasing of the search query to try next")
    keywords: list[str] = Field(default_factory=list)


class Claim(BaseModel):
    statement: str
    source_ids: list[str] = Field(default_factory=list, description="Source labels such as S1 that support it")


class AnswerDraft(BaseModel):
    answer: str = Field(description="Markdown answer. Cite document facts inline with [S1], [S2] labels.")
    claims: list[Claim] = Field(default_factory=list, description="The main factual claims in the answer")
    used_general_knowledge: bool = False
    evidence_sufficiency: Literal["sufficient", "partial", "insufficient"]
    missing_information: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    clarification_question: str | None = None


class MemoryCandidate(BaseModel):
    content: str = Field(description="One short, durable, third-person fact about the user")
    category: MemoryCategory


class MemoryCandidates(BaseModel):
    memories: list[MemoryCandidate] = Field(default_factory=list)
