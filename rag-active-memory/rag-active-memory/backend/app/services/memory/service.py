"""Memory service: picks the provider, enforces the safety policy, deduplicates, and extracts
durable facts from conversations."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from app.services.ai_schemas import MemoryCandidates
from app.services.llm import LLMError, LLMProvider
from app.services.memory.base import MemoryProvider, MemoryRecord, is_sensitive, normalise_category
from app.services.memory.local_provider import LocalMemoryProvider
from app.services.prompts import MEMORY_EXTRACTION_SYSTEM, build_memory_extraction_prompt

logger = logging.getLogger(__name__)

DUPLICATE_SIMILARITY = 0.88

# Only messages that look like the user is telling us something durable about themselves trigger an
# extraction call. This keeps one-off questions out of memory and saves LLM requests.
_MEMORY_CUES = re.compile(
    r"\b(i am|i'm|im|i work|i study|i prefer|i like|i love|i hate|i don't like|i dont like|i want|i need|my name|"
    r"call me|remember|from now on|always|never|please use|i use|my project|my team|my course|my job|i'm building|"
    r"i am building|we are building|i'm working|i am working)\b",
    re.I,
)


def worth_extracting(message: str) -> bool:
    return bool(_MEMORY_CUES.search(message))


class SensitiveMemoryRejected(ValueError):
    pass


@dataclass
class MemoryStatus:
    requested: str
    active: str
    ready: bool
    detail: str

    def as_dict(self) -> dict:
        return {"requested": self.requested, "active": self.active, "ready": self.ready, "detail": self.detail}


def build_memory_provider(settings, session_factory, embedder) -> tuple[MemoryProvider, MemoryStatus]:
    requested = settings.memory_provider
    if requested == "mem0":
        try:
            from app.services.memory.mem0_provider import Mem0MemoryProvider

            provider = Mem0MemoryProvider(settings.mem0_api_key)
            return provider, MemoryStatus("mem0", "mem0", True, "Connected to Mem0 Platform")
        except Exception as exc:
            logger.warning("Mem0 unavailable, using local memory instead: %s", exc)
            return (
                LocalMemoryProvider(session_factory, embedder),
                MemoryStatus("mem0", "local", True, f"Mem0 is NOT connected ({exc}). Using local SQLite memory."),
            )
    if requested not in ("local", ""):
        logger.warning("Unknown MEMORY_PROVIDER=%s, using local", requested)
    return LocalMemoryProvider(session_factory, embedder), MemoryStatus(
        requested or "local", "local", True, "Local SQLite memory with embedding search"
    )


class MemoryService:
    def __init__(self, provider: MemoryProvider, status: MemoryStatus):
        self.provider = provider
        self.status = status

    # --- policy-checked writes ---
    def add(self, owner_id: str, content: str, category: str, source: str = "manual") -> MemoryRecord:
        content = content.strip()
        if is_sensitive(content):
            raise SensitiveMemoryRejected(
                "This looks like a password, key, token, or other sensitive data, so it was not saved."
            )
        return self.provider.add(owner_id, content, normalise_category(category), source)

    def find_duplicate(self, owner_id: str, content: str) -> MemoryRecord | None:
        try:
            hits = self.provider.search(owner_id, content, top_k=1, min_score=DUPLICATE_SIMILARITY)
        except Exception:
            return None
        if hits:
            return hits[0]
        lowered = content.strip().lower()
        items, _ = self.provider.list(owner_id, 1, 200)
        return next((m for m in items if m.content.strip().lower() == lowered), None)

    def add_if_new(self, owner_id: str, content: str, category: str, source: str = "auto") -> MemoryRecord | None:
        if is_sensitive(content) or len(content.strip()) < 8:
            return None
        if self.find_duplicate(owner_id, content):
            return None
        return self.provider.add(owner_id, content.strip(), normalise_category(category), source)

    # --- automatic extraction after a chat turn ---
    def extract_and_store(self, llm: LLMProvider, owner_id: str, user_message: str, assistant_answer: str) -> list[MemoryRecord]:
        if is_sensitive(user_message):
            logger.info("Skipping memory extraction: user message contains sensitive-looking data")
            return []
        if not worth_extracting(user_message):
            return []
        try:
            candidates = llm.generate_structured(
                MEMORY_EXTRACTION_SYSTEM,
                build_memory_extraction_prompt(user_message, assistant_answer),
                MemoryCandidates,
            )
        except LLMError as exc:
            logger.info("Memory extraction skipped: %s", exc)
            return []
        saved = []
        for cand in candidates.memories[:3]:
            rec = self.add_if_new(owner_id, cand.content, cand.category, source="auto")
            if rec:
                saved.append(rec)
        return saved
