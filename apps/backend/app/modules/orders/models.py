"""Order, immutable order item snapshot, and append-only status event ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.infrastructure.database.base import APP_SCHEMA, Base
from app.infrastructure.database.enums import CANONICAL_ALLERGENS, DishDietaryCategory, OrderStatus
from app.infrastructure.database.mixins import CreatedAtMixin, TimestampMixin, sql_enum_values
from sqlalchemy import (
    BigInteger,
    Boolean,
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
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

_ALLERGEN_ARRAY_SQL = "ARRAY[" + ", ".join(f"'{a}'" for a in CANONICAL_ALLERGENS) + "]::text[]"


class Order(TimestampMixin, Base):
    """Customer order bound 1:1 to a checked-out cart and consumed confirmation."""

    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    order_number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    restaurant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    cart_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True, nullable=False)
    checkout_confirmation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        unique=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=OrderStatus.PLACED.value,
        server_default=text(f"'{OrderStatus.PLACED.value}'"),
    )
    subtotal_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    delivery_fee_paise: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    delivery_snapshot: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    estimated_eta_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    next_transition_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    cancellation_reason: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    items: Mapped[list[OrderItem]] = relationship(back_populates="order", lazy="raise")

    __table_args__ = (
        ForeignKeyConstraint(
            ["checkout_confirmation_id", "user_id", "restaurant_id"],
            [
                f"{APP_SCHEMA}.checkout_confirmations.id",
                f"{APP_SCHEMA}.checkout_confirmations.user_id",
                f"{APP_SCHEMA}.checkout_confirmations.restaurant_id",
            ],
            ondelete="RESTRICT",
            name="fk_orders_confirmation_user_rest",
        ),
        ForeignKeyConstraint(
            ["cart_id", "user_id", "restaurant_id"],
            [
                f"{APP_SCHEMA}.carts.id",
                f"{APP_SCHEMA}.carts.user_id",
                f"{APP_SCHEMA}.carts.restaurant_id",
            ],
            ondelete="RESTRICT",
            name="fk_orders_cart_user_rest",
        ),
        UniqueConstraint("id", "user_id", name="uq_orders_id_user"),
        UniqueConstraint("id", "restaurant_id", name="uq_orders_id_restaurant"),
        UniqueConstraint("id", "user_id", "restaurant_id", name="uq_orders_id_user_rest"),
        CheckConstraint(
            f"status IN ({sql_enum_values(OrderStatus)})",
            name="valid_status",
        ),
        CheckConstraint("subtotal_paise >= 0", name="non_negative_subtotal"),
        CheckConstraint("delivery_fee_paise >= 0", name="non_negative_delivery_fee"),
        CheckConstraint("total_paise >= 0", name="non_negative_total"),
        CheckConstraint(
            "total_paise = subtotal_paise + delivery_fee_paise",
            name="total_equals_subtotal_plus_fee",
        ),
        CheckConstraint(
            "estimated_eta_minutes > 0 AND estimated_eta_minutes <= 360",
            name="valid_eta",
        ),
        Index("ix_orders_user_created", "user_id", "created_at"),
        Index(
            "ix_orders_status_next_transition",
            "status",
            "next_transition_at",
            postgresql_where=text("next_transition_at IS NOT NULL"),
        ),
    )


class OrderItem(CreatedAtMixin, Base):
    """Immutable historical snapshot of an ordered dish at checkout time."""

    __tablename__ = "order_items"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.orders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    dish_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey(f"{APP_SCHEMA}.dishes.id", ondelete="RESTRICT"),
        nullable=False,
    )
    dish_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    dietary_category_snapshot: Mapped[str] = mapped_column(String(16), nullable=False)
    is_jain_friendly_snapshot: Mapped[bool] = mapped_column(Boolean, nullable=False)
    allergens_snapshot: Mapped[list[str] | None] = mapped_column(
        ARRAY(String(32)),
        nullable=True,
    )
    unit_price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)

    order: Mapped[Order] = relationship(back_populates="items", lazy="raise")

    __table_args__ = (
        CheckConstraint(
            f"dietary_category_snapshot IN ({sql_enum_values(DishDietaryCategory)})",
            name="valid_dietary_snapshot",
        ),
        CheckConstraint(
            f"allergens_snapshot IS NULL OR allergens_snapshot::text[] <@ {_ALLERGEN_ARRAY_SQL}",
            name="valid_allergens_snapshot",
        ),
        CheckConstraint("unit_price_paise >= 0", name="non_negative_unit_price"),
        CheckConstraint("quantity >= 1", name="positive_quantity"),
        CheckConstraint(
            "line_total_paise = unit_price_paise * quantity",
            name="consistent_line_total",
        ),
        Index("ix_order_items_order_id", "order_id"),
    )


class OrderStatusEvent(CreatedAtMixin, Base):
    """Append-only order lifecycle transition log."""

    __tablename__ = "order_status_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.orders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    previous_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    sequence_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    event_source: Mapped[str] = mapped_column(String(32), nullable=False)
    metadata_json: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)

    __table_args__ = (
        UniqueConstraint("order_id", "sequence_number", name="uq_order_status_events_order_seq"),
        CheckConstraint("sequence_number >= 1", name="positive_sequence_number"),
        CheckConstraint(
            f"previous_status IS NULL OR previous_status IN ({sql_enum_values(OrderStatus)})",
            name="valid_previous_status",
        ),
        CheckConstraint(
            f"new_status IN ({sql_enum_values(OrderStatus)})",
            name="valid_new_status",
        ),
        Index("ix_order_status_events_order_created", "order_id", "created_at"),
    )
