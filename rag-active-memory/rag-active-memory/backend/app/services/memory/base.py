"""Memory provider interface and the shared memory-safety policy."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

CATEGORIES = ("user_preference", "study_work_context", "project_info", "response_format", "other")


class MemoryError_(RuntimeError):
    """Memory backend failure (named with a trailing underscore to avoid shadowing the builtin)."""


class MemoryNotFound(LookupError):
    pass


@dataclass
class MemoryRecord:
    id: str
    content: str
    category: str
    source: str = "manual"
    created_at: datetime | None = None
    updated_at: datetime | None = None
    score: float | None = None


class MemoryProvider(ABC):
    name: str = "base"

    @abstractmethod
    def add(self, owner_id: str, content: str, category: str, source: str = "manual") -> MemoryRecord: ...

    @abstractmethod
    def search(self, owner_id: str, query: str, top_k: int = 5, min_score: float = 0.3) -> list[MemoryRecord]: ...

    @abstractmethod
    def list(self, owner_id: str, page: int, page_size: int, query: str | None = None,
             category: str | None = None) -> tuple[list[MemoryRecord], int]: ...

    @abstractmethod
    def update(self, owner_id: str, memory_id: str, content: str | None, category: str | None) -> MemoryRecord: ...

    @abstractmethod
    def delete(self, owner_id: str, memory_id: str) -> None: ...

    @abstractmethod
    def delete_all(self, owner_id: str) -> int: ...

    @abstractmethod
    def count(self, owner_id: str) -> int: ...

    def status(self) -> dict:
        return {"provider": self.name, "ready": True}


# ---------------------------------------------------------------------------
# Safety policy: never store secrets or unnecessary sensitive personal data.
# ---------------------------------------------------------------------------
_SENSITIVE_PATTERNS = [
    # A secret-ish word followed by a value, e.g. "my password is hunter2", "api_key=abc123"
    re.compile(r"\b(password|passwd|passcode|pin|api[ _-]?key|secret|token|private key|credentials?)\s*(is|=|:)\s*\S{4,}", re.I),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"),                 # Google API keys
    re.compile(r"\b(sk|pk|rk|ghp|gho|xox[abp])[-_][0-9A-Za-z\-_]{12,}\b"),  # common token prefixes
    re.compile(r"\bAQ\.[0-9A-Za-z_\-]{20,}\b"),
    re.compile(r"\beyJ[0-9A-Za-z_\-]{10,}\.[0-9A-Za-z_\-]{10,}\b"),  # JWTs
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),                         # US SSN shape
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),                        # card-number shape
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]


def is_sensitive(text: str) -> bool:
    return any(p.search(text) for p in _SENSITIVE_PATTERNS)


def normalise_category(category: str | None) -> str:
    return category if category in CATEGORIES else "other"
