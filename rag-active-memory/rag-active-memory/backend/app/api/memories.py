from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status

from app.api.deps import Pagination
from app.schemas import MemoryCreate, MemoryOut, MemoryUpdate, Page
from app.security import current_user_id
from app.services.memory.base import CATEGORIES, MemoryError_, MemoryNotFound, MemoryRecord, is_sensitive
from app.services.memory.service import SensitiveMemoryRejected
from app.state import get_state

router = APIRouter(prefix="/api/memories", tags=["memories"])

MEMORY_ID = r"^[A-Za-z0-9_\-]{1,80}$"


def _out(m: MemoryRecord) -> MemoryOut:
    return MemoryOut(id=m.id, content=m.content, category=m.category, source=m.source,
                     created_at=m.created_at, updated_at=m.updated_at, score=m.score)


def _unavailable(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"Memory provider error: {exc}")


@router.get("", response_model=Page[MemoryOut])
def list_memories(
    pagination: Pagination = Depends(),
    q: str | None = Query(None, max_length=200),
    category: str | None = Query(None),
    owner_id: str = Depends(current_user_id),
):
    if category and category not in CATEGORIES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown category. Use one of: {', '.join(CATEGORIES)}")
    try:
        items, total = get_state().memory.provider.list(owner_id, pagination.page, pagination.page_size, q, category)
    except MemoryError_ as exc:
        raise _unavailable(exc) from exc
    return Page(items=[_out(m) for m in items], total=total, page=pagination.page, page_size=pagination.page_size)


@router.post("", response_model=MemoryOut, status_code=status.HTTP_201_CREATED)
def create_memory(body: MemoryCreate, owner_id: str = Depends(current_user_id)):
    service = get_state().memory
    try:
        return _out(service.add(owner_id, body.content, body.category, source="manual"))
    except SensitiveMemoryRejected as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except MemoryError_ as exc:
        raise _unavailable(exc) from exc


@router.patch("/{memory_id}", response_model=MemoryOut)
def update_memory(body: MemoryUpdate, memory_id: str = Path(pattern=MEMORY_ID), owner_id: str = Depends(current_user_id)):
    if body.content is None and body.category is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Provide content or category to update.")
    if body.content is not None and is_sensitive(body.content):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "This looks like a password, key, token, or other sensitive data, so it was not saved.")
    try:
        return _out(get_state().memory.provider.update(owner_id, memory_id, body.content, body.category))
    except MemoryNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Memory not found") from exc
    except MemoryError_ as exc:
        raise _unavailable(exc) from exc


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memory(memory_id: str = Path(pattern=MEMORY_ID), owner_id: str = Depends(current_user_id)):
    try:
        get_state().memory.provider.delete(owner_id, memory_id)
    except MemoryNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Memory not found") from exc
    except MemoryError_ as exc:
        raise _unavailable(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("")
def delete_all_memories(confirm: bool = Query(False, description="Must be true to delete every memory"),
                        owner_id: str = Depends(current_user_id)):
    if not confirm:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pass confirm=true to delete all memories.")
    try:
        deleted = get_state().memory.provider.delete_all(owner_id)
    except MemoryError_ as exc:
        raise _unavailable(exc) from exc
    return {"deleted": deleted}
