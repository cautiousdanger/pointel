"""Technology category taxonomy."""

from __future__ import annotations

from sqlalchemy import Boolean, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


class TechnologyCategory(Base):
    """Hierarchical technology category used for classification and RFP matching."""

    __tablename__ = "technology_category"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, server_default=func.uuid_generate_v4()
    )
    name: Mapped[str] = mapped_column(String(256), unique=True, nullable=False)
    parent_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("technology_category.id"), nullable=True
    )
    keywords: Mapped[list[str] | None] = mapped_column(ARRAY(Text), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")

    parent = relationship("TechnologyCategory", remote_side=[id], backref="children")
    po_maps = relationship("PoTechnologyMap", back_populates="category")
