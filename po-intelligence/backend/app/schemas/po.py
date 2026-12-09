"""PO list/detail schemas."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field


class PoLineItemOut(BaseModel):
    """Line item for API responses — fixed columns + document-specific extras."""

    id: str
    serial_no: int | None = None
    description: str | None = None
    product_details: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    line_total: Decimal | None = None
    tax: Decimal | None = None
    source_page: int | None = None
    confidence: Decimal | None = None
    extra_fields: dict[str, Any] = Field(default_factory=dict)

    model_config = {"from_attributes": True}


class PoListItem(BaseModel):
    """Compact PO row for tables."""

    id: str
    po_number: str
    customer_name: str | None = None
    vendor_name: str | None = None
    bidder_name: str | None = None
    po_date: date | None = None
    currency: str | None = None
    grand_total: Decimal | None = None
    extraction_status: str
    confidence: Decimal | None = None
    categories: list[str] = Field(default_factory=list)
    document_id: str | None = None


class PoDetail(PoListItem):
    """Full PO with line items and document-specific header fields."""

    subtotal: Decimal | None = None
    tax_total: Decimal | None = None
    terms_text: str | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime | None = None
    extra_fields: dict[str, Any] = Field(default_factory=dict)
    line_items: list[PoLineItemOut] = Field(default_factory=list)


class DashboardStats(BaseModel):
    """Dashboard counters."""

    po_count: int
    needs_review: int
    needs_review_count: int | None = None  # alias for frontend
    document_count: int
    category_count: int
    success_count: int
    failed_count: int


# Aliases used by earlier search deps
PoMasterSummary = PoListItem
PoMasterDetail = PoDetail
