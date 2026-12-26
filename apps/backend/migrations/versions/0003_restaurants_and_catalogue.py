"""Create restaurant and dish catalogue tables

Revision ID: 0003_restaurants_and_catalogue
Revises: 0002_identity_and_profiles
Create Date: 2026-12-25 13:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_restaurants_and_catalogue"
down_revision: str | Sequence[str] | None = "0002_identity_and_profiles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "restaurants",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("city", sa.String(length=64), nullable=False),
        sa.Column("cuisine", sa.String(length=128), nullable=False),
        sa.Column("rating", sa.Numeric(precision=3, scale=2), nullable=False),
        sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("is_open", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("raw_description", sa.Text(), nullable=True),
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
            "latitude >= -90 AND latitude <= 90", name=op.f("ck_restaurants_valid_latitude")
        ),
        sa.CheckConstraint(
            "longitude >= -180 AND longitude <= 180", name=op.f("ck_restaurants_valid_longitude")
        ),
        sa.CheckConstraint("rating >= 0 AND rating <= 5", name=op.f("ck_restaurants_valid_rating")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_restaurants")),
        schema="twiggy",
    )
    op.create_index(
        "ix_restaurants_city_cuisine",
        "restaurants",
        ["city", "cuisine"],
        unique=False,
        schema="twiggy",
    )
    op.create_index(
        "ix_restaurants_city_open",
        "restaurants",
        ["city", "is_open"],
        unique=False,
        schema="twiggy",
    )
    op.create_table(
        "dishes",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("restaurant_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("dietary_category", sa.String(length=16), nullable=False),
        sa.Column(
            "is_jain_friendly", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("spice_level", sa.String(length=32), nullable=True),
        sa.Column("allergens", postgresql.ARRAY(sa.String(length=32)), nullable=True),
        sa.Column("price_paise", sa.BigInteger(), nullable=False),
        sa.Column("prep_time_minutes", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Numeric(precision=3, scale=2), nullable=False),
        sa.Column("is_available", sa.Boolean(), server_default=sa.text("true"), nullable=False),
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
            "NOT is_jain_friendly OR dietary_category = 'veg'",
            name=op.f("ck_dishes_jain_requires_veg"),
        ),
        sa.CheckConstraint(
            "allergens IS NULL OR allergens::text[] <@ ARRAY['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish']::text[]",
            name=op.f("ck_dishes_valid_allergens"),
        ),
        sa.CheckConstraint(
            "dietary_category IN ('veg', 'egg', 'nonveg')",
            name=op.f("ck_dishes_valid_dietary_category"),
        ),
        sa.CheckConstraint(
            "prep_time_minutes > 0 AND prep_time_minutes <= 240",
            name=op.f("ck_dishes_valid_prep_time"),
        ),
        sa.CheckConstraint("price_paise >= 0", name=op.f("ck_dishes_non_negative_price")),
        sa.CheckConstraint("rating >= 0 AND rating <= 5", name=op.f("ck_dishes_valid_rating")),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["twiggy.restaurants.id"],
            name=op.f("fk_dishes_restaurant_id_restaurants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dishes")),
        sa.UniqueConstraint("id", "restaurant_id", name="uq_dishes_id_restaurant"),
        schema="twiggy",
    )
    op.create_index(
        "ix_dishes_allergens_gin",
        "dishes",
        ["allergens"],
        unique=False,
        schema="twiggy",
        postgresql_using="gin",
    )
    op.create_index(
        "ix_dishes_diet_price",
        "dishes",
        ["dietary_category", "price_paise"],
        unique=False,
        schema="twiggy",
    )
    op.create_index(
        "ix_dishes_restaurant_available",
        "dishes",
        ["restaurant_id", "is_available"],
        unique=False,
        schema="twiggy",
    )


def downgrade() -> None:
    op.drop_index("ix_dishes_restaurant_available", table_name="dishes", schema="twiggy")
    op.drop_index("ix_dishes_diet_price", table_name="dishes", schema="twiggy")
    op.drop_index(
        "ix_dishes_allergens_gin", table_name="dishes", schema="twiggy", postgresql_using="gin"
    )
    op.drop_table("dishes", schema="twiggy")
    op.drop_index("ix_restaurants_city_open", table_name="restaurants", schema="twiggy")
    op.drop_index("ix_restaurants_city_cuisine", table_name="restaurants", schema="twiggy")
    op.drop_table("restaurants", schema="twiggy")
