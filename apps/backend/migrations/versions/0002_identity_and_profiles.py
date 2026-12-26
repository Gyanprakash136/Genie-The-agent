"""Create identity and profile tables

Revision ID: 0002_identity_and_profiles
Revises: 0001_schema_bootstrap
Create Date: 2026-12-25 13:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_identity_and_profiles"
down_revision: str | Sequence[str] | None = "0001_schema_bootstrap"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("supabase_user_id", sa.UUID(), nullable=True),
        sa.Column("account_type", sa.String(length=32), nullable=False),
        sa.Column(
            "account_status",
            sa.String(length=32),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column(
            "role", sa.String(length=32), server_default=sa.text("'CUSTOMER'"), nullable=False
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
            "(account_type = 'registered' AND supabase_user_id IS NOT NULL) OR (account_type = 'evaluation' AND supabase_user_id IS NULL)",
            name=op.f("ck_users_subject_matches_account_type"),
        ),
        sa.CheckConstraint(
            "account_status IN ('active', 'suspended', 'deleted')",
            name=op.f("ck_users_valid_account_status"),
        ),
        sa.CheckConstraint(
            "account_type != 'evaluation' OR role = 'CUSTOMER'",
            name=op.f("ck_users_eval_user_customer_only"),
        ),
        sa.CheckConstraint(
            "account_type IN ('registered', 'evaluation')", name=op.f("ck_users_valid_account_type")
        ),
        sa.CheckConstraint(
            "role IN ('CUSTOMER', 'RESTAURANT_OPERATOR', 'DELIVERY_PARTNER', 'ADMIN')",
            name=op.f("ck_users_valid_role"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("supabase_user_id", name=op.f("uq_users_supabase_user_id")),
        schema="twiggy",
    )
    op.create_table(
        "user_profiles",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("diet", sa.String(length=32), server_default=sa.text("'veg'"), nullable=False),
        sa.Column(
            "restricted_allergens",
            postgresql.ARRAY(sa.String(length=32)),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("default_budget_paise", sa.BigInteger(), nullable=True),
        sa.Column("city", sa.String(length=64), nullable=False),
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
            "diet IN ('veg', 'jain', 'eggetarian', 'nonveg')",
            name=op.f("ck_user_profiles_valid_diet"),
        ),
        sa.CheckConstraint(
            "restricted_allergens::text[] <@ ARRAY['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish']::text[]",
            name=op.f("ck_user_profiles_valid_restricted_allergens"),
        ),
        sa.CheckConstraint(
            "default_budget_paise IS NULL OR default_budget_paise >= 0",
            name=op.f("ck_user_profiles_non_negative_budget"),
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_user_profiles_positive_version")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_user_profiles_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_profiles")),
        schema="twiggy",
    )
    op.create_table(
        "addresses",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("label", sa.String(length=64), nullable=False),
        sa.Column("address_line_1", sa.String(length=255), nullable=False),
        sa.Column("address_line_2", sa.String(length=255), nullable=True),
        sa.Column("landmark", sa.String(length=128), nullable=True),
        sa.Column("city", sa.String(length=64), nullable=False),
        sa.Column("postal_code", sa.String(length=16), nullable=True),
        sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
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
            "latitude >= -90 AND latitude <= 90", name=op.f("ck_addresses_valid_latitude")
        ),
        sa.CheckConstraint(
            "longitude >= -180 AND longitude <= 180", name=op.f("ck_addresses_valid_longitude")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_addresses_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_addresses")),
        schema="twiggy",
    )
    op.create_index(
        "ix_addresses_user_city", "addresses", ["user_id", "city"], unique=False, schema="twiggy"
    )
    op.create_index(
        "uq_addresses_one_default_per_user",
        "addresses",
        ["user_id"],
        unique=True,
        schema="twiggy",
        postgresql_where=sa.text("is_default = true"),
    )
    op.create_table(
        "access_tokens",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("token_digest", sa.String(length=128), nullable=False),
        sa.Column("token_type", sa.String(length=32), nullable=False),
        sa.Column(
            "scopes",
            postgresql.ARRAY(sa.String(length=64)),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "token_type IN ('mcp_bearer', 'eval_bearer')",
            name=op.f("ck_access_tokens_valid_token_type"),
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_access_tokens_expires_after_creation")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["twiggy.users.id"],
            name=op.f("fk_access_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_access_tokens")),
        sa.UniqueConstraint("token_digest", name=op.f("uq_access_tokens_token_digest")),
        schema="twiggy",
    )
    op.create_index(
        "ix_access_tokens_active_expires",
        "access_tokens",
        ["expires_at"],
        unique=False,
        schema="twiggy",
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_index(
        "ix_access_tokens_user_id", "access_tokens", ["user_id"], unique=False, schema="twiggy"
    )


def downgrade() -> None:
    op.drop_index("ix_access_tokens_user_id", table_name="access_tokens", schema="twiggy")
    op.drop_index(
        "ix_access_tokens_active_expires",
        table_name="access_tokens",
        schema="twiggy",
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.drop_table("access_tokens", schema="twiggy")
    op.drop_index(
        "uq_addresses_one_default_per_user",
        table_name="addresses",
        schema="twiggy",
        postgresql_where=sa.text("is_default = true"),
    )
    op.drop_index("ix_addresses_user_city", table_name="addresses", schema="twiggy")
    op.drop_table("addresses", schema="twiggy")
    op.drop_table("user_profiles", schema="twiggy")
    op.drop_table("users", schema="twiggy")
