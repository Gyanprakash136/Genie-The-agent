"""Create optional payment tables

Revision ID: 0007_payments
Revises: 0006_orders_and_lifecycle
Create Date: 2026-12-25 13:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_payments"
down_revision: str | Sequence[str] | None = "0006_orders_and_lifecycle"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "payment_sessions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("order_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_session_id", sa.String(length=128), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default=sa.text("'INR'"), nullable=False),
        sa.Column(
            "status", sa.String(length=32), server_default=sa.text("'created'"), nullable=False
        ),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('created', 'pending', 'authorized', 'captured', 'failed', 'expired', 'refunded')",
            name=op.f("ck_payment_sessions_valid_status"),
        ),
        sa.CheckConstraint(
            "amount_paise >= 0", name=op.f("ck_payment_sessions_non_negative_amount")
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_payment_sessions_expires_after_creation")
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "user_id"],
            ["twiggy.orders.id", "twiggy.orders.user_id"],
            name="fk_payment_sessions_order_user",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_sessions")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_payment_sessions_idempotency_key")),
        sa.UniqueConstraint(
            "provider", "provider_session_id", name="uq_payment_sessions_provider_ref"
        ),
        schema="twiggy",
    )
    op.create_index(
        "ix_payment_sessions_order_id",
        "payment_sessions",
        ["order_id"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "payments",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("payment_session_id", sa.UUID(), nullable=False),
        sa.Column("order_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_payment_id", sa.String(length=128), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default=sa.text("'INR'"), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('created', 'pending', 'authorized', 'captured', 'failed', 'expired', 'refunded')",
            name=op.f("ck_payments_valid_status"),
        ),
        sa.CheckConstraint("amount_paise >= 0", name=op.f("ck_payments_non_negative_amount")),
        sa.ForeignKeyConstraint(
            ["order_id", "user_id"],
            ["twiggy.orders.id", "twiggy.orders.user_id"],
            name="fk_payments_order_user",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payment_session_id"],
            ["twiggy.payment_sessions.id"],
            name=op.f("fk_payments_payment_session_id_payment_sessions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payments")),
        sa.UniqueConstraint("provider", "provider_payment_id", name="uq_payments_provider_ref"),
        schema="twiggy",
    )
    op.create_index("ix_payments_order_id", "payments", ["order_id"], unique=False, schema="twiggy")
    op.create_table(
        "payment_webhook_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_event_id", sa.String(length=128), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column(
            "processing_status",
            sa.String(length=32),
            server_default=sa.text("'received'"),
            nullable=False,
        ),
        sa.Column("payload_sanitized", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "processing_status IN ('received', 'processed', 'ignored', 'failed')",
            name=op.f("ck_payment_webhook_events_valid_processing_status"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_webhook_events")),
        sa.UniqueConstraint(
            "provider", "provider_event_id", name="uq_payment_webhook_events_provider_event"
        ),
        schema="twiggy",
    )
    op.create_table(
        "refunds",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("payment_id", sa.UUID(), nullable=False),
        sa.Column("order_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_refund_id", sa.String(length=128), nullable=True),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column(
            "status", sa.String(length=32), server_default=sa.text("'requested'"), nullable=False
        ),
        sa.Column("reason", sa.String(length=255), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('requested', 'processing', 'succeeded', 'failed')",
            name=op.f("ck_refunds_valid_status"),
        ),
        sa.CheckConstraint("amount_paise > 0", name=op.f("ck_refunds_positive_amount")),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["twiggy.orders.id"],
            name=op.f("fk_refunds_order_id_orders"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["twiggy.payments.id"],
            name=op.f("fk_refunds_payment_id_payments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refunds")),
        sa.UniqueConstraint("provider", "provider_refund_id", name="uq_refunds_provider_ref"),
        schema="twiggy",
    )
    op.create_index("ix_refunds_order_id", "refunds", ["order_id"], unique=False, schema="twiggy")


def downgrade() -> None:
    op.drop_index("ix_refunds_order_id", table_name="refunds", schema="twiggy")
    op.drop_table("refunds", schema="twiggy")
    op.drop_table("payment_webhook_events", schema="twiggy")
    op.drop_index("ix_payments_order_id", table_name="payments", schema="twiggy")
    op.drop_table("payments", schema="twiggy")
    op.drop_index("ix_payment_sessions_order_id", table_name="payment_sessions", schema="twiggy")
    op.drop_table("payment_sessions", schema="twiggy")
