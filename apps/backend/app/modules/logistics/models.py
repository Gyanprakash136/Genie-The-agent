"""Logistics, rider, delivery assignment, route, and location event ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.infrastructure.database.base import APP_SCHEMA, Base
from app.infrastructure.database.enums import (
    DeliveryAssignmentStatus,
    LocationSource,
    RiderAvailability,
)
from app.infrastructure.database.mixins import CreatedAtMixin, TimestampMixin, sql_enum_values
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column


class Rider(TimestampMixin, Base):
    """Delivery partner profile and availability state."""

    __tablename__ = "riders"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="SET NULL"),
        unique=True,
        nullable=True,
    )
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    city: Mapped[str] = mapped_column(String(64), nullable=False)
    availability: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=RiderAvailability.OFFLINE.value,
        server_default=text(f"'{RiderAvailability.OFFLINE.value}'"),
    )
    current_latitude: Mapped[float | None] = mapped_column(Numeric(9, 6), nullable=True)
    current_longitude: Mapped[float | None] = mapped_column(Numeric(9, 6), nullable=True)

    __table_args__ = (
        CheckConstraint(
            f"availability IN ({sql_enum_values(RiderAvailability)})",
            name="valid_availability",
        ),
        CheckConstraint(
            "current_latitude IS NULL OR (current_latitude >= -90 AND current_latitude <= 90)",
            name="valid_latitude",
        ),
        CheckConstraint(
            "current_longitude IS NULL OR (current_longitude >= -180 AND current_longitude <= 180)",
            name="valid_longitude",
        ),
        Index("ix_riders_city_availability", "city", "availability"),
    )


class DeliveryAssignment(TimestampMixin, Base):
    """Order-to-rider assignment with partial unique indexes for active exclusivity."""

    __tablename__ = "delivery_assignments"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.orders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    rider_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.riders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=DeliveryAssignmentStatus.ASSIGNED.value,
        server_default=text(f"'{DeliveryAssignmentStatus.ASSIGNED.value}'"),
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("now()"),
        nullable=False,
    )
    picked_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            f"status IN ({sql_enum_values(DeliveryAssignmentStatus)})",
            name="valid_status",
        ),
        Index(
            "uq_delivery_one_active_order",
            "order_id",
            unique=True,
            postgresql_where=text("status IN ('assigned', 'picked_up', 'in_transit')"),
        ),
        Index(
            "uq_delivery_one_active_rider",
            "rider_id",
            unique=True,
            postgresql_where=text("status IN ('assigned', 'picked_up', 'in_transit')"),
        ),
    )


class DeliveryRoute(TimestampMixin, Base):
    """Planned or simulated delivery route metadata for an assignment."""

    __tablename__ = "delivery_routes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.delivery_assignments.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    distance_meters: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    waypoints_json: Mapped[list[dict[str, float]]] = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        CheckConstraint("distance_meters >= 0", name="non_negative_distance"),
        CheckConstraint("estimated_duration_seconds >= 0", name="non_negative_duration"),
    )


class RiderLocationEvent(CreatedAtMixin, Base):
    """Append-only rider location telemetry distinguishing simulated vs GPS sources."""

    __tablename__ = "rider_location_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    rider_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.riders.id", ondelete="CASCADE"),
        nullable=False,
    )
    assignment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.delivery_assignments.id", ondelete="SET NULL"),
        nullable=True,
    )
    latitude: Mapped[float] = mapped_column(Numeric(9, 6), nullable=False)
    longitude: Mapped[float] = mapped_column(Numeric(9, 6), nullable=False)
    location_source: Mapped[str] = mapped_column(String(32), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint("latitude >= -90 AND latitude <= 90", name="valid_latitude"),
        CheckConstraint("longitude >= -180 AND longitude <= 180", name="valid_longitude"),
        CheckConstraint(
            f"location_source IN ({sql_enum_values(LocationSource)})",
            name="valid_location_source",
        ),
        Index("ix_rider_location_events_rider_recorded", "rider_id", "recorded_at"),
    )
