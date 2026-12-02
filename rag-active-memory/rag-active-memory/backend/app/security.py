"""Local user identity, ownership helpers, rate limiting, and safe file paths.

LOCAL-DEVELOPMENT ONLY: users are identified by the `X-User-Id` header that the browser generates and
keeps in localStorage. This keeps each local profile's data separate and every query is scoped by owner,
but it is NOT authentication. Anyone who can reach the API can send any id. Do not expose this server
to the internet without adding real authentication (see README "Security notes").
"""

from __future__ import annotations

import re
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User

USER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
DEFAULT_USER_ID = "local-default-user"


def current_user_id(
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> str:
    user_id = x_user_id or DEFAULT_USER_ID
    if not USER_ID_RE.fullmatch(user_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid X-User-Id header")
    if db.get(User, user_id) is None:
        db.add(User(id=user_id))
        db.commit()
    return user_id


class RateLimiter:
    """Simple in-memory sliding-window limiter (per process, per user)."""

    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        if self.per_minute <= 0:
            return
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > 60:
                hits.popleft()
            if len(hits) >= self.per_minute:
                retry = int(60 - (now - hits[0])) + 1
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    f"Too many requests. Please wait {retry} seconds.",
                    headers={"Retry-After": str(retry)},
                )
            hits.append(now)


def safe_child_path(base: Path, name: str) -> Path:
    """Resolve `name` inside `base`, refusing anything that escapes it (directory traversal)."""
    base = base.resolve()
    candidate = (base / name).resolve()
    if base != candidate.parent:
        raise ValueError("Invalid storage path")
    return candidate


def sanitise_filename(filename: str) -> str:
    name = Path(filename.replace("\\", "/")).name  # drop any directory components
    name = re.sub(r"[^\w.\- ()\[\]]", "_", name).strip(" .")
    return name[:200] or "document"
