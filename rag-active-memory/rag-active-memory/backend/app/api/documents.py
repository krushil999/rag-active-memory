from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Path, Query, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import ID_REGEX, Pagination, owned_document
from app.database import get_db
from app.models import Document
from app.schemas import DocumentDetail, DocumentOut, Page
from app.security import current_user_id
from app.services.documents import UploadRejected, delete_document, index_document, store_upload
from app.state import get_state

router = APIRouter(prefix="/api/documents", tags=["documents"])


@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    owner_id: str = Depends(current_user_id),
    db: Session = Depends(get_db),
):
    state = get_state()
    state.upload_limiter.check(owner_id)
    limit = state.env.max_upload_bytes
    data = await file.read(limit + 1)  # read at most limit+1 bytes
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"File is larger than the {state.env.max_upload_size_mb} MB limit.")
    try:
        doc = store_upload(db, state, owner_id, file.filename or "document", data)
    except UploadRejected as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    background.add_task(index_document, state, doc.id)
    return DocumentOut.model_validate(doc)


@router.get("", response_model=Page[DocumentOut])
def list_documents(
    pagination: Pagination = Depends(),
    q: str | None = Query(None, max_length=200),
    status_filter: str | None = Query(None, alias="status", pattern="^(pending|processing|indexed|failed)$"),
    content_type: str | None = Query(None, pattern="^(pdf|docx|txt|md)$"),
    owner_id: str = Depends(current_user_id),
    db: Session = Depends(get_db),
):
    stmt = select(Document).where(Document.owner_id == owner_id)
    if q:
        stmt = stmt.where(Document.filename.ilike(f"%{q}%"))
    if status_filter:
        stmt = stmt.where(Document.status == status_filter)
    if content_type:
        stmt = stmt.where(Document.content_type == content_type)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Document.uploaded_at.desc()).offset(pagination.offset).limit(pagination.page_size)).all()
    return Page(items=[DocumentOut.model_validate(d) for d in rows], total=total, page=pagination.page,
                page_size=pagination.page_size)


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(document_id: str = Path(pattern=ID_REGEX), owner_id: str = Depends(current_user_id),
                 db: Session = Depends(get_db)):
    return DocumentDetail.model_validate(owned_document(db, owner_id, document_id))


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_document(document_id: str = Path(pattern=ID_REGEX), owner_id: str = Depends(current_user_id),
                    db: Session = Depends(get_db)):
    doc = owned_document(db, owner_id, document_id)
    if doc.status == "processing":
        raise HTTPException(status.HTTP_409_CONFLICT, "This document is still being indexed. Try again in a moment.")
    delete_document(db, get_state(), doc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{document_id}/reindex", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
def reindex_document(background: BackgroundTasks, document_id: str = Path(pattern=ID_REGEX),
                     owner_id: str = Depends(current_user_id), db: Session = Depends(get_db)):
    doc = owned_document(db, owner_id, document_id)
    if doc.status == "processing":
        raise HTTPException(status.HTTP_409_CONFLICT, "This document is already being indexed.")
    doc.status = "pending"
    doc.error = None
    db.commit()
    background.add_task(index_document, get_state(), doc.id)
    return DocumentOut.model_validate(doc)
