"""Add open_hours, price_band to restaurants and integer spice_level to dishes

Revision ID: 0012_catalogue_dataset_fields
Revises: 0011_access_token_label
Create Date: 2026-12-25 14:48:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_catalogue_dataset_fields"
down_revision: str | Sequence[str] | None = "0011_access_token_label"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "restaurants",
        sa.Column("open_hours", sa.String(length=64), nullable=False, server_default="00:00-23:59"),
        schema="twiggy",
    )
    op.alter_column("restaurants", "open_hours", server_default=None, schema="twiggy")

    op.add_column(
        "restaurants",
        sa.Column("price_band", sa.Integer(), nullable=False, server_default="2"),
        schema="twiggy",
    )
    op.alter_column("restaurants", "price_band", server_default=None, schema="twiggy")

    op.create_check_constraint(
        "ck_restaurants_valid_price_band",
        "restaurants",
        "price_band >= 1 AND price_band <= 4",
        schema="twiggy",
    )

    op.alter_column(
        "dishes",
        "spice_level",
        existing_type=sa.String(length=32),
        type_=sa.Integer(),
        postgresql_using="NULLIF(spice_level, '')::integer",
        schema="twiggy",
    )
    op.create_check_constraint(
        "ck_dishes_valid_spice_level",
        "dishes",
        "spice_level IS NULL OR (spice_level >= 0 AND spice_level <= 5)",
        schema="twiggy",
    )


def downgrade() -> None:
    op.drop_constraint("ck_dishes_valid_spice_level", "dishes", schema="twiggy", type_="check")
    op.alter_column(
        "dishes",
        "spice_level",
        existing_type=sa.Integer(),
        type_=sa.String(length=32),
        postgresql_using="spice_level::varchar(32)",
        schema="twiggy",
    )
    op.drop_constraint(
        "ck_restaurants_valid_price_band",
        "restaurants",
        schema="twiggy",
        type_="check",
    )
    op.drop_column("restaurants", "price_band", schema="twiggy")
    op.drop_column("restaurants", "open_hours", schema="twiggy")
