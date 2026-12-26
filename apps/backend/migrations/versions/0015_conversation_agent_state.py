"""Add agent_state, state_metadata, and turn_version to conversations.

Revision ID: 0015_conversation_agent_state
Revises: 0014_order_lifecycle_idempotency
Create Date: 2026-12-25 17:50:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from app.infrastructure.database.base import APP_SCHEMA
from sqlalchemy.dialects import postgresql

revision: str = "0015_conversation_agent_state"
down_revision: str = "0014_order_lifecycle_idempotency"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column(
            "agent_state", sa.String(length=64), server_default=sa.text("'IDLE'"), nullable=False
        ),
        schema=APP_SCHEMA,
    )
    op.add_column(
        "conversations",
        sa.Column("state_metadata", postgresql.JSONB(), nullable=True),
        schema=APP_SCHEMA,
    )
    op.add_column(
        "conversations",
        sa.Column("turn_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        schema=APP_SCHEMA,
    )


def downgrade() -> None:
    op.drop_column("conversations", "turn_version", schema=APP_SCHEMA)
    op.drop_column("conversations", "state_metadata", schema=APP_SCHEMA)
    op.drop_column("conversations", "agent_state", schema=APP_SCHEMA)
