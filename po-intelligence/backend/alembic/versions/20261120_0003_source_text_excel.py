"""Add source_text and excel_export_path on po_master for deep chat + per-PO Excel.

Revision ID: 20261120_0003
Revises: 20261120_0002
Create Date: 2026-11-20
"""

from __future__ import annotations

from alembic import op

revision = "20261120_0003"
down_revision = "20261120_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE po_master ADD COLUMN IF NOT EXISTS source_text TEXT")
    op.execute("ALTER TABLE po_master ADD COLUMN IF NOT EXISTS excel_export_path TEXT")


def downgrade() -> None:
    op.execute("ALTER TABLE po_master DROP COLUMN IF EXISTS excel_export_path")
    op.execute("ALTER TABLE po_master DROP COLUMN IF EXISTS source_text")
