"""Customer support ticket and event history ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.infrastructure.database.base import APP_SCHEMA, Base
from app.infrastructure.database.enums import SupportTicketPriority, SupportTicketStatus
from app.infrastructure.database.mixins import CreatedAtMixin, TimestampMixin, sql_enum_values
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column


class SupportTicket(TimestampMixin, Base):
    """Customer support ticket with composite order ownership enforcement."""

    __tablename__ = "support_tickets"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    issue_category: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=SupportTicketStatus.OPEN.value,
        server_default=text(f"'{SupportTicketStatus.OPEN.value}'"),
    )
    priority: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=SupportTicketPriority.MEDIUM.value,
        server_default=text(f"'{SupportTicketPriority.MEDIUM.value}'"),
    )
    assigned_operator_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["order_id", "user_id"],
            [f"{APP_SCHEMA}.orders.id", f"{APP_SCHEMA}.orders.user_id"],
            ondelete="RESTRICT",
            name="fk_support_tickets_order_user",
        ),
        CheckConstraint(
            f"status IN ({sql_enum_values(SupportTicketStatus)})",
            name="valid_status",
        ),
        CheckConstraint(
            f"priority IN ({sql_enum_values(SupportTicketPriority)})",
            name="valid_priority",
        ),
        Index("ix_support_tickets_user_status", "user_id", "status"),
    )


class SupportTicketEvent(CreatedAtMixin, Base):
    """Append-only support ticket audit and message timeline."""

    __tablename__ = "support_ticket_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    ticket_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.support_tickets.id", ondelete="CASCADE"),
        nullable=False,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (Index("ix_support_ticket_events_ticket_created", "ticket_id", "created_at"),)
