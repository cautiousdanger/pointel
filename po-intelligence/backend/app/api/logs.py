"""Extraction log listing."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, require_role
from app.core.db import get_db
from app.models.extraction_log import ExtractionLog
from app.schemas.common import Paginated

router = APIRouter(prefix="/logs", tags=["logs"])


class ExtractionLogOut(BaseModel):
    """One extraction stage log entry."""

    id: str
    document_id: str
    stage: str
    status: str
    model_used: str | None = None
    error: str | None = None
    raw_output: dict[str, Any] | None = None
    duration_ms: int | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("/extraction", response_model=Paginated[ExtractionLogOut])
def list_extraction_logs(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("reviewer"))],
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    document_id: str | None = None,
) -> Paginated[ExtractionLogOut]:
    """Paginated extraction logs, optionally filtered by document."""
    stmt = select(ExtractionLog)
    if document_id:
        stmt = stmt.where(ExtractionLog.document_id == document_id)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.scalars(
        stmt.order_by(ExtractionLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return Paginated(
        items=[ExtractionLogOut.model_validate(r) for r in rows],
        total=int(total),
        page=page,
        page_size=page_size,
    )
