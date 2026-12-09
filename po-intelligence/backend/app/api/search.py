"""Structured JSON search endpoint."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.serializers import po_to_list_item
from app.core.auth import CurrentUser, require_role
from app.core.db import get_db
from app.schemas.po import PoListItem
from app.services.search import search_pos

router = APIRouter(prefix="/search", tags=["search"])


class SearchFiltersIn(BaseModel):
    """JSON filter body produced by the chatbot LLM (never SQL)."""

    customer: str | None = None
    technology: str | None = None
    po_number: str | None = None
    min_total: float | None = None
    max_total: float | None = None
    value_min: float | None = None
    value_max: float | None = None
    date_from: str | None = None
    date_to: str | None = None
    text: str | None = None
    q: str | None = None
    currency: str | None = None
    extraction_status: str | None = None
    skip: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=200)


class SearchFiltersOut(BaseModel):
    """Search metadata response."""

    filters: dict[str, Any]
    total: int
    skip: int
    limit: int
    items: list[PoListItem] = Field(default_factory=list)


@router.post("", response_model=SearchFiltersOut)
def search_post(
    body: SearchFiltersIn,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_role("viewer"))],
) -> SearchFiltersOut:
    """Search POs using JSON filters (no raw SQL)."""
    filters = body.model_dump(exclude={"skip", "limit"}, exclude_none=True)
    rows, total = search_pos(db, filters, skip=body.skip, limit=body.limit)
    return SearchFiltersOut(
        filters=filters,
        total=total,
        skip=body.skip,
        limit=body.limit,
        items=[po_to_list_item(po) for po in rows],
    )
