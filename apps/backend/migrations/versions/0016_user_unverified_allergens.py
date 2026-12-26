"""Add durable unverified_allergens to user_profiles.

Revision ID: 0016_user_unverified_allergens
Revises: 0015_conversation_agent_state
Create Date: 2026-12-26 20:45:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from app.infrastructure.database.base import APP_SCHEMA
from sqlalchemy.dialects import postgresql

revision: str = "0016_user_unverified_allergens"
down_revision: str = "0015_conversation_agent_state"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    op.add_column(
        "user_profiles",
        sa.Column(
            "unverified_allergens",
            postgresql.ARRAY(sa.String(length=64)),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        schema=APP_SCHEMA,
    )
    op.create_check_constraint(
        "bounded_unverified_allergens",
        "user_profiles",
        "cardinality(unverified_allergens) <= 32",
        schema=APP_SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint(
        "bounded_unverified_allergens",
        "user_profiles",
        schema=APP_SCHEMA,
        type_="check",
    )
    op.drop_column("user_profiles", "unverified_allergens", schema=APP_SCHEMA)
