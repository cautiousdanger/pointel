"""Chatbot endpoint — LLM filter JSON → parameterized search → phrased rows."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.serializers import po_to_list_item
from app.core.auth import CurrentUser, require_role
from app.core.db import get_db
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ChatSessionDetail,
    ChatSessionSummary,
)
from app.services import chat_history as history_svc
from app.services.chatbot import chat_query

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
def chat(
    body: ChatRequest,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> ChatResponse:
    """Answer a natural-language question from database rows only; persist history."""
    result = chat_query(db, user_id=user.id, question=body.question)
    session = history_svc.ensure_session_and_append(
        db,
        user_id=user.id,
        session_id=body.session_id,
        question=body.question,
        answer=result["answer"],
    )
    return ChatResponse(
        answer=result["answer"],
        rows=[po_to_list_item(po) for po in result["rows"]],
        filter=result["filter"],
        currency_note=result["currency_note"],
        session_id=session.id,
    )


@router.get("/sessions", response_model=list[ChatSessionSummary])
def list_chat_sessions(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> list[ChatSessionSummary]:
    """List this user's chat history with size labels."""
    rows = history_svc.list_sessions(db, user_id=user.id)
    return [ChatSessionSummary.model_validate(r) for r in rows]


@router.get("/sessions/{session_id}", response_model=ChatSessionDetail)
def get_chat_session(
    session_id: str,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> ChatSessionDetail:
    """Load one chat thread (messages) from the database."""
    detail = history_svc.session_detail(db, session_id=session_id, user_id=user.id)
    if not detail:
        raise HTTPException(status_code=404, detail="Chat session not found")
    return ChatSessionDetail.model_validate(detail)


@router.delete("/sessions/{session_id}")
def delete_chat_session(
    session_id: str,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> dict[str, str]:
    """Delete a chat session and all its messages from the database."""
    ok = history_svc.delete_session(db, session_id=session_id, user_id=user.id)
    if not ok:
        raise HTTPException(status_code=404, detail="Chat session not found")
    return {"status": "deleted", "id": session_id}
