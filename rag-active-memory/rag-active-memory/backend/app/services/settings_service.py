"""Runtime settings: environment defaults merged with validated overrides stored in SQLite.

Only the whitelisted, bounded fields in `RuntimeSettings` can be changed from the browser.
Secrets, storage paths, providers and CORS stay server-side environment configuration.
"""

from __future__ import annotations

import threading

from sqlalchemy.orm import Session

from app.config import Settings
from app.models import AppSetting, utcnow
from app.schemas import RuntimeSettings, SettingsUpdate

_KEY = "runtime"
_cache: RuntimeSettings | None = None
_lock = threading.Lock()


class SettingsValidationError(ValueError):
    pass


def defaults(env: Settings) -> RuntimeSettings:
    return RuntimeSettings(
        gemini_model=env.gemini_model,
        retrieval_top_k=env.retrieval_top_k,
        similarity_threshold=env.retrieval_threshold,
        confidence_threshold=env.confidence_threshold,
        max_retrieval_retries=env.max_retrieval_retries,
        chunk_size=env.chunk_size,
        chunk_overlap=min(env.chunk_overlap, env.chunk_size // 2),
    )


def load(db: Session, env: Settings) -> RuntimeSettings:
    global _cache
    with _lock:
        if _cache is not None:
            return _cache
        row = db.get(AppSetting, _KEY)
        base = defaults(env).model_dump()
        if row and isinstance(row.value, dict):
            for key, value in row.value.items():
                if key in base:
                    base[key] = value
        try:
            current = RuntimeSettings(**base)
            _validate(current, env)
        except Exception:
            current = defaults(env)
        _cache = current
        return current


def _validate(s: RuntimeSettings, env: Settings) -> None:
    if s.gemini_model not in env.allowed_models:
        raise SettingsValidationError(
            f"Model '{s.gemini_model}' is not allowed. Choose one of: {', '.join(env.allowed_models)}"
        )
    if s.chunk_overlap > s.chunk_size // 2:
        raise SettingsValidationError("Chunk overlap must be at most half of the chunk size.")


def update(db: Session, env: Settings, patch: SettingsUpdate) -> RuntimeSettings:
    global _cache
    current = load(db, env)
    merged = current.model_copy(update=patch.model_dump(exclude_none=True))
    merged = RuntimeSettings(**merged.model_dump())  # re-run field validation
    _validate(merged, env)
    row = db.get(AppSetting, _KEY)
    if row is None:
        row = AppSetting(key=_KEY, value=merged.model_dump())
        db.add(row)
    else:
        row.value = merged.model_dump()
        row.updated_at = utcnow()
    db.commit()
    with _lock:
        _cache = merged
    return merged


def reset_cache() -> None:
    global _cache
    with _lock:
        _cache = None
