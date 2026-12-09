"""Chat request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.po import PoListItem


class ChatRequest(BaseModel):
    """User natural-language question."""

    question: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(
        default=None, description="Continue an existing chat session when set"
    )


class ChatResponse(BaseModel):
    """Answer phrased only from DB rows plus the filter used."""

    answer: str
    rows: list[PoListItem]
    filter: dict[str, Any]
    currency_note: str
    session_id: str | None = None


class ChatSessionSummary(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    size_bytes: int
    size_label: str


class ChatMessageOut(BaseModel):
    id: str
    role: str
    content: str
    size_bytes: int
    size_label: str
    created_at: datetime


class ChatSessionDetail(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    size_bytes: int
    size_label: str
    messages: list[ChatMessageOut]
