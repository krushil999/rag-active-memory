"""Mem0 Platform memory provider (official `mem0ai` SDK, `MemoryClient`).

SDK calls used (mem0ai 2.x):
- add(messages, user_id=..., metadata=..., infer=False)
- search(query, filters={"user_id": ...}, top_k=...)
- get_all(filters={"user_id": ...}, page=..., page_size=...)
- get(memory_id), update(memory_id, text=..., metadata=...), delete(memory_id)
- delete_all(user_id=...)

We pass infer=False because this app already decides what is worth remembering (see
memory/extraction.py), and the user can edit stored text directly.
"""

from __future__ import annotations

import logging
from datetime import datetime

from app.services.memory.base import (
    MemoryError_,
    MemoryNotFound,
    MemoryProvider,
    MemoryRecord,
    normalise_category,
)

logger = logging.getLogger(__name__)


def _parse_dt(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _results(payload) -> list[dict]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("results", "memories", "data"):
            if isinstance(payload.get(key), list):
                return payload[key]
    return []


def _record(item: dict) -> MemoryRecord:
    meta = item.get("metadata") or {}
    return MemoryRecord(
        id=str(item.get("id", "")),
        content=item.get("memory") or item.get("text") or item.get("content") or "",
        category=normalise_category(meta.get("category")),
        source=meta.get("source", "manual"),
        created_at=_parse_dt(item.get("created_at")),
        updated_at=_parse_dt(item.get("updated_at")),
        score=item.get("score"),
    )


class Mem0MemoryProvider(MemoryProvider):
    name = "mem0"

    def __init__(self, api_key: str):
        if not api_key:
            raise MemoryError_("MEM0_API_KEY is not set.")
        from mem0 import MemoryClient

        try:
            # The constructor validates the key against the Mem0 API.
            self._client = MemoryClient(api_key=api_key)
        except Exception as exc:
            raise MemoryError_(f"Could not connect to Mem0: {exc}") from exc

    def _wrap(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except MemoryNotFound:
            raise
        except Exception as exc:
            if "not found" in str(exc).lower() or "404" in str(exc):
                raise MemoryNotFound(str(exc)) from exc
            raise MemoryError_(f"Mem0 request failed: {exc}") from exc

    def add(self, owner_id, content, category, source="manual"):
        payload = self._wrap(
            self._client.add,
            [{"role": "user", "content": content}],
            user_id=owner_id,
            metadata={"category": normalise_category(category), "source": source},
            infer=False,
        )
        items = _results(payload)
        if items:
            rec = _record(items[0])
            rec.content = rec.content or content
            rec.category = normalise_category(category)
            rec.source = source
            return rec
        # Mem0 may process additions asynchronously and return only an event id.
        return MemoryRecord(id=str(payload.get("event_id", "pending")) if isinstance(payload, dict) else "pending",
                            content=content, category=normalise_category(category), source=source)

    def search(self, owner_id, query, top_k=5, min_score=0.3):
        payload = self._wrap(self._client.search, query, filters={"user_id": owner_id}, top_k=top_k)
        records = [_record(i) for i in _results(payload)]
        return [r for r in records if r.score is None or r.score >= min_score][:top_k]

    def list(self, owner_id, page, page_size, query=None, category=None):
        if query:
            records = self.search(owner_id, query, top_k=100, min_score=0.0)
            if category:
                records = [r for r in records if r.category == category]
            start = (page - 1) * page_size
            return records[start : start + page_size], len(records)
        payload = self._wrap(self._client.get_all, filters={"user_id": owner_id}, page=page, page_size=page_size)
        records = [_record(i) for i in _results(payload)]
        if category:
            records = [r for r in records if r.category == category]
        total = payload.get("count", len(records)) if isinstance(payload, dict) else len(records)
        return records, int(total)

    def _check_owner(self, owner_id: str, memory_id: str) -> dict:
        item = self._wrap(self._client.get, memory_id)
        if not isinstance(item, dict) or item.get("user_id") not in (None, owner_id):
            raise MemoryNotFound(memory_id)
        return item

    def update(self, owner_id, memory_id, content, category):
        item = self._check_owner(owner_id, memory_id)
        meta = dict(item.get("metadata") or {})
        if category is not None:
            meta["category"] = normalise_category(category)
        kwargs = {"metadata": meta}
        if content is not None:
            kwargs["text"] = content
        self._wrap(self._client.update, memory_id, **kwargs)
        item.update({"memory": content or item.get("memory"), "metadata": meta})
        return _record(item)

    def delete(self, owner_id, memory_id):
        self._check_owner(owner_id, memory_id)
        self._wrap(self._client.delete, memory_id)

    def delete_all(self, owner_id):
        count = self.count(owner_id)
        self._wrap(self._client.delete_all, user_id=owner_id)
        return count

    def count(self, owner_id):
        payload = self._wrap(self._client.get_all, filters={"user_id": owner_id}, page=1, page_size=1)
        if isinstance(payload, dict) and "count" in payload:
            return int(payload["count"])
        return len(_results(self._wrap(self._client.get_all, filters={"user_id": owner_id})))

    def status(self):
        return {"provider": self.name, "ready": True, "detail": "Connected to Mem0 Platform"}
