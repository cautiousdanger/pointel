"""Chat session + message tables for chatbot history.

Revision ID: 20261124_0004
Revises: 20261120_0003
Create Date: 2026-11-24
"""

from __future__ import annotations

from alembic import op

revision = "20261124_0004"
down_revision = "20261120_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS chat_session (
            id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
            user_id VARCHAR(256) NOT NULL,
            title VARCHAR(512) NOT NULL DEFAULT 'New chat',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_chat_session_user_id ON chat_session (user_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS chat_message (
            id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
            session_id UUID NOT NULL REFERENCES chat_session(id) ON DELETE CASCADE,
            role VARCHAR(32) NOT NULL,
            content TEXT NOT NULL,
            size_bytes INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_chat_message_session_id ON chat_message (session_id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS chat_message")
    op.execute("DROP TABLE IF EXISTS chat_session")
