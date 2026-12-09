"""Persist and manage chatbot conversation history."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.chat_history import ChatMessage, ChatSession


def _utf8_size(text: str) -> int:
    return len((text or "").encode("utf-8"))


def format_size_label(num_bytes: int) -> str:
    """Human-readable size for history list (KB / MB)."""
    n = max(0, int(num_bytes or 0))
    if n < 1024:
        return f"{n} B"
    kb = n / 1024.0
    if kb < 1024:
        return f"{kb:.1f} KB" if kb < 10 else f"{kb:.0f} KB"
    mb = kb / 1024.0
    return f"{mb:.2f} MB" if mb < 10 else f"{mb:.1f} MB"


def create_session(db: Session, *, user_id: str, title: str) -> ChatSession:
    session = ChatSession(
        user_id=user_id,
        title=(title or "New chat").strip()[:512] or "New chat",
    )
    db.add(session)
    db.flush()
    return session


def get_session_for_user(
    db: Session, *, session_id: str, user_id: str
) -> ChatSession | None:
    return db.scalars(
        select(ChatSession)
        .options(joinedload(ChatSession.messages))
        .where(ChatSession.id == session_id, ChatSession.user_id == user_id)
    ).unique().first()


def append_message(
    db: Session,
    *,
    session: ChatSession,
    role: str,
    content: str,
) -> ChatMessage:
    msg = ChatMessage(
        session_id=session.id,
        role=role,
        content=content,
        size_bytes=_utf8_size(content),
    )
    session.updated_at = datetime.now(timezone.utc)
    db.add(msg)
    db.flush()
    return msg


def ensure_session_and_append(
    db: Session,
    *,
    user_id: str,
    session_id: str | None,
    question: str,
    answer: str,
) -> ChatSession:
    """Create or load a session, append user+assistant turns, return session."""
    session: ChatSession | None = None
    if session_id:
        session = get_session_for_user(db, session_id=session_id, user_id=user_id)
    if session is None:
        title = (question or "New chat").strip().replace("\n", " ")[:80]
        session = create_session(db, user_id=user_id, title=title)
    append_message(db, session=session, role="user", content=question)
    append_message(db, session=session, role="assistant", content=answer)
    db.commit()
    db.refresh(session)
    return session


def list_sessions(db: Session, *, user_id: str, limit: int = 50) -> list[dict]:
    sessions = db.scalars(
        select(ChatSession)
        .where(ChatSession.user_id == user_id)
        .order_by(ChatSession.updated_at.desc())
        .limit(limit)
    ).all()
    if not sessions:
        return []

    ids = [s.id for s in sessions]
    size_rows = db.execute(
        select(ChatMessage.session_id, func.coalesce(func.sum(ChatMessage.size_bytes), 0))
        .where(ChatMessage.session_id.in_(ids))
        .group_by(ChatMessage.session_id)
    ).all()
    size_map = {str(sid): int(total or 0) for sid, total in size_rows}
    # Also count title bytes toward displayed size
    out: list[dict] = []
    for s in sessions:
        msg_bytes = size_map.get(str(s.id), 0)
        title_bytes = _utf8_size(s.title)
        total = msg_bytes + title_bytes
        out.append(
            {
                "id": s.id,
                "title": s.title,
                "created_at": s.created_at,
                "updated_at": s.updated_at,
                "size_bytes": total,
                "size_label": format_size_label(total),
            }
        )
    return out


def delete_session(db: Session, *, session_id: str, user_id: str) -> bool:
    session = db.scalars(
        select(ChatSession).where(
            ChatSession.id == session_id, ChatSession.user_id == user_id
        )
    ).first()
    if not session:
        return False
    db.delete(session)
    db.commit()
    return True


def session_detail(db: Session, *, session_id: str, user_id: str) -> dict | None:
    session = get_session_for_user(db, session_id=session_id, user_id=user_id)
    if not session:
        return None
    messages = list(session.messages or [])
    total = _utf8_size(session.title) + sum(int(m.size_bytes or 0) for m in messages)
    return {
        "id": session.id,
        "title": session.title,
        "created_at": session.created_at,
        "updated_at": session.updated_at,
        "size_bytes": total,
        "size_label": format_size_label(total),
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "size_bytes": m.size_bytes,
                "size_label": format_size_label(int(m.size_bytes or 0)),
                "created_at": m.created_at,
            }
            for m in messages
        ],
    }
