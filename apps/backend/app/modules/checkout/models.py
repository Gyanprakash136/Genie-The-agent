"""Checkout confirmation, authorization challenge, and approval event ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.infrastructure.database.base import APP_SCHEMA, Base
from app.infrastructure.database.enums import ApprovalDecision, ApprovalStage, ChallengeStatus
from app.infrastructure.database.mixins import CreatedAtMixin, sql_enum_values
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column


class CheckoutConfirmation(CreatedAtMixin, Base):
    """Version-bound checkout confirmation snapshot with digest and expiration."""

    __tablename__ = "checkout_confirmations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    confirmation_digest: Mapped[str] = mapped_column(
        String(128),
        unique=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    cart_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    restaurant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    cart_version: Mapped[int] = mapped_column(Integer, nullable=False)
    profile_version: Mapped[int] = mapped_column(Integer, nullable=False)
    constraint_version: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_snapshot: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    items_snapshot: Mapped[list[dict[str, object]]] = mapped_column(JSONB, nullable=False)
    total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    approval_stage: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=ApprovalStage.INITIAL_PENDING.value,
        server_default=text(f"'{ApprovalStage.INITIAL_PENDING.value}'"),
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["cart_id", "user_id"],
            [
                f"{APP_SCHEMA}.carts.id",
                f"{APP_SCHEMA}.carts.user_id",
            ],
            ondelete="RESTRICT",
            name="fk_checkout_confirmations_cart_user",
        ),
        ForeignKeyConstraint(
            ["restaurant_id"],
            [f"{APP_SCHEMA}.restaurants.id"],
            ondelete="RESTRICT",
            name="fk_checkout_confirmations_restaurant",
        ),
        UniqueConstraint("id", "user_id", name="uq_checkout_confirmations_id_user"),
        UniqueConstraint(
            "id",
            "user_id",
            "restaurant_id",
            name="uq_checkout_confirmations_id_user_rest",
        ),
        CheckConstraint("cart_version >= 1", name="positive_cart_version"),
        CheckConstraint("profile_version >= 1", name="positive_profile_version"),
        CheckConstraint("constraint_version >= 1", name="positive_constraint_version"),
        CheckConstraint("total_paise >= 0", name="non_negative_total"),
        CheckConstraint(
            f"approval_stage IN ({sql_enum_values(ApprovalStage)})",
            name="valid_approval_stage",
        ),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        CheckConstraint(
            "consumed_at IS NULL OR invalidated_at IS NULL",
            name="not_both_consumed_and_invalidated",
        ),
        Index("ix_checkout_confirmations_cart_id", "cart_id"),
        Index("ix_checkout_confirmations_expires_at", "expires_at"),
    )


class AuthorizationChallenge(CreatedAtMixin, Base):
    """Second-factor approval challenge for high-value orders (> INR 2000)."""

    __tablename__ = "authorization_challenges"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    confirmation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    challenge_purpose: Mapped[str] = mapped_column(String(64), nullable=False)
    approval_stage: Mapped[str] = mapped_column(String(32), nullable=False)
    challenge_digest: Mapped[str | None] = mapped_column(
        String(128),
        unique=True,
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=ChallengeStatus.PENDING.value,
        server_default=text(f"'{ChallengeStatus.PENDING.value}'"),
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["confirmation_id", "user_id"],
            [
                f"{APP_SCHEMA}.checkout_confirmations.id",
                f"{APP_SCHEMA}.checkout_confirmations.user_id",
            ],
            ondelete="CASCADE",
            name="fk_auth_challenges_confirmation_user",
        ),
        CheckConstraint(
            f"status IN ({sql_enum_values(ChallengeStatus)})",
            name="valid_status",
        ),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        Index("ix_auth_challenges_confirmation_status", "confirmation_id", "status"),
    )


class ApprovalEvent(CreatedAtMixin, Base):
    """Append-only audit trail of checkout approval and challenge decisions."""

    __tablename__ = "approval_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    confirmation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.checkout_confirmations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    challenge_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.authorization_challenges.id", ondelete="RESTRICT"),
        nullable=True,
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    approval_source: Mapped[str] = mapped_column(String(32), nullable=False)
    approval_stage: Mapped[str] = mapped_column(String(32), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)

    __table_args__ = (
        CheckConstraint(
            f"decision IN ({sql_enum_values(ApprovalDecision)})",
            name="valid_decision",
        ),
        Index("ix_approval_events_confirmation_created", "confirmation_id", "created_at"),
    )
