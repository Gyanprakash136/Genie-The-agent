"""Add order lifecycle timestamps, monotonic status sequence, and notification idempotency.

Revision ID: 0014_order_lifecycle_idempotency
Revises: 0013_cart_unbound_idempotency
Create Date: 2026-12-25 17:20:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from app.infrastructure.database.base import APP_SCHEMA
from sqlalchemy.dialects import postgresql

revision: str = "0014_order_lifecycle_idempotency"
down_revision: str = "0013_cart_unbound_idempotency"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        schema=APP_SCHEMA,
    )
    op.add_column(
        "orders",
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        schema=APP_SCHEMA,
    )
    op.add_column(
        "orders",
        sa.Column("cancellation_reason", sa.String(length=255), nullable=True),
        schema=APP_SCHEMA,
    )

    op.add_column(
        "order_status_events",
        sa.Column("sequence_number", sa.Integer(), server_default=sa.text("1"), nullable=False),
        schema=APP_SCHEMA,
    )
    op.create_unique_constraint(
        "uq_order_status_events_order_seq",
        "order_status_events",
        ["order_id", "sequence_number"],
        schema=APP_SCHEMA,
    )
    op.create_check_constraint(
        "ck_order_status_events_positive_sequence_number",
        "order_status_events",
        "sequence_number >= 1",
        schema=APP_SCHEMA,
    )

    op.add_column(
        "notifications",
        sa.Column("source_event_id", postgresql.UUID(as_uuid=True), nullable=True),
        schema=APP_SCHEMA,
    )
    op.create_index(
        "uq_notifications_source_event_id",
        "notifications",
        ["source_event_id"],
        unique=True,
        schema=APP_SCHEMA,
        postgresql_where=sa.text("source_event_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_notifications_source_event_id",
        table_name="notifications",
        schema=APP_SCHEMA,
        postgresql_where=sa.text("source_event_id IS NOT NULL"),
    )
    op.drop_column("notifications", "source_event_id", schema=APP_SCHEMA)

    op.drop_constraint(
        "ck_order_status_events_positive_sequence_number",
        "order_status_events",
        schema=APP_SCHEMA,
        type_="check",
    )
    op.drop_constraint(
        "uq_order_status_events_order_seq",
        "order_status_events",
        schema=APP_SCHEMA,
        type_="unique",
    )
    op.drop_column("order_status_events", "sequence_number", schema=APP_SCHEMA)

    op.drop_column("orders", "cancellation_reason", schema=APP_SCHEMA)
    op.drop_column("orders", "cancelled_at", schema=APP_SCHEMA)
    op.drop_column("orders", "delivered_at", schema=APP_SCHEMA)
