"""Application configuration loaded from environment variables (and an optional .env file).

Secrets live only here, on the server. Nothing in this module is ever returned to the browser
except through the explicit, secret-free views built in `services/settings_service.py`.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- AI provider ---
    gemini_api_key: str = Field(default="", repr=False)
    gemini_model: str = "gemini-3.5-flash"
    # Tried in order when the selected model is overloaded (HTTP 429/503)
    gemini_fallback_models: str = "gemini-3.5-flash-lite,gemini-3.1-flash-lite"
    gemini_allowed_models: str = "gemini-3.5-flash,gemini-3.5-flash-lite,gemini-3.8-flash,gemini-3.1-flash-lite"

    # --- Embeddings ---
    embedding_provider: str = "sentence_transformers"  # sentence_transformers | gemini | hash (tests)
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    gemini_embedding_model: str = "gemini-embedding-001"

    # --- Memory ---
    memory_provider: str = "local"  # local | mem0
    mem0_api_key: str = Field(default="", repr=False)

    # --- Storage ---
    database_url: str = "sqlite:///./data/app.db"
    chroma_persist_directory: str = "./data/chroma"
    upload_directory: str = "./data/uploads"

    # --- Server ---
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    max_upload_size_mb: int = Field(default=20, ge=1, le=200)
    log_level: str = "INFO"

    # --- Retrieval defaults (overridable at runtime via the Settings page, within limits) ---
    retrieval_top_k: int = Field(default=5, ge=1, le=20)
    retrieval_threshold: float = Field(default=0.35, ge=0.0, le=1.0)
    confidence_threshold: int = Field(default=60, ge=0, le=100)
    max_retrieval_retries: int = Field(default=2, ge=0, le=3)
    chunk_size: int = Field(default=900, ge=200, le=4000)
    chunk_overlap: int = Field(default=150, ge=0, le=1000)

    # --- Rate limits ---
    chat_rate_limit_per_minute: int = 20
    upload_rate_limit_per_minute: int = 10

    @field_validator("embedding_provider", "memory_provider")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.strip().lower()

    # --- Derived helpers ---
    @property
    def allowed_models(self) -> list[str]:
        models = [m.strip() for m in self.gemini_allowed_models.split(",") if m.strip()]
        if self.gemini_model not in models:
            models.insert(0, self.gemini_model)
        return models

    @property
    def fallback_models(self) -> list[str]:
        return [m.strip() for m in self.gemini_fallback_models.split(",") if m.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    def resolve_path(self, value: str) -> Path:
        path = Path(value)
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()

    @property
    def chroma_path(self) -> Path:
        return self.resolve_path(self.chroma_persist_directory)

    @property
    def upload_path(self) -> Path:
        return self.resolve_path(self.upload_directory)

    @property
    def resolved_database_url(self) -> str:
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix) and not self.database_url.startswith(prefix + "/"):
            rel = self.database_url[len(prefix):]
            if rel != ":memory:":
                return prefix + str(self.resolve_path(rel))
        return self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
