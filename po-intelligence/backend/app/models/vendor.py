"""Vendor master data."""

from __future__ import annotations

from sqlalchemy import String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


class Vendor(Base):
    """Supplier / OEM referenced on a purchase order."""

    __tablename__ = "vendor"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, server_default=func.uuid_generate_v4()
    )
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(512), nullable=False, index=True)

    purchase_orders = relationship("PoMaster", back_populates="vendor")
