"""Search filter schemas."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field


class SearchFiltersIn(BaseModel):
    """JSON body for structured PO search."""

    customer: str | None = None
    technology: str | None = None
    po_number: str | None = None
    text: str | None = None
    min_total: Decimal | None = None
    max_total: Decimal | None = None
    date_from: date | None = None
    date_to: date | None = None
    currency: str | None = None
    extraction_status: str | None = None
    skip: int = Field(0, ge=0)
    limit: int = Field(50, ge=1, le=200)


class SearchFiltersOut(BaseModel):
    """Echo of applied filters."""

    filters: dict
    total: int
    skip: int
    limit: int