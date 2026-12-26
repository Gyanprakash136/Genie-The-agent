"""Create outbox events and notifications tables

Revision ID: 0010_outbox_notifications
Revises: 0009_ai_support_security
Create Date: 2026-12-25 13:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_outbox_notifications"
down_revision: str | Sequence[str] | None = "0009_ai_support_security"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "outbox_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("aggregate_type", sa.String(length=64), nullable=False),
        sa.Column("aggregate_id", sa.String(length=128), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status", sa.String(length=32), server_default=sa.text("'pending'"), nullable=False
        ),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("attempt_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'retry', 'processed', 'dead_letter')",
            name=op.f("ck_outbox_events_valid_status"),
        ),
        sa.CheckConstraint(
            "attempt_count >= 0", name=op.f("ck_outbox_events_non_negative_attempts")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outbox_events")),
        schema="twiggy",
    )
    op.create_index(
        "ix_outbox_pending_due",
        "outbox_events",
        ["available_at", "created_at"],
        unique=False,
        schema="twiggy",
        postgresql_where=sa.text("status IN ('pending', 'retry')"),
    )
    op.create_table(
        "notifications",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("notification_type", sa.String(length=64), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=True),
        sa.Column("resource_id", sa.String(length=128), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("is_read", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_notifications_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
        schema="twiggy",
    )
    op.create_index(
        "ix_notifications_unread_user_created",
        "notifications",
        ["user_id", "created_at"],
        unique=False,
        schema="twiggy",
        postgresql_where=sa.text("is_read = false"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notifications_unread_user_created",
        table_name="notifications",
        schema="twiggy",
        postgresql_where=sa.text("is_read = false"),
    )
    op.drop_table("notifications", schema="twiggy")
    op.drop_index(
        "ix_outbox_pending_due",
        table_name="outbox_events",
        schema="twiggy",
        postgresql_where=sa.text("status IN ('pending', 'retry')"),
    )
    op.drop_table("outbox_events", schema="twiggy")
