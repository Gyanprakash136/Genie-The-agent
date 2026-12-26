"""Create orders, order items, and order status events

Revision ID: 0006_orders_and_lifecycle
Revises: 0005_checkout_and_approvals
Create Date: 2026-12-25 13:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_orders_and_lifecycle"
down_revision: str | Sequence[str] | None = "0005_checkout_and_approvals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "orders",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("order_number", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("restaurant_id", sa.String(length=32), nullable=False),
        sa.Column("cart_id", sa.UUID(), nullable=False),
        sa.Column("checkout_confirmation_id", sa.UUID(), nullable=False),
        sa.Column(
            "status", sa.String(length=32), server_default=sa.text("'PLACED'"), nullable=False
        ),
        sa.Column("subtotal_paise", sa.BigInteger(), nullable=False),
        sa.Column(
            "delivery_fee_paise", sa.BigInteger(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column("delivery_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("estimated_eta_minutes", sa.Integer(), nullable=False),
        sa.Column("next_transition_at", sa.DateTime(timezone=True), nullable=True),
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
            "status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')",
            name=op.f("ck_orders_valid_status"),
        ),
        sa.CheckConstraint(
            "delivery_fee_paise >= 0", name=op.f("ck_orders_non_negative_delivery_fee")
        ),
        sa.CheckConstraint(
            "estimated_eta_minutes > 0 AND estimated_eta_minutes <= 360",
            name=op.f("ck_orders_valid_eta"),
        ),
        sa.CheckConstraint("subtotal_paise >= 0", name=op.f("ck_orders_non_negative_subtotal")),
        sa.CheckConstraint(
            "total_paise = subtotal_paise + delivery_fee_paise",
            name=op.f("ck_orders_total_equals_subtotal_plus_fee"),
        ),
        sa.CheckConstraint("total_paise >= 0", name=op.f("ck_orders_non_negative_total")),
        sa.ForeignKeyConstraint(
            ["cart_id", "user_id", "restaurant_id"],
            ["twiggy.carts.id", "twiggy.carts.user_id", "twiggy.carts.restaurant_id"],
            name="fk_orders_cart_user_rest",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["checkout_confirmation_id", "user_id", "restaurant_id"],
            [
                "twiggy.checkout_confirmations.id",
                "twiggy.checkout_confirmations.user_id",
                "twiggy.checkout_confirmations.restaurant_id",
            ],
            name="fk_orders_confirmation_user_rest",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orders")),
        sa.UniqueConstraint("cart_id", name=op.f("uq_orders_cart_id")),
        sa.UniqueConstraint(
            "checkout_confirmation_id", name=op.f("uq_orders_checkout_confirmation_id")
        ),
        sa.UniqueConstraint("id", "restaurant_id", name="uq_orders_id_restaurant"),
        sa.UniqueConstraint("id", "user_id", "restaurant_id", name="uq_orders_id_user_rest"),
        sa.UniqueConstraint("id", "user_id", name="uq_orders_id_user"),
        sa.UniqueConstraint("order_number", name=op.f("uq_orders_order_number")),
        schema="twiggy",
    )
    op.create_index(
        "ix_orders_status_next_transition",
        "orders",
        ["status", "next_transition_at"],
        unique=False,
        schema="twiggy",
        postgresql_where=sa.text("next_transition_at IS NOT NULL"),
    )
    op.create_index(
        "ix_orders_user_created", "orders", ["user_id", "created_at"], unique=False, schema="twiggy"
    )
    op.create_table(
        "order_items",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("order_id", sa.UUID(), nullable=False),
        sa.Column("dish_id", sa.String(length=32), nullable=False),
        sa.Column("dish_name_snapshot", sa.String(length=200), nullable=False),
        sa.Column("dietary_category_snapshot", sa.String(length=16), nullable=False),
        sa.Column("is_jain_friendly_snapshot", sa.Boolean(), nullable=False),
        sa.Column("allergens_snapshot", postgresql.ARRAY(sa.String(length=32)), nullable=True),
        sa.Column("unit_price_paise", sa.BigInteger(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("line_total_paise", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "allergens_snapshot IS NULL OR allergens_snapshot::text[] <@ ARRAY['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish']::text[]",
            name=op.f("ck_order_items_valid_allergens_snapshot"),
        ),
        sa.CheckConstraint(
            "dietary_category_snapshot IN ('veg', 'egg', 'nonveg')",
            name=op.f("ck_order_items_valid_dietary_snapshot"),
        ),
        sa.CheckConstraint(
            "line_total_paise = unit_price_paise * quantity",
            name=op.f("ck_order_items_consistent_line_total"),
        ),
        sa.CheckConstraint("quantity >= 1", name=op.f("ck_order_items_positive_quantity")),
        sa.CheckConstraint(
            "unit_price_paise >= 0", name=op.f("ck_order_items_non_negative_unit_price")
        ),
        sa.ForeignKeyConstraint(
            ["dish_id"],
            ["twiggy.dishes.id"],
            name=op.f("fk_order_items_dish_id_dishes"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["twiggy.orders.id"],
            name=op.f("fk_order_items_order_id_orders"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_items")),
        schema="twiggy",
    )
    op.create_index(
        "ix_order_items_order_id", "order_items", ["order_id"], unique=False, schema="twiggy"
    )
    op.create_table(
        "order_status_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("order_id", sa.UUID(), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=False),
        sa.Column("event_source", sa.String(length=32), nullable=False),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "new_status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')",
            name=op.f("ck_order_status_events_valid_new_status"),
        ),
        sa.CheckConstraint(
            "previous_status IS NULL OR previous_status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')",
            name=op.f("ck_order_status_events_valid_previous_status"),
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["twiggy.orders.id"],
            name=op.f("fk_order_status_events_order_id_orders"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_status_events")),
        schema="twiggy",
    )
    op.create_index(
        "ix_order_status_events_order_created",
        "order_status_events",
        ["order_id", "created_at"],
        unique=False,
        schema="twiggy",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_order_status_events_order_created", table_name="order_status_events", schema="twiggy"
    )
    op.drop_table("order_status_events", schema="twiggy")
    op.drop_index("ix_order_items_order_id", table_name="order_items", schema="twiggy")
    op.drop_table("order_items", schema="twiggy")
    op.drop_index("ix_orders_user_created", table_name="orders", schema="twiggy")
    op.drop_index(
        "ix_orders_status_next_transition",
        table_name="orders",
        schema="twiggy",
        postgresql_where=sa.text("next_transition_at IS NOT NULL"),
    )
    op.drop_table("orders", schema="twiggy")
