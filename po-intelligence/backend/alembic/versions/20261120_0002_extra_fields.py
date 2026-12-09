"""Add flexible extra_fields JSON for document-specific PO data.

Revision ID: 20261120_0002
Revises: 20260326_0001
Create Date: 2026-11-20
"""

from __future__ import annotations

from alembic import op

revision = "20261120_0002"
down_revision = "20260326_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE po_master ADD COLUMN IF NOT EXISTS extra_fields JSONB DEFAULT '{}'::jsonb"
    )
    op.execute(
        "ALTER TABLE po_line_item ADD COLUMN IF NOT EXISTS extra_fields JSONB DEFAULT '{}'::jsonb"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE po_line_item DROP COLUMN IF EXISTS extra_fields")
    op.execute("ALTER TABLE po_master DROP COLUMN IF EXISTS extra_fields")
