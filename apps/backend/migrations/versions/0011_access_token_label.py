"""Add optional label column to access_tokens

Revision ID: 0011_access_token_label
Revises: 0010_outbox_notifications
Create Date: 2026-12-25 14:15:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_access_token_label"
down_revision: str | Sequence[str] | None = "0010_outbox_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "access_tokens",
        sa.Column("label", sa.String(length=100), nullable=True),
        schema="twiggy",
    )


def downgrade() -> None:
    op.drop_column("access_tokens", "label", schema="twiggy")
