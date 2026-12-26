"""Create restaurant operations and logistics tables

Revision ID: 0008_ops_and_logistics
Revises: 0007_payments
Create Date: 2026-12-25 13:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_ops_and_logistics"
down_revision: str | Sequence[str] | None = "0007_payments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "restaurant_order_operations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("order_id", sa.UUID(), nullable=False),
        sa.Column("restaurant_id", sa.String(length=32), nullable=False),
        sa.Column("operator_user_id", sa.UUID(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default=sa.text("'pending_acceptance'"),
            nullable=False,
        ),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("prep_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("estimated_ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.String(length=255), nullable=True),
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
            "status IN ('pending_acceptance', 'accepted', 'preparing', 'ready_for_pickup', 'rejected', 'cancelled')",
            name=op.f("ck_restaurant_order_operations_valid_status"),
        ),
        sa.ForeignKeyConstraint(
            ["operator_user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_restaurant_order_operations_operator_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "restaurant_id"],
            ["twiggy.orders.id", "twiggy.orders.restaurant_id"],
            name="fk_rest_ops_order_restaurant",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_restaurant_order_operations")),
        sa.UniqueConstraint("order_id", name=op.f("uq_restaurant_order_operations_order_id")),
        schema="twiggy",
    )
    op.create_index(
        "ix_rest_ops_restaurant_status",
        "restaurant_order_operations",
        ["restaurant_id", "status"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "riders",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("city", sa.String(length=64), nullable=False),
        sa.Column(
            "availability",
            sa.String(length=32),
            server_default=sa.text("'offline'"),
            nullable=False,
        ),
        sa.Column("current_latitude", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("current_longitude", sa.Numeric(precision=9, scale=6), nullable=True),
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
            "availability IN ('offline', 'available', 'busy')",
            name=op.f("ck_riders_valid_availability"),
        ),
        sa.CheckConstraint(
            "current_latitude IS NULL OR (current_latitude >= -90 AND current_latitude <= 90)",
            name=op.f("ck_riders_valid_latitude"),
        ),
        sa.CheckConstraint(
            "current_longitude IS NULL OR (current_longitude >= -180 AND current_longitude <= 180)",
            name=op.f("ck_riders_valid_longitude"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_riders_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_riders")),
        sa.UniqueConstraint("user_id", name=op.f("uq_riders_user_id")),
        schema="twiggy",
    )
    op.create_index(
        "ix_riders_city_availability",
        "riders",
        ["city", "availability"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "delivery_assignments",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("order_id", sa.UUID(), nullable=False),
        sa.Column("rider_id", sa.UUID(), nullable=False),
        sa.Column(
            "status", sa.String(length=32), server_default=sa.text("'assigned'"), nullable=False
        ),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("picked_up_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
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
            "status IN ('assigned', 'picked_up', 'in_transit', 'delivered', 'cancelled')",
            name=op.f("ck_delivery_assignments_valid_status"),
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["twiggy.orders.id"],
            name=op.f("fk_delivery_assignments_order_id_orders"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["rider_id"],
            ["twiggy.riders.id"],
            name=op.f("fk_delivery_assignments_rider_id_riders"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery_assignments")),
        schema="twiggy",
    )
    op.create_index(
        "uq_delivery_one_active_order",
        "delivery_assignments",
        ["order_id"],
        unique=True,
        schema="twiggy",
        postgresql_where=sa.text("status IN ('assigned', 'picked_up', 'in_transit')"),
    )
    op.create_index(
        "uq_delivery_one_active_rider",
        "delivery_assignments",
        ["rider_id"],
        unique=True,
        schema="twiggy",
        postgresql_where=sa.text("status IN ('assigned', 'picked_up', 'in_transit')"),
    )
    op.create_table(
        "delivery_routes",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("assignment_id", sa.UUID(), nullable=False),
        sa.Column("distance_meters", sa.Integer(), nullable=False),
        sa.Column("estimated_duration_seconds", sa.Integer(), nullable=False),
        sa.Column("waypoints_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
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
            "distance_meters >= 0", name=op.f("ck_delivery_routes_non_negative_distance")
        ),
        sa.CheckConstraint(
            "estimated_duration_seconds >= 0", name=op.f("ck_delivery_routes_non_negative_duration")
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id"],
            ["twiggy.delivery_assignments.id"],
            name=op.f("fk_delivery_routes_assignment_id_delivery_assignments"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery_routes")),
        sa.UniqueConstraint("assignment_id", name=op.f("uq_delivery_routes_assignment_id")),
        schema="twiggy",
    )
    op.create_table(
        "rider_location_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("rider_id", sa.UUID(), nullable=False),
        sa.Column("assignment_id", sa.UUID(), nullable=True),
        sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("location_source", sa.String(length=32), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "location_source IN ('simulated', 'device_gps')",
            name=op.f("ck_rider_location_events_valid_location_source"),
        ),
        sa.CheckConstraint(
            "latitude >= -90 AND latitude <= 90",
            name=op.f("ck_rider_location_events_valid_latitude"),
        ),
        sa.CheckConstraint(
            "longitude >= -180 AND longitude <= 180",
            name=op.f("ck_rider_location_events_valid_longitude"),
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id"],
            ["twiggy.delivery_assignments.id"],
            name=op.f("fk_rider_location_events_assignment_id_delivery_assignments"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["rider_id"],
            ["twiggy.riders.id"],
            name=op.f("fk_rider_location_events_rider_id_riders"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rider_location_events")),
        schema="twiggy",
    )
    op.create_index(
        "ix_rider_location_events_rider_recorded",
        "rider_location_events",
        ["rider_id", "recorded_at"],
        unique=False,
        schema="twiggy",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_rider_location_events_rider_recorded",
        table_name="rider_location_events",
        schema="twiggy",
    )
    op.drop_table("rider_location_events", schema="twiggy")
    op.drop_table("delivery_routes", schema="twiggy")
    op.drop_index(
        "uq_delivery_one_active_rider",
        table_name="delivery_assignments",
        schema="twiggy",
        postgresql_where=sa.text("status IN ('assigned', 'picked_up', 'in_transit')"),
    )
    op.drop_index(
        "uq_delivery_one_active_order",
        table_name="delivery_assignments",
        schema="twiggy",
        postgresql_where=sa.text("status IN ('assigned', 'picked_up', 'in_transit')"),
    )
    op.drop_table("delivery_assignments", schema="twiggy")
    op.drop_index("ix_riders_city_availability", table_name="riders", schema="twiggy")
    op.drop_table("riders", schema="twiggy")
    op.drop_index(
        "ix_rest_ops_restaurant_status", table_name="restaurant_order_operations", schema="twiggy"
    )
    op.drop_table("restaurant_order_operations", schema="twiggy")
