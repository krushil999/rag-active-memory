from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import ID_REGEX, Pagination, owned_conversation
from app.database import get_db
from app.models import Conversation, Message
from app.schemas import ConversationCreate, ConversationDetail, ConversationOut, ConversationUpdate, MessageOut, Page
from app.security import current_user_id

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


def _summary(db: Session, conv: Conversation) -> ConversationOut:
    count = db.scalar(select(func.count()).where(Message.conversation_id == conv.id)) or 0
    last = db.scalar(
        select(Message.content).where(Message.conversation_id == conv.id).order_by(Message.created_at.desc()).limit(1)
    )
    return ConversationOut(
        id=conv.id, title=conv.title, created_at=conv.created_at, updated_at=conv.updated_at,
        message_count=count, last_message_preview=(last[:120] if last else None),
    )


@router.get("", response_model=Page[ConversationOut])
def list_conversations(
    pagination: Pagination = Depends(),
    q: str | None = Query(None, max_length=200, description="Search titles and message text"),
    owner_id: str = Depends(current_user_id),
    db: Session = Depends(get_db),
):
    stmt = select(Conversation).where(Conversation.owner_id == owner_id)
    if q:
        like = f"%{q}%"
        matching = select(Message.conversation_id).where(Message.content.ilike(like))
        stmt = stmt.where(Conversation.title.ilike(like) | Conversation.id.in_(matching))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Conversation.updated_at.desc()).offset(pagination.offset).limit(pagination.page_size)
    ).all()
    return Page(items=[_summary(db, c) for c in rows], total=total, page=pagination.page, page_size=pagination.page_size)


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
def create_conversation(body: ConversationCreate, owner_id: str = Depends(current_user_id), db: Session = Depends(get_db)):
    conv = Conversation(owner_id=owner_id, title=(body.title or "New conversation").strip() or "New conversation")
    db.add(conv)
    db.commit()
    return _summary(db, conv)


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: str = Path(pattern=ID_REGEX),
    owner_id: str = Depends(current_user_id),
    db: Session = Depends(get_db),
):
    conv = owned_conversation(db, owner_id, conversation_id)
    summary = _summary(db, conv)
    messages = []
    for m in conv.messages:
        out = MessageOut.model_validate(m)
        messages.append(out)
    return ConversationDetail(**summary.model_dump(), messages=messages)


@router.patch("/{conversation_id}", response_model=ConversationOut)
def rename_conversation(
    body: ConversationUpdate,
    conversation_id: str = Path(pattern=ID_REGEX),
    owner_id: str = Depends(current_user_id),
    db: Session = Depends(get_db),
):
    conv = owned_conversation(db, owner_id, conversation_id)
    conv.title = body.title
    db.commit()
    return _summary(db, conv)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: str = Path(pattern=ID_REGEX),
    owner_id: str = Depends(current_user_id),
    db: Session = Depends(get_db),
):
    conv = owned_conversation(db, owner_id, conversation_id)
    db.delete(conv)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
