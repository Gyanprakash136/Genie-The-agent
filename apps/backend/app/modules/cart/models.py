"""Cart, cart items, and conversational order constraint ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.infrastructure.database.base import APP_SCHEMA, Base
from app.infrastructure.database.enums import (
    CANONICAL_ALLERGENS,
    CartStatus,
    DietType,
    PriceComparison,
)
from app.infrastructure.database.mixins import CreatedAtMixin, TimestampMixin, sql_enum_values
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
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

_ALLERGEN_ARRAY_SQL = "ARRAY[" + ", ".join(f"'{a}'" for a in CANONICAL_ALLERGENS) + "]::text[]"


class Cart(TimestampMixin, Base):
    """Customer shopping cart bound to at most one restaurant and one active cart per user."""

    __tablename__ = "carts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    restaurant_id: Mapped[str | None] = mapped_column(
        String(32),
        ForeignKey(f"{APP_SCHEMA}.restaurants.id", ondelete="RESTRICT"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=CartStatus.ACTIVE.value,
        server_default=text(f"'{CartStatus.ACTIVE.value}'"),
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )

    items: Mapped[list[CartItem]] = relationship(
        back_populates="cart",
        lazy="raise",
        overlaps="cart",
    )

    __table_args__ = (
        UniqueConstraint("id", "restaurant_id", name="uq_carts_id_restaurant"),
        UniqueConstraint("id", "user_id", name="uq_carts_id_user"),
        UniqueConstraint("id", "user_id", "restaurant_id", name="uq_carts_id_user_restaurant"),
        CheckConstraint(
            f"status IN ({sql_enum_values(CartStatus)})",
            name="valid_status",
        ),
        CheckConstraint("version >= 1", name="positive_version"),
        Index(
            "uq_carts_one_active_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index("ix_carts_user_status", "user_id", "status"),
    )


class CartItem(TimestampMixin, Base):
    """Cart line item with composite FKs enforcing single-restaurant consistency."""

    __tablename__ = "cart_items"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    cart_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    restaurant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    dish_id: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)

    cart: Mapped[Cart] = relationship(
        back_populates="items",
        lazy="raise",
        overlaps="items",
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["cart_id", "restaurant_id"],
            [f"{APP_SCHEMA}.carts.id", f"{APP_SCHEMA}.carts.restaurant_id"],
            ondelete="CASCADE",
            name="fk_cart_items_cart_restaurant",
        ),
        ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            [f"{APP_SCHEMA}.dishes.id", f"{APP_SCHEMA}.dishes.restaurant_id"],
            ondelete="RESTRICT",
            name="fk_cart_items_dish_restaurant",
        ),
        UniqueConstraint("cart_id", "dish_id", name="uq_cart_items_cart_dish"),
        CheckConstraint("quantity >= 1 AND quantity <= 50", name="valid_quantity"),
        CheckConstraint("unit_price_paise >= 0", name="non_negative_unit_price"),
        Index("ix_cart_items_cart_id", "cart_id"),
    )


class OrderConstraint(TimestampMixin, Base):
    """Structured safety and preference constraints bound to a user/cart."""

    __tablename__ = "order_constraints"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    cart_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    required_diet: Mapped[str | None] = mapped_column(String(32), nullable=True)
    additional_allergens: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)),
        nullable=False,
        default=list,
        server_default=text("'{}'::text[]"),
    )
    max_budget_paise: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    price_comparison: Mapped[str | None] = mapped_column(String(8), nullable=True)
    max_eta_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mandatory_restaurant_id: Mapped[str | None] = mapped_column(
        String(32),
        ForeignKey(f"{APP_SCHEMA}.restaurants.id", ondelete="SET NULL"),
        nullable=True,
    )
    spice_preference: Mapped[str | None] = mapped_column(String(32), nullable=True)
    cuisine_preferences: Mapped[list[str]] = mapped_column(
        ARRAY(String(64)),
        nullable=False,
        default=list,
        server_default=text("'{}'::text[]"),
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["cart_id", "user_id"],
            [f"{APP_SCHEMA}.carts.id", f"{APP_SCHEMA}.carts.user_id"],
            ondelete="SET NULL",
            name="fk_order_constraints_cart_user",
        ),
        UniqueConstraint("user_id", "cart_id", name="uq_order_constraints_user_cart"),
        CheckConstraint(
            f"required_diet IS NULL OR required_diet IN ({sql_enum_values(DietType)})",
            name="valid_required_diet",
        ),
        CheckConstraint(
            f"additional_allergens::text[] <@ {_ALLERGEN_ARRAY_SQL}",
            name="valid_additional_allergens",
        ),
        CheckConstraint(
            "max_budget_paise IS NULL OR max_budget_paise >= 0",
            name="non_negative_max_budget",
        ),
        CheckConstraint(
            f"price_comparison IS NULL OR price_comparison IN ({sql_enum_values(PriceComparison)})",
            name="valid_price_comparison",
        ),
        CheckConstraint(
            "max_eta_minutes IS NULL OR (max_eta_minutes > 0 AND max_eta_minutes <= 240)",
            name="valid_max_eta",
        ),
        CheckConstraint("version >= 1", name="positive_version"),
    )


class CartIdempotencyRecord(CreatedAtMixin, Base):
    """Durable idempotency record for mutating cart and constraint operations."""

    __tablename__ = "cart_idempotency_keys"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{APP_SCHEMA}.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "operation",
            "idempotency_key",
            name="uq_cart_idempotency_user_op_key",
        ),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        Index("ix_cart_idempotency_expires_at", "expires_at"),
    )
