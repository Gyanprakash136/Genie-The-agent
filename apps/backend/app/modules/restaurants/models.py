"""Restaurant operations order handling ORM model."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.infrastructure.database.base import APP_SCHEMA, Base
from app.infrastructure.database.enums import RestaurantOperationStatus
from app.infrastructure.database.mixins import TimestampMixin, sql_enum_values
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column


class RestaurantOrderOperation(TimestampMixin, Base):
    """Operational fulfillment state for an order scoped to its restaurant."""

    __tablename__ = "restaurant_order_operations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True, nullable=False)
    restaurant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    operator_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=RestaurantOperationStatus.PENDING_ACCEPTANCE.value,
        server_default=text(f"'{RestaurantOperationStatus.PENDING_ACCEPTANCE.value}'"),
    )
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    prep_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    estimated_ready_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    actual_ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["order_id", "restaurant_id"],
            [f"{APP_SCHEMA}.orders.id", f"{APP_SCHEMA}.orders.restaurant_id"],
            ondelete="RESTRICT",
            name="fk_rest_ops_order_restaurant",
        ),
        CheckConstraint(
            f"status IN ({sql_enum_values(RestaurantOperationStatus)})",
            name="valid_status",
        ),
        Index("ix_rest_ops_restaurant_status", "restaurant_id", "status"),
    )
