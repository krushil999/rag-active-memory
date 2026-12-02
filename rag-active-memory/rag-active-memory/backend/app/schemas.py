"""Request and response schemas for the REST API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.ai_schemas import MemoryCategory

T = TypeVar("T")

ID_PATTERN = r"^[a-f0-9]{32}$"


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class ErrorResponse(BaseModel):
    error: dict


# ---------- Conversations ----------
class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Title cannot be blank")
        return v


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0
    last_message_preview: str | None = None


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    role: str
    content: str
    details: dict | None = None
    created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


# ---------- Documents ----------
class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    filename: str
    content_type: str
    size_bytes: int
    status: str
    error: str | None
    page_count: int | None
    chunk_count: int
    char_count: int
    uploaded_at: datetime
    indexed_at: datetime | None


class DocumentDetail(DocumentOut):
    preview: str | None


# ---------- Memories ----------
class MemoryCreate(BaseModel):
    content: str = Field(min_length=1, max_length=1000)
    category: MemoryCategory = "other"


class MemoryUpdate(BaseModel):
    content: str | None = Field(default=None, min_length=1, max_length=1000)
    category: MemoryCategory | None = None


class MemoryOut(BaseModel):
    id: str
    content: str
    category: str
    source: str = "manual"
    created_at: datetime | None = None
    updated_at: datetime | None = None
    score: float | None = None


# ---------- Chat ----------
class RetrievalFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content_types: list[Literal["pdf", "docx", "txt", "md"]] = Field(default_factory=list, max_length=4)
    uploaded_after: datetime | None = None
    uploaded_before: datetime | None = None
    page_numbers: list[int] = Field(default_factory=list, max_length=20)

    @field_validator("page_numbers")
    @classmethod
    def _pages(cls, v: list[int]) -> list[int]:
        if any(p < 1 or p > 100000 for p in v):
            raise ValueError("Page numbers must be between 1 and 100000")
        return v


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = Field(default=None, pattern=ID_PATTERN)
    document_ids: list[str] = Field(default_factory=list, max_length=50)
    filters: RetrievalFilters | None = None
    regenerate: bool = Field(default=False, description="Retry the last answer instead of adding a new user message")

    @field_validator("message")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Message cannot be blank")
        return v.strip()

    @field_validator("document_ids")
    @classmethod
    def _ids(cls, v: list[str]) -> list[str]:
        import re

        for item in v:
            if not re.fullmatch(ID_PATTERN, item):
                raise ValueError("Invalid document id")
        return list(dict.fromkeys(v))


class Citation(BaseModel):
    source_id: str
    label: str
    document_id: str
    document_name: str
    page_number: int | None
    chunk_index: int
    snippet: str
    similarity: float


class RetrievalSource(BaseModel):
    source_id: str
    document_id: str
    document_name: str
    page_number: int | None
    chunk_index: int
    similarity: float
    distance: float
    text: str
    cited: bool = False


class RetrievalAttempt(BaseModel):
    attempt: int
    query: str
    filters: dict
    num_results: int
    num_above_threshold: int
    top_similarity: float | None
    quality: Literal["good", "weak", "none", "skipped"]
    note: str | None = None


class ConfidenceAssessment(BaseModel):
    confidence_level: Literal["high", "medium", "low"]
    confidence_score: int = Field(ge=0, le=100, description="Heuristic score, NOT a calibrated probability")
    evidence_sufficiency: Literal["sufficient", "partial", "insufficient", "not_applicable"]
    missing_information: list[str] = Field(default_factory=list)
    decision: Literal["answer", "answer_with_caveat", "retry", "clarify"]
    explanation: str
    signals: dict[str, Any] = Field(default_factory=dict)


class MemoryUsed(BaseModel):
    id: str
    content: str
    category: str


class ChatResponse(BaseModel):
    answer: str
    answer_type: Literal["grounded", "general_knowledge", "clarification", "insufficient_evidence", "conversation_recall", "general_chat"]
    citations: list[Citation]
    confidence: ConfidenceAssessment
    original_query: str
    rewritten_query: str
    rewrite_applied: bool
    rewrite_plan: dict | None
    intent: str
    memory_used: bool
    memories_used: list[MemoryUsed]
    retrieval_sources: list[RetrievalSource]
    retrieval_attempts: list[RetrievalAttempt]
    retry_count: int
    clarification_needed: bool
    clarification_question: str | None
    reasoning_summary: list[str]
    warnings: list[str] = Field(default_factory=list)
    conversation_id: str
    message_id: str
    user_message_id: str


# ---------- Settings ----------
class RuntimeSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gemini_model: str
    retrieval_top_k: int = Field(ge=1, le=20)
    similarity_threshold: float = Field(ge=0.0, le=1.0)
    confidence_threshold: int = Field(ge=0, le=100)
    max_retrieval_retries: int = Field(ge=0, le=3)
    chunk_size: int = Field(ge=200, le=4000)
    chunk_overlap: int = Field(ge=0, le=1000)
    enable_query_rewriting: bool = True
    enable_memory: bool = True
    enable_metadata_filters: bool = True


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gemini_model: str | None = None
    retrieval_top_k: int | None = Field(default=None, ge=1, le=20)
    similarity_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_threshold: int | None = Field(default=None, ge=0, le=100)
    max_retrieval_retries: int | None = Field(default=None, ge=0, le=3)
    chunk_size: int | None = Field(default=None, ge=200, le=4000)
    chunk_overlap: int | None = Field(default=None, ge=0, le=1000)
    enable_query_rewriting: bool | None = None
    enable_memory: bool | None = None
    enable_metadata_filters: bool | None = None
