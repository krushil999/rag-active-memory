from __future__ import annotations

from fastapi import HTTPException, Query, status
from sqlalchemy.orm import Session

from app.models import Conversation, Document

ID_REGEX = r"^[a-f0-9]{32}$"


class Pagination:
    def __init__(self, page: int = Query(1, ge=1, le=10000), page_size: int = Query(20, ge=1, le=100)):
        self.page = page
        self.page_size = page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def owned_conversation(db: Session, owner_id: str, conversation_id: str) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    # Return 404 (not 403) for other users' resources so ids cannot be probed.
    if conv is None or conv.owner_id != owner_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return conv


def owned_document(db: Session, owner_id: str, document_id: str) -> Document:
    doc = db.get(Document, document_id)
    if doc is None or doc.owner_id != owner_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return doc
