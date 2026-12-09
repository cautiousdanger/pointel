"""Extraction log API schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class ExtractionLogOut(BaseModel):
    """Pipeline stage log row."""

    id: str
    document_id: str
    stage: str
    status: str
    model_used: str | None = None
    error: str | None = None
    duration_ms: int | None = None
    created_at: datetime

    model_config = {"from_attributes": True}