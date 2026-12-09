"""Initial schema with pgvector, FTS indexes, and technology seed.

Revision ID: 20260326_0001
Revises:
Create Date: 2026-03-26
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "20260326_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SEED_CATEGORIES: list[tuple[str, list[str]]] = [
    ("Servers", ["server", "blade", "rackmount", "cpu", "processor", "xeon", "epyc"]),
    ("Storage", ["storage", "san", "nas", "disk", "ssd", "hdd", "flash array"]),
    ("Backup", ["backup", "vtl", "tape", "restore", "replication", "snapshot"]),
    ("Networking", ["switch", "router", "firewall", "network", "lan", "wan", "wifi", "nic"]),
    ("Security", ["security", "siem", "endpoint", "antivirus", "iam", "zero trust"]),
    (
        "Cloud Infrastructure",
        ["cloud", "iaas", "paas", "hyperscaler", "azure", "aws", "gcp"],
    ),
    (
        "Data Centre Infrastructure",
        ["data centre", "data center", "rack", "pdu", "ups", "cooling", "dcim"],
    ),
    ("Software", ["software", "license", "subscription", "os", "database", "middleware"]),
    ("Hardware", ["hardware", "appliance", "peripheral", "workstation", "desktop", "laptop"]),
    ("IT Services", ["service", "amc", "support", "managed service", "implementation", "consulting"]),
    ("Other Technologies", []),
]


def upgrade() -> None:
    """Create all tables, indexes, and seed technology categories."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"')
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "customer",
        sa.Column("id", postgresql.UUID(as_uuid=False), server_default=sa.text("uuid_generate_v4()"), primary_key=True),
        sa.Column("name", sa.String(512), nullable=False),
        sa.Column("normalized_name", sa.String(512), nullable=False),
        sa.Column("aliases", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_customer_normalized_name", "customer", ["normalized_name"])

    op.create_table(
        "vendor",
        sa.Column("id", postgresql.UUID(as_uuid=False), server_default=sa.text("uuid_generate_v4()"), primary_key=True),
        sa.Column("name", sa.String(512), nullable=False),
        sa.Column("normalized_name", sa.String(512), nullable=False),
    )
    op.create_index("ix_vendor_normalized_name", "vendor", ["normalized_name"])

    op.create_table(
        "document",
        sa.Column("id", postgresql.UUID(as_uuid=False), server_default=sa.text("uuid_generate_v4()"), primary_key=True),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("filename", sa.String(1024), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("sharepoint_url", sa.Text(), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("is_scanned", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("status", sa.String(64), server_default="pending", nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("sha256", name="uq_document_sha256"),
    )
    op.create_index("ix_document_sha256", "document", ["sha256"])

    op.create_table(
        "technology_category",
        sa.Column("id", postgresql.UUID(as_uuid=False), server_default=sa.text("uuid_generate_v4()"), primary_key=True),
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("parent_id", postgresql.UUID(as_uuid=False), sa.ForeignKey("technology_category.id"), nullable=True),
        sa.Column("keywords", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.UniqueConstraint("name", name="uq_technology_category_name"),
    )

    op.create_table(
        "po_master",
        sa.Column("id", postgresql.UUID(as_uuid=False), server_default=sa.text("uuid_generate_v4()"), primary_key=True),
        sa.Column("po_number", sa.String(256), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=False), sa.ForeignKey("customer.id"), nullable=True),
        sa.Column("vendor_id", postgresql.UUID(as_uuid=False), sa.ForeignKey("vendor.id"), nullable=True),
        sa.Column("bidder_name", sa.String(512), nullable=True),
        sa.Column("po_date", sa.Date(), nullable=True),
        sa.Column("currency", sa.String(16), nullable=True),
        sa.Column("subtotal", sa.Numeric(18, 2), nullable=True),
        sa.Column("tax_total", sa.Numeric(18, 2), nullable=True),
        sa.Column("grand_total", sa.Numeric(18, 2), nullable=True),
        sa.Column("terms_text", sa.Text(), nullable=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=False), sa.ForeignKey("document.id"), nullable=True),
        sa.Column("extraction_status", sa.String(32), server_default="needs_review", nullable=False),
        sa.Column("confidence", sa.Numeric(4, 3), nullable=True),
        sa.Column("reviewed_by", sa.String(256), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("po_number", "customer_id", name="uq_po_number_customer"),
    )
    op.create_index("ix_po_master_po_number", "po_master", ["po_number"])
    op.create_index("ix_po_master_customer_id", "po_master", ["customer_id"])
    op.create_index("ix_po_master_po_date", "po_master", ["po_date"])
    op.create_index("ix_po_master_grand_total", "po_master", ["grand_total"])

    op.create_table(
        "po_line_item",
        sa.Column("id", postgresql.UUID(as_uuid=False), server_default=sa.text("uuid_generate_v4()"), primary_key=True),
        sa.Column("po_id", postgresql.UUID(as_uuid=False), sa.ForeignKey("po_master.id", ondelete="CASCADE"), nullable=False),
        sa.Column("serial_no", sa.Integer(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("product_details", sa.Text(), nullable=True),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=True),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=True),
        sa.Column("line_total", sa.Numeric(18, 2), nullable=True),
        sa.Column("tax", sa.Numeric(18, 2), nullable=True),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.Column("confidence", sa.Numeric(4, 3), nullable=True),
        sa.Column("embedding", Vector(768), nullable=True),
    )
    op.create_index("ix_po_line_item_po_id", "po_line_item", ["po_id"])

    # GIN full-text index on line item descriptions
    op.execute(
        """
        CREATE INDEX ix_po_line_item_description_fts
        ON po_line_item
        USING GIN (to_tsvector('english', coalesce(description, '')))
        """
    )

    op.create_table(
        "po_technology_map",
        sa.Column("id", postgresql.UUID(as_uuid=False), server_default=sa.text("uuid_generate_v4()"), primary_key=True),
        sa.Column("po_id", postgresql.UUID(as_uuid=False), sa.ForeignKey("po_master.id", ondelete="CASCADE"), nullable=False),
        sa.Column("line_item_id", postgresql.UUID(as_uuid=False), sa.ForeignKey("po_line_item.id", ondelete="CASCADE"), nullable=True),
        sa.Column("category_id", postgresql.UUID(as_uuid=False), sa.ForeignKey("technology_category.id"), nullable=False),
        sa.Column("confidence", sa.Numeric(4, 3), nullable=True),
        sa.Column("method", sa.String(16), nullable=False),
    )
    op.create_index("ix_po_technology_map_po_id", "po_technology_map", ["po_id"])
    op.create_index("ix_po_technology_map_category_id", "po_technology_map", ["category_id"])

    op.create_table(
        "extraction_log",
        sa.Column("id", postgresql.UUID(as_uuid=False), server_default=sa.text("uuid_generate_v4()"), primary_key=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=False), sa.ForeignKey("document.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("model_used", sa.String(128), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("raw_output", postgresql.JSONB(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_extraction_log_document_id", "extraction_log", ["document_id"])

    op.create_table(
        "review_queue",
        sa.Column("id", postgresql.UUID(as_uuid=False), server_default=sa.text("uuid_generate_v4()"), primary_key=True),
        sa.Column("po_id", postgresql.UUID(as_uuid=False), sa.ForeignKey("po_master.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("assigned_to", sa.String(256), nullable=True),
        sa.Column("status", sa.String(32), server_default="pending", nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_review_queue_po_id", "review_queue", ["po_id"])

    op.create_table(
        "audit_log",
        sa.Column("id", postgresql.UUID(as_uuid=False), server_default=sa.text("uuid_generate_v4()"), primary_key=True),
        sa.Column("user_id", sa.String(256), nullable=False),
        sa.Column("action", sa.String(128), nullable=False),
        sa.Column("query_text", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_audit_log_user_id", "audit_log", ["user_id"])

    op.create_table(
        "job",
        sa.Column("id", postgresql.UUID(as_uuid=False), server_default=sa.text("uuid_generate_v4()"), primary_key=True),
        sa.Column("job_type", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), server_default="pending", nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=True),
        sa.Column("result", postgresql.JSONB(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="3", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_job_job_type", "job", ["job_type"])
    op.create_index("ix_job_status", "job", ["status"])

    # Seed technology categories
    categories = sa.table(
        "technology_category",
        sa.column("name", sa.String),
        sa.column("keywords", postgresql.ARRAY(sa.Text())),
        sa.column("active", sa.Boolean),
    )
    op.bulk_insert(
        categories,
        [{"name": name, "keywords": keywords or None, "active": True} for name, keywords in SEED_CATEGORIES],
    )


def downgrade() -> None:
    """Drop all Phase 1 tables."""
    op.drop_table("job")
    op.drop_table("audit_log")
    op.drop_table("review_queue")
    op.drop_table("extraction_log")
    op.drop_table("po_technology_map")
    op.execute("DROP INDEX IF EXISTS ix_po_line_item_description_fts")
    op.drop_table("po_line_item")
    op.drop_table("po_master")
    op.drop_table("technology_category")
    op.drop_table("document")
    op.drop_table("vendor")
    op.drop_table("customer")
