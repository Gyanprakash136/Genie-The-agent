"""Create checkout confirmations, authorization challenges, and approval events

Revision ID: 0005_checkout_and_approvals
Revises: 0004_memberships_and_cart
Create Date: 2026-12-25 13:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_checkout_and_approvals"
down_revision: str | Sequence[str] | None = "0004_memberships_and_cart"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "checkout_confirmations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("confirmation_digest", sa.String(length=128), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("cart_id", sa.UUID(), nullable=False),
        sa.Column("restaurant_id", sa.String(length=32), nullable=False),
        sa.Column("cart_version", sa.Integer(), nullable=False),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.Column("constraint_version", sa.Integer(), nullable=False),
        sa.Column("delivery_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("items_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column(
            "approval_stage",
            sa.String(length=32),
            server_default=sa.text("'initial_pending'"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "approval_stage IN ('initial_pending', 'first_approved', 'second_approval_required', 'second_approved', 'consumed', 'invalidated', 'expired')",
            name=op.f("ck_checkout_confirmations_valid_approval_stage"),
        ),
        sa.CheckConstraint(
            "cart_version >= 1", name=op.f("ck_checkout_confirmations_positive_cart_version")
        ),
        sa.CheckConstraint(
            "constraint_version >= 1",
            name=op.f("ck_checkout_confirmations_positive_constraint_version"),
        ),
        sa.CheckConstraint(
            "consumed_at IS NULL OR invalidated_at IS NULL",
            name=op.f("ck_checkout_confirmations_not_both_consumed_and_invalidated"),
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_checkout_confirmations_expires_after_creation")
        ),
        sa.CheckConstraint(
            "profile_version >= 1", name=op.f("ck_checkout_confirmations_positive_profile_version")
        ),
        sa.CheckConstraint(
            "total_paise >= 0", name=op.f("ck_checkout_confirmations_non_negative_total")
        ),
        sa.ForeignKeyConstraint(
            ["cart_id", "user_id", "restaurant_id"],
            ["twiggy.carts.id", "twiggy.carts.user_id", "twiggy.carts.restaurant_id"],
            name="fk_checkout_confirmations_cart_user_rest",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_checkout_confirmations")),
        sa.UniqueConstraint(
            "confirmation_digest", name=op.f("uq_checkout_confirmations_confirmation_digest")
        ),
        sa.UniqueConstraint(
            "id", "user_id", "restaurant_id", name="uq_checkout_confirmations_id_user_rest"
        ),
        sa.UniqueConstraint("id", "user_id", name="uq_checkout_confirmations_id_user"),
        schema="twiggy",
    )
    op.create_index(
        "ix_checkout_confirmations_cart_id",
        "checkout_confirmations",
        ["cart_id"],
        unique=False,
        schema="twiggy",
    )
    op.create_index(
        "ix_checkout_confirmations_expires_at",
        "checkout_confirmations",
        ["expires_at"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "authorization_challenges",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("confirmation_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("challenge_purpose", sa.String(length=64), nullable=False),
        sa.Column("approval_stage", sa.String(length=32), nullable=False),
        sa.Column("challenge_digest", sa.String(length=128), nullable=True),
        sa.Column(
            "status", sa.String(length=32), server_default=sa.text("'pending'"), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired', 'invalidated')",
            name=op.f("ck_authorization_challenges_valid_status"),
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f("ck_authorization_challenges_expires_after_creation"),
        ),
        sa.ForeignKeyConstraint(
            ["confirmation_id", "user_id"],
            ["twiggy.checkout_confirmations.id", "twiggy.checkout_confirmations.user_id"],
            name="fk_auth_challenges_confirmation_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_authorization_challenges")),
        sa.UniqueConstraint(
            "challenge_digest", name=op.f("uq_authorization_challenges_challenge_digest")
        ),
        schema="twiggy",
    )
    op.create_index(
        "ix_auth_challenges_confirmation_status",
        "authorization_challenges",
        ["confirmation_id", "status"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "approval_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("confirmation_id", sa.UUID(), nullable=False),
        sa.Column("challenge_id", sa.UUID(), nullable=True),
        sa.Column("actor_user_id", sa.UUID(), nullable=False),
        sa.Column("approval_source", sa.String(length=32), nullable=False),
        sa.Column("approval_stage", sa.String(length=32), nullable=False),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "decision IN ('approved', 'rejected', 'invalidated', 'expired')",
            name=op.f("ck_approval_events_valid_decision"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_approval_events_actor_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["challenge_id"],
            ["twiggy.authorization_challenges.id"],
            name=op.f("fk_approval_events_challenge_id_authorization_challenges"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["confirmation_id"],
            ["twiggy.checkout_confirmations.id"],
            name=op.f("fk_approval_events_confirmation_id_checkout_confirmations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approval_events")),
        schema="twiggy",
    )
    op.create_index(
        "ix_approval_events_confirmation_created",
        "approval_events",
        ["confirmation_id", "created_at"],
        unique=False,
        schema="twiggy",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_approval_events_confirmation_created", table_name="approval_events", schema="twiggy"
    )
    op.drop_table("approval_events", schema="twiggy")
    op.drop_index(
        "ix_auth_challenges_confirmation_status",
        table_name="authorization_challenges",
        schema="twiggy",
    )
    op.drop_table("authorization_challenges", schema="twiggy")
    op.drop_index(
        "ix_checkout_confirmations_expires_at", table_name="checkout_confirmations", schema="twiggy"
    )
    op.drop_index(
        "ix_checkout_confirmations_cart_id", table_name="checkout_confirmations", schema="twiggy"
    )
    op.drop_table("checkout_confirmations", schema="twiggy")
