"""Allow unbound active carts, mandatory restaurant constraint, and durable cart idempotency

Revision ID: 0013_cart_unbound_idempotency
Revises: 0012_catalogue_dataset_fields
Create Date: 2026-12-25 16:55:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013_cart_unbound_idempotency"
down_revision: str | Sequence[str] | None = "0012_catalogue_dataset_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "carts",
        "restaurant_id",
        existing_type=sa.String(length=32),
        nullable=True,
        schema="twiggy",
    )
    op.drop_constraint(
        "fk_checkout_confirmations_cart_user_rest",
        "checkout_confirmations",
        schema="twiggy",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_checkout_confirmations_cart_user",
        "checkout_confirmations",
        "carts",
        ["cart_id", "user_id"],
        ["id", "user_id"],
        source_schema="twiggy",
        referent_schema="twiggy",
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_checkout_confirmations_restaurant",
        "checkout_confirmations",
        "restaurants",
        ["restaurant_id"],
        ["id"],
        source_schema="twiggy",
        referent_schema="twiggy",
        ondelete="RESTRICT",
    )
    op.add_column(
        "order_constraints",
        sa.Column("mandatory_restaurant_id", sa.String(length=32), nullable=True),
        schema="twiggy",
    )
    op.create_foreign_key(
        "fk_order_constraints_mandatory_restaurant_id_restaurants",
        "order_constraints",
        "restaurants",
        ["mandatory_restaurant_id"],
        ["id"],
        source_schema="twiggy",
        referent_schema="twiggy",
        ondelete="SET NULL",
    )
    op.create_table(
        "cart_idempotency_keys",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("operation", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_digest", sa.String(length=64), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=False),
        sa.Column("response_body", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f("ck_cart_idempotency_keys_expires_after_creation"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_cart_idempotency_keys_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cart_idempotency_keys")),
        sa.UniqueConstraint(
            "user_id",
            "operation",
            "idempotency_key",
            name="uq_cart_idempotency_user_op_key",
        ),
        schema="twiggy",
    )
    op.create_index(
        "ix_cart_idempotency_expires_at",
        "cart_idempotency_keys",
        ["expires_at"],
        unique=False,
        schema="twiggy",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_cart_idempotency_expires_at",
        table_name="cart_idempotency_keys",
        schema="twiggy",
    )
    op.drop_table("cart_idempotency_keys", schema="twiggy")
    op.drop_constraint(
        "fk_order_constraints_mandatory_restaurant_id_restaurants",
        "order_constraints",
        schema="twiggy",
        type_="foreignkey",
    )
    op.drop_column("order_constraints", "mandatory_restaurant_id", schema="twiggy")
    op.drop_constraint(
        "fk_checkout_confirmations_restaurant",
        "checkout_confirmations",
        schema="twiggy",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_checkout_confirmations_cart_user",
        "checkout_confirmations",
        schema="twiggy",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_checkout_confirmations_cart_user_rest",
        "checkout_confirmations",
        "carts",
        ["cart_id", "user_id", "restaurant_id"],
        ["id", "user_id", "restaurant_id"],
        source_schema="twiggy",
        referent_schema="twiggy",
        ondelete="RESTRICT",
    )
    op.alter_column(
        "carts",
        "restaurant_id",
        existing_type=sa.String(length=32),
        nullable=False,
        schema="twiggy",
    )
