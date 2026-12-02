"""Process-wide service container, created once at startup (and replaced in tests)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.config import Settings
from app.database import session_factory
from app.security import RateLimiter
from app.services import settings_service
from app.services.embeddings import EmbeddingProvider, build_embedding_provider
from app.services.llm import GeminiProvider, LLMProvider
from app.services.memory.service import MemoryService, build_memory_provider
from app.services.vector_store import VectorStore

logger = logging.getLogger(__name__)


@dataclass
class AppState:
    env: Settings
    embedder: EmbeddingProvider
    store: VectorStore
    llm: LLMProvider
    memory: MemoryService
    chat_limiter: RateLimiter
    upload_limiter: RateLimiter
    startup_warnings: list[str] = field(default_factory=list)


_state: AppState | None = None


def runtime_model() -> str:
    """The model currently selected on the Settings page (validated against the allow-list)."""
    from app.database import session_factory as sf

    assert _state is not None
    with sf() as db:
        return settings_service.load(db, _state.env).gemini_model


def build_state(env: Settings, *, llm: LLMProvider | None = None, embedder: EmbeddingProvider | None = None,
                store: VectorStore | None = None) -> AppState:
    global _state
    warnings: list[str] = []
    embedder = embedder or build_embedding_provider(env)
    store = store or VectorStore(env.chroma_path, embedder.collection_key)
    if llm is None:
        llm = GeminiProvider(env.gemini_api_key, runtime_model, env.fallback_models)
        if not llm.configured:
            warnings.append("GEMINI_API_KEY is not set: chat is disabled until it is configured.")
    provider, status = build_memory_provider(env, session_factory, embedder)
    if status.requested != status.active:
        warnings.append(status.detail)
    _state = AppState(
        env=env,
        embedder=embedder,
        store=store,
        llm=llm,
        memory=MemoryService(provider, status),
        chat_limiter=RateLimiter(env.chat_rate_limit_per_minute),
        upload_limiter=RateLimiter(env.upload_rate_limit_per_minute),
        startup_warnings=warnings,
    )
    for w in warnings:
        logger.warning(w)
    return _state


def get_state() -> AppState:
    assert _state is not None, "Application state not initialised"
    return _state
