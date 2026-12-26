"""Bootstrap private twiggy schema

Revision ID: 0001_schema_bootstrap
Revises: None
Create Date: 2026-12-25 13:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0001_schema_bootstrap"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS twiggy")


def downgrade() -> None:
    # Schema drop omitted intentionally to preserve version table safety
    pass
