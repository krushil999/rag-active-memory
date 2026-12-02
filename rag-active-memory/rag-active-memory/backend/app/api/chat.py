from __future__ import annotations

import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import ChatRequest, ChatResponse
from app.security import current_user_id
from app.services.llm import LLMError
from app.services.pipeline import ChatError, ChatPipeline
from app.state import get_state

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, background: BackgroundTasks, owner_id: str = Depends(current_user_id),
         db: Session = Depends(get_db)):
    state = get_state()
    state.chat_limiter.check(owner_id)
    try:
        outcome = ChatPipeline(state).run(db, owner_id, req)
    except ChatError as exc:
        db.rollback()
        raise HTTPException(exc.status_code, str(exc)) from exc
    except LLMError as exc:
        db.rollback()
        logger.warning("LLM failure during chat: %s", exc)
        raise HTTPException(502, f"The AI provider returned an error. Please retry. ({exc})") from exc
    if outcome.post_process:
        background.add_task(outcome.post_process)
    return outcome.response
