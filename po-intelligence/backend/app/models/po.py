"""Purchase order header, line items, and technology mappings."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


class PoMaster(Base):
    """Extracted purchase-order header."""

    __tablename__ = "po_master"
    __table_args__ = (UniqueConstraint("po_number", "customer_id", name="uq_po_number_customer"),)

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, server_default=func.uuid_generate_v4()
    )
    po_number: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    customer_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("customer.id"), nullable=True, index=True
    )
    vendor_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("vendor.id"), nullable=True
    )
    bidder_name: Mapped[str | None] = mapped_column(String(512), nullable=True)
    po_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    currency: Mapped[str | None] = mapped_column(String(16), nullable=True)
    subtotal: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    tax_total: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    grand_total: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True, index=True)
    terms_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    document_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("document.id"), nullable=True
    )
    extraction_status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="needs_review"
    )
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(256), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Document-specific header fields that are not in the fixed columns
    extra_fields: Mapped[dict | None] = mapped_column(JSONB, nullable=True, server_default="{}")
    # Full extracted PDF text for deep chatbot answers (DB-backed, not cache)
    source_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Path to per-PO Excel file generated after ingest
    excel_export_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    customer = relationship("Customer", back_populates="purchase_orders")
    vendor = relationship("Vendor", back_populates="purchase_orders")
    document = relationship("Document", back_populates="purchase_orders")
    line_items = relationship(
        "PoLineItem", back_populates="purchase_order", cascade="all, delete-orphan"
    )
    technology_maps = relationship(
        "PoTechnologyMap", back_populates="purchase_order", cascade="all, delete-orphan"
    )
    review_items = relationship(
        "ReviewQueue", back_populates="purchase_order", cascade="all, delete-orphan"
    )


class PoLineItem(Base):
    """Single line extracted from a purchase order."""

    __tablename__ = "po_line_item"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, server_default=func.uuid_generate_v4()
    )
    po_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("po_master.id", ondelete="CASCADE"), nullable=False, index=True
    )
    serial_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    product_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    line_total: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    tax: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    # Document-specific line fields (Need By date, UOM, HSN/SAC, tax row labels, etc.)
    extra_fields: Mapped[dict | None] = mapped_column(JSONB, nullable=True, server_default="{}")
    embedding = mapped_column(Vector(768), nullable=True)

    purchase_order = relationship("PoMaster", back_populates="line_items")
    technology_maps = relationship(
        "PoTechnologyMap", back_populates="line_item", cascade="all, delete-orphan"
    )


class PoTechnologyMap(Base):
    """Many-to-many link between POs / line items and technology categories."""

    __tablename__ = "po_technology_map"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, server_default=func.uuid_generate_v4()
    )
    po_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("po_master.id", ondelete="CASCADE"), nullable=False, index=True
    )
    line_item_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("po_line_item.id", ondelete="CASCADE"), nullable=True
    )
    category_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("technology_category.id"), nullable=False, index=True
    )
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    method: Mapped[str] = mapped_column(String(16), nullable=False)  # llm | rule | human

    purchase_order = relationship("PoMaster", back_populates="technology_maps")
    line_item = relationship("PoLineItem", back_populates="technology_maps")
    category = relationship("TechnologyCategory", back_populates="po_maps")
