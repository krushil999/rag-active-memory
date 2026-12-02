"""Local persistent memory: SQLite rows plus embeddings, searched by cosine similarity."""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import LocalMemory, utcnow
from app.services.embeddings import EmbeddingProvider, cosine
from app.services.memory.base import MemoryNotFound, MemoryProvider, MemoryRecord, normalise_category


def _record(row: LocalMemory, score: float | None = None) -> MemoryRecord:
    return MemoryRecord(
        id=row.id,
        content=row.content,
        category=row.category,
        source=row.source,
        created_at=row.created_at,
        updated_at=row.updated_at,
        score=score,
    )


class LocalMemoryProvider(MemoryProvider):
    name = "local"

    def __init__(self, session_factory: Callable[[], Session], embedder: EmbeddingProvider):
        self._session_factory = session_factory
        self._embedder = embedder

    def _embed(self, text: str) -> list[float] | None:
        try:
            return self._embedder.embed_query(text)
        except Exception:
            # Keep the memory even if embeddings are temporarily unavailable; it is re-embedded on search.
            return None

    def add(self, owner_id: str, content: str, category: str, source: str = "manual") -> MemoryRecord:
        now = utcnow()
        with self._session_factory() as db:
            row = LocalMemory(
                created_at=now,
                updated_at=now,
                owner_id=owner_id,
                content=content.strip(),
                category=normalise_category(category),
                source=source,
                embedding=self._embed(content),
            )
            db.add(row)
            db.commit()
            return _record(row)

    def search(self, owner_id: str, query: str, top_k: int = 5, min_score: float = 0.3) -> list[MemoryRecord]:
        q = self._embedder.embed_query(query)
        with self._session_factory() as db:
            rows = db.scalars(select(LocalMemory).where(LocalMemory.owner_id == owner_id)).all()
            scored = []
            for row in rows:
                if row.embedding is None or len(row.embedding) != len(q):
                    row.embedding = self._embed(row.content)
                    if row.embedding is None:
                        continue
                    db.commit()
                score = cosine(q, row.embedding)
                if score >= min_score:
                    scored.append((score, row))
            scored.sort(key=lambda s: s[0], reverse=True)
            return [_record(row, round(score, 4)) for score, row in scored[:top_k]]

    def list(self, owner_id, page, page_size, query=None, category=None):
        with self._session_factory() as db:
            stmt = select(LocalMemory).where(LocalMemory.owner_id == owner_id)
            if query:
                stmt = stmt.where(LocalMemory.content.ilike(f"%{query}%"))
            if category:
                stmt = stmt.where(LocalMemory.category == category)
            total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
            rows = db.scalars(
                stmt.order_by(LocalMemory.updated_at.desc()).offset((page - 1) * page_size).limit(page_size)
            ).all()
            return [_record(r) for r in rows], total

    def _owned(self, db: Session, owner_id: str, memory_id: str) -> LocalMemory:
        row = db.get(LocalMemory, memory_id)
        if row is None or row.owner_id != owner_id:
            raise MemoryNotFound(memory_id)
        return row

    def update(self, owner_id, memory_id, content, category):
        with self._session_factory() as db:
            row = self._owned(db, owner_id, memory_id)
            if content is not None:
                row.content = content.strip()
                row.embedding = self._embed(row.content)
            if category is not None:
                row.category = normalise_category(category)
            row.updated_at = utcnow()
            db.commit()
            return _record(row)

    def delete(self, owner_id, memory_id):
        with self._session_factory() as db:
            row = self._owned(db, owner_id, memory_id)
            db.delete(row)
            db.commit()

    def delete_all(self, owner_id):
        with self._session_factory() as db:
            rows = db.scalars(select(LocalMemory).where(LocalMemory.owner_id == owner_id)).all()
            for row in rows:
                db.delete(row)
            db.commit()
            return len(rows)

    def count(self, owner_id):
        with self._session_factory() as db:
            return db.scalar(select(func.count()).where(LocalMemory.owner_id == owner_id)) or 0

    def status(self) -> dict:
        return {"provider": self.name, "ready": True, "detail": "SQLite + embedding similarity search"}
