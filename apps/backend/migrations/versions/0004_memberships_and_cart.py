"""Create restaurant memberships, carts, cart items, and order constraints

Revision ID: 0004_memberships_and_cart
Revises: 0003_restaurants_and_catalogue
Create Date: 2026-12-25 13:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_memberships_and_cart"
down_revision: str | Sequence[str] | None = "0003_restaurants_and_catalogue"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "restaurant_memberships",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("restaurant_id", sa.String(length=32), nullable=False),
        sa.Column("membership_role", sa.String(length=32), nullable=False),
        sa.Column(
            "status", sa.String(length=32), server_default=sa.text("'active'"), nullable=False
        ),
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
            "membership_role IN ('owner', 'manager', 'staff')",
            name=op.f("ck_restaurant_memberships_valid_membership_role"),
        ),
        sa.CheckConstraint(
            "status IN ('active', 'suspended', 'revoked')",
            name=op.f("ck_restaurant_memberships_valid_membership_status"),
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["twiggy.restaurants.id"],
            name=op.f("fk_restaurant_memberships_restaurant_id_restaurants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_restaurant_memberships_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_restaurant_memberships")),
        sa.UniqueConstraint("user_id", "restaurant_id", name="uq_restaurant_memberships_user_rest"),
        schema="twiggy",
    )
    op.create_index(
        "ix_restaurant_memberships_restaurant",
        "restaurant_memberships",
        ["restaurant_id", "status"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "carts",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("restaurant_id", sa.String(length=32), nullable=False),
        sa.Column(
            "status", sa.String(length=32), server_default=sa.text("'active'"), nullable=False
        ),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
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
            "status IN ('active', 'checked_out', 'abandoned')", name=op.f("ck_carts_valid_status")
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_carts_positive_version")),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["twiggy.restaurants.id"],
            name=op.f("fk_carts_restaurant_id_restaurants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_carts_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_carts")),
        sa.UniqueConstraint("id", "restaurant_id", name="uq_carts_id_restaurant"),
        sa.UniqueConstraint("id", "user_id", "restaurant_id", name="uq_carts_id_user_restaurant"),
        sa.UniqueConstraint("id", "user_id", name="uq_carts_id_user"),
        schema="twiggy",
    )
    op.create_index(
        "ix_carts_user_status", "carts", ["user_id", "status"], unique=False, schema="twiggy"
    )
    op.create_index(
        "uq_carts_one_active_per_user",
        "carts",
        ["user_id"],
        unique=True,
        schema="twiggy",
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_table(
        "cart_items",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("cart_id", sa.UUID(), nullable=False),
        sa.Column("restaurant_id", sa.String(length=32), nullable=False),
        sa.Column("dish_id", sa.String(length=32), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price_paise", sa.BigInteger(), nullable=False),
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
            "quantity >= 1 AND quantity <= 50", name=op.f("ck_cart_items_valid_quantity")
        ),
        sa.CheckConstraint(
            "unit_price_paise >= 0", name=op.f("ck_cart_items_non_negative_unit_price")
        ),
        sa.ForeignKeyConstraint(
            ["cart_id", "restaurant_id"],
            ["twiggy.carts.id", "twiggy.carts.restaurant_id"],
            name="fk_cart_items_cart_restaurant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["twiggy.dishes.id", "twiggy.dishes.restaurant_id"],
            name="fk_cart_items_dish_restaurant",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cart_items")),
        sa.UniqueConstraint("cart_id", "dish_id", name="uq_cart_items_cart_dish"),
        schema="twiggy",
    )
    op.create_index(
        "ix_cart_items_cart_id", "cart_items", ["cart_id"], unique=False, schema="twiggy"
    )
    op.create_table(
        "order_constraints",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("cart_id", sa.UUID(), nullable=True),
        sa.Column("required_diet", sa.String(length=32), nullable=True),
        sa.Column(
            "additional_allergens",
            postgresql.ARRAY(sa.String(length=32)),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("max_budget_paise", sa.BigInteger(), nullable=True),
        sa.Column("price_comparison", sa.String(length=8), nullable=True),
        sa.Column("max_eta_minutes", sa.Integer(), nullable=True),
        sa.Column("spice_preference", sa.String(length=32), nullable=True),
        sa.Column(
            "cuisine_preferences",
            postgresql.ARRAY(sa.String(length=64)),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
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
            "additional_allergens::text[] <@ ARRAY['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish']::text[]",
            name=op.f("ck_order_constraints_valid_additional_allergens"),
        ),
        sa.CheckConstraint(
            "price_comparison IS NULL OR price_comparison IN ('lt', 'lte')",
            name=op.f("ck_order_constraints_valid_price_comparison"),
        ),
        sa.CheckConstraint(
            "required_diet IS NULL OR required_diet IN ('veg', 'jain', 'eggetarian', 'nonveg')",
            name=op.f("ck_order_constraints_valid_required_diet"),
        ),
        sa.CheckConstraint(
            "max_budget_paise IS NULL OR max_budget_paise >= 0",
            name=op.f("ck_order_constraints_non_negative_max_budget"),
        ),
        sa.CheckConstraint(
            "max_eta_minutes IS NULL OR (max_eta_minutes > 0 AND max_eta_minutes <= 240)",
            name=op.f("ck_order_constraints_valid_max_eta"),
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_order_constraints_positive_version")),
        sa.ForeignKeyConstraint(
            ["cart_id", "user_id"],
            ["twiggy.carts.id", "twiggy.carts.user_id"],
            name="fk_order_constraints_cart_user",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_order_constraints_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_constraints")),
        sa.UniqueConstraint("user_id", "cart_id", name="uq_order_constraints_user_cart"),
        schema="twiggy",
    )


def downgrade() -> None:
    op.drop_table("order_constraints", schema="twiggy")
    op.drop_index("ix_cart_items_cart_id", table_name="cart_items", schema="twiggy")
    op.drop_table("cart_items", schema="twiggy")
    op.drop_index(
        "uq_carts_one_active_per_user",
        table_name="carts",
        schema="twiggy",
        postgresql_where=sa.text("status = 'active'"),
    )
    op.drop_index("ix_carts_user_status", table_name="carts", schema="twiggy")
    op.drop_table("carts", schema="twiggy")
    op.drop_index(
        "ix_restaurant_memberships_restaurant", table_name="restaurant_memberships", schema="twiggy"
    )
    op.drop_table("restaurant_memberships", schema="twiggy")
