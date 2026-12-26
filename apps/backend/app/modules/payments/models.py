"""Optional payment session, payment, webhook event, and refund ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.infrastructure.database.base import APP_SCHEMA, Base
from app.infrastructure.database.enums import (
    PaymentStatus,
    RefundStatus,
    WebhookProcessingStatus,
)
from app.infrastructure.database.mixins import CreatedAtMixin, TimestampMixin, sql_enum_values
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column


class PaymentSession(TimestampMixin, Base):
    """Hosted checkout session separate from core order lifecycle."""

    __tablename__ = "payment_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_session_id: Mapped[str] = mapped_column(String(128), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="INR",
        server_default=text("'INR'"),
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=PaymentStatus.CREATED.value,
        server_default=text(f"'{PaymentStatus.CREATED.value}'"),
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["order_id", "user_id"],
            [f"{APP_SCHEMA}.orders.id", f"{APP_SCHEMA}.orders.user_id"],
            ondelete="RESTRICT",
            name="fk_payment_sessions_order_user",
        ),
        UniqueConstraint(
            "provider",
            "provider_session_id",
            name="uq_payment_sessions_provider_ref",
        ),
        CheckConstraint("amount_paise >= 0", name="non_negative_amount"),
        CheckConstraint(
            f"status IN ({sql_enum_values(PaymentStatus)})",
            name="valid_status",
        ),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        Index("ix_payment_sessions_order_id", "order_id"),
    )


class Payment(TimestampMixin, Base):
    """Authoritative payment record verified via provider webhook."""

    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    payment_session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.payment_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_payment_id: Mapped[str] = mapped_column(String(128), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="INR",
        server_default=text("'INR'"),
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["order_id", "user_id"],
            [f"{APP_SCHEMA}.orders.id", f"{APP_SCHEMA}.orders.user_id"],
            ondelete="RESTRICT",
            name="fk_payments_order_user",
        ),
        UniqueConstraint(
            "provider",
            "provider_payment_id",
            name="uq_payments_provider_ref",
        ),
        CheckConstraint("amount_paise >= 0", name="non_negative_amount"),
        CheckConstraint(
            f"status IN ({sql_enum_values(PaymentStatus)})",
            name="valid_status",
        ),
        Index("ix_payments_order_id", "order_id"),
    )


class PaymentWebhookEvent(CreatedAtMixin, Base):
    """Deduplicated inbound payment provider webhook log."""

    __tablename__ = "payment_webhook_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    processing_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=WebhookProcessingStatus.RECEIVED.value,
        server_default=text(f"'{WebhookProcessingStatus.RECEIVED.value}'"),
    )
    payload_sanitized: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "provider",
            "provider_event_id",
            name="uq_payment_webhook_events_provider_event",
        ),
        CheckConstraint(
            f"processing_status IN ({sql_enum_values(WebhookProcessingStatus)})",
            name="valid_processing_status",
        ),
    )


class Refund(TimestampMixin, Base):
    """Refund record linked to a payment and order."""

    __tablename__ = "refunds"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.payments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.orders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_refund_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=RefundStatus.REQUESTED.value,
        server_default=text(f"'{RefundStatus.REQUESTED.value}'"),
    )
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "provider",
            "provider_refund_id",
            name="uq_refunds_provider_ref",
        ),
        CheckConstraint("amount_paise > 0", name="positive_amount"),
        CheckConstraint(
            f"status IN ({sql_enum_values(RefundStatus)})",
            name="valid_status",
        ),
        Index("ix_refunds_order_id", "order_id"),
    )
