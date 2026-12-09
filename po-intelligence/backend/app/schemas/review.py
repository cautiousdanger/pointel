"""Review queue schemas."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.po import PoListItem


class ReviewItemOut(BaseModel):
    """Review queue row."""

    id: str
    po_id: str
    reason: str
    assigned_to: str | None = None
    status: str
    purchase_order: PoListItem | None = None

    model_config = {"from_attributes": True}


class ReviewPatch(BaseModel):
    """Edit + approve payload for a review item."""

    status: str | None = None
    approve: bool | None = None
    po_number: str | None = None
    customer_name: str | None = None
    po_date: date | None = None
    currency: str | None = None
    grand_total: Decimal | None = None
    bidder_name: str | None = None
    vendor_name: str | None = None
    terms_text: str | None = None
    assign_to: str | None = None
    note: str | None = Field(default=None, max_length=2000)
