"""Health, dashboard statistics, settings and diagnostics."""

from __future__ import annotations

import platform

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Conversation, Document, Message
from app.schemas import SettingsUpdate
from app.security import current_user_id
from app.services import settings_service
from app.state import get_state

router = APIRouter(prefix="/api", tags=["system"])


def provider_status() -> dict:
    state = get_state()
    try:
        vector_ok = state.store.heartbeat()
        vector_count = state.store.count()
    except Exception:  # pragma: no cover
        vector_ok, vector_count = False, None
    return {
        "llm": state.llm.status() | {
            "detail": "Ready" if state.llm.configured else "GEMINI_API_KEY is not set in backend/.env",
        },
        "embeddings": state.embedder.status(),
        "vector_store": {"provider": "chromadb", "ready": vector_ok, "collection": state.store.collection_name,
                         "total_chunks": vector_count},
        "memory": state.memory.status.as_dict(),
    }


@router.get("/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # pragma: no cover
        db_ok = False
    state = get_state()
    return {"status": "ok" if db_ok else "degraded", "database": db_ok, "llm_configured": state.llm.configured,
            "memory_provider": state.memory.status.active}


@router.get("/dashboard/stats")
def dashboard_stats(owner_id: str = Depends(current_user_id), db: Session = Depends(get_db)):
    state = get_state()
    total_docs = db.scalar(select(func.count()).where(Document.owner_id == owner_id)) or 0
    indexed = db.scalar(select(func.count()).where(Document.owner_id == owner_id, Document.status == "indexed")) or 0
    failed = db.scalar(select(func.count()).where(Document.owner_id == owner_id, Document.status == "failed")) or 0
    conversations = db.scalar(select(func.count()).where(Conversation.owner_id == owner_id)) or 0
    messages = db.scalar(
        select(func.count()).select_from(Message).join(Conversation).where(Conversation.owner_id == owner_id)
    ) or 0
    try:
        memories = state.memory.provider.count(owner_id)
    except Exception:
        memories = None
    recent_convs = db.scalars(
        select(Conversation).where(Conversation.owner_id == owner_id).order_by(Conversation.updated_at.desc()).limit(5)
    ).all()
    recent_docs = db.scalars(
        select(Document).where(Document.owner_id == owner_id).order_by(Document.uploaded_at.desc()).limit(5)
    ).all()
    return {
        "total_documents": total_docs,
        "indexed_documents": indexed,
        "failed_documents": failed,
        "conversations": conversations,
        "messages": messages,
        "saved_memories": memories,
        "recent_conversations": [{"id": c.id, "title": c.title, "updated_at": c.updated_at} for c in recent_convs],
        "recent_documents": [
            {"id": d.id, "filename": d.filename, "status": d.status, "content_type": d.content_type,
             "uploaded_at": d.uploaded_at} for d in recent_docs
        ],
        "providers": provider_status(),
    }


def _settings_view(db: Session) -> dict:
    state = get_state()
    runtime = settings_service.load(db, state.env)
    return {
        "runtime": runtime.model_dump(),
        "allowed_models": state.env.allowed_models,
        "read_only": {
            "llm_provider": "gemini",
            "llm_configured": state.llm.configured,
            "embedding_provider": state.embedder.name,
            "embedding_model": state.embedder.model,
            "vector_store": "chromadb",
            "memory_provider_requested": state.memory.status.requested,
            "memory_provider_active": state.memory.status.active,
            "memory_detail": state.memory.status.detail,
            "max_upload_size_mb": state.env.max_upload_size_mb,
        },
        "notes": [
            "API keys are configured in backend/.env and are never sent to the browser.",
            "Chunk size and overlap apply to documents indexed after the change. Use Re-index to apply them to "
            "existing documents.",
            "Similarity threshold compares cosine similarity (0-1). Good values depend on the embedding model: "
            "about 0.30-0.45 for all-MiniLM-L6-v2, about 0.60-0.70 for gemini-embedding-001.",
        ],
    }


@router.get("/settings")
def get_settings_endpoint(_: str = Depends(current_user_id), db: Session = Depends(get_db)):
    return _settings_view(db)


@router.patch("/settings")
def update_settings(patch: SettingsUpdate, _: str = Depends(current_user_id), db: Session = Depends(get_db)):
    try:
        settings_service.update(db, get_state().env, patch)
    except (settings_service.SettingsValidationError, ValueError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return _settings_view(db)


@router.get("/diagnostics")
def diagnostics(owner_id: str = Depends(current_user_id), db: Session = Depends(get_db)):
    state = get_state()
    docs_by_status = dict(
        db.execute(select(Document.status, func.count()).where(Document.owner_id == owner_id).group_by(Document.status)).all()
    )
    try:
        user_chunks = state.store.count({"owner_id": owner_id})
    except Exception:  # pragma: no cover
        user_chunks = None
    return {
        "providers": provider_status(),
        "documents_by_status": docs_by_status,
        "your_indexed_chunks": user_chunks,
        "startup_warnings": state.startup_warnings,
        "runtime": {"python": platform.python_version()},
        "authentication": "none (local development mode: profiles are separated by X-User-Id, not authenticated)",
    }
