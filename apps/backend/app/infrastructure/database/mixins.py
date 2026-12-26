"""Reusable SQLAlchemy ORM column mixins and SQL check helpers."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, func
from sqlalchemy.orm import Mapped, mapped_column


def sql_enum_values(enum_cls: type[StrEnum]) -> str:
    """Format a StrEnum's values as a SQL IN-list literal for CHECK constraints."""
    return ", ".join(f"'{member.value}'" for member in enum_cls)


class CreatedAtMixin:
    """Append-only creation timestamp mixin."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class TimestampMixin(CreatedAtMixin):
    """Mutable entity timestamp mixin with creation and modification times."""

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
