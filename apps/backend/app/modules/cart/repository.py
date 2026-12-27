"""PostgreSQL repository for carts, cart items, constraints, and idempotency."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from app.infrastructure.database.enums import ApprovalStage, CartStatus
from app.modules.cart.models import Cart, CartIdempotencyRecord, CartItem, OrderConstraint
from app.modules.catalogue.models import Dish, Restaurant
from app.modules.checkout.models import CheckoutConfirmation
from app.modules.identity.models import User
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class CartItemWithCatalogue:
    item: CartItem
    dish_name: str
    dish_dietary_category: str
    dish_is_jain_friendly: bool
    dish_allergens: list[str] | None
    current_price_paise: int
    dish_prep_minutes: int
    dish_is_available: bool
    restaurant_name: str
    restaurant_city: str
    restaurant_is_open: bool
    restaurant_lat: float
    restaurant_lng: float


@dataclass(frozen=True, slots=True)
class DishWithRestaurant:
    dish_id: str
    dish_name: str
    restaurant_id: str
    restaurant_name: str
    restaurant_city: str
    restaurant_is_open: bool
    restaurant_lat: float
    restaurant_lng: float
    dietary_category: str
    is_jain_friendly: bool
    allergens: list[str] | None
    price_paise: int
    prep_time_minutes: int
    is_available: bool


class CartRepository:
    """Data-access layer for carts and constraints. Never commits transactions directly."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def lock_user_row(self, user_id: uuid.UUID) -> None:
        """Acquire a deterministic per-user lock before cart/constraint mutations."""
        await self._session.execute(select(User.id).where(User.id == user_id).with_for_update())

    async def get_active_cart(
        self,
        user_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Cart | None:
        stmt = select(Cart).where(
            Cart.user_id == user_id,
            Cart.status == CartStatus.ACTIVE.value,
        )
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_or_create_active_cart(
        self,
        user_id: uuid.UUID,
        *,
        for_update: bool = True,
    ) -> Cart:
        """Safely create or retrieve the user's single active cart."""
        insert_stmt = (
            pg_insert(Cart)
            .values(
                id=uuid.uuid4(),
                user_id=user_id,
                restaurant_id=None,
                status=CartStatus.ACTIVE.value,
                version=1,
            )
            .on_conflict_do_nothing(
                index_elements=["user_id"],
                index_where=text("status = 'active'"),
            )
        )
        await self._session.execute(insert_stmt)
        cart = await self.get_active_cart(user_id, for_update=for_update)
        if cart is None:
            raise RuntimeError("Failed to resolve active cart after upsert.")
        return cart

    async def get_order_constraint(
        self,
        *,
        user_id: uuid.UUID,
        cart_id: uuid.UUID,
        for_update: bool = False,
    ) -> OrderConstraint | None:
        stmt = select(OrderConstraint).where(
            OrderConstraint.user_id == user_id,
            OrderConstraint.cart_id == cart_id,
        )
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_or_create_order_constraint(
        self,
        *,
        user_id: uuid.UUID,
        cart_id: uuid.UUID,
        for_update: bool = True,
    ) -> OrderConstraint:
        insert_stmt = (
            pg_insert(OrderConstraint)
            .values(
                id=uuid.uuid4(),
                user_id=user_id,
                cart_id=cart_id,
                additional_allergens=[],
                cuisine_preferences=[],
                version=1,
            )
            .on_conflict_do_nothing(index_elements=["user_id", "cart_id"])
        )
        await self._session.execute(insert_stmt)
        constraint = await self.get_order_constraint(
            user_id=user_id,
            cart_id=cart_id,
            for_update=for_update,
        )
        if constraint is None:
            raise RuntimeError("Failed to resolve order constraint after upsert.")
        return constraint

    async def get_restaurant_header(
        self,
        restaurant_id: str,
    ) -> tuple[str, bool, float, float] | None:
        stmt = select(
            Restaurant.name,
            Restaurant.is_open,
            Restaurant.latitude,
            Restaurant.longitude,
        ).where(Restaurant.id == restaurant_id)
        row = (await self._session.execute(stmt)).first()
        if row is None:
            return None
        return (row.name, bool(row.is_open), float(row.latitude), float(row.longitude))

    async def get_dish_with_restaurant(self, dish_id: str) -> DishWithRestaurant | None:
        stmt = (
            select(
                Dish.id.label("dish_id"),
                Dish.name.label("dish_name"),
                Dish.restaurant_id,
                Restaurant.name.label("restaurant_name"),
                Restaurant.city.label("restaurant_city"),
                Restaurant.is_open.label("restaurant_is_open"),
                Restaurant.latitude.label("restaurant_lat"),
                Restaurant.longitude.label("restaurant_lng"),
                Dish.dietary_category,
                Dish.is_jain_friendly,
                Dish.allergens,
                Dish.price_paise,
                Dish.prep_time_minutes,
                Dish.is_available,
            )
            .join(Restaurant, Restaurant.id == Dish.restaurant_id)
            .where(Dish.id == dish_id)
        )
        row = (await self._session.execute(stmt)).first()
        if row is None:
            return None
        return DishWithRestaurant(
            dish_id=row.dish_id,
            dish_name=row.dish_name,
            restaurant_id=row.restaurant_id,
            restaurant_name=row.restaurant_name,
            restaurant_city=row.restaurant_city,
            restaurant_is_open=bool(row.restaurant_is_open),
            restaurant_lat=float(row.restaurant_lat),
            restaurant_lng=float(row.restaurant_lng),
            dietary_category=row.dietary_category,
            is_jain_friendly=bool(row.is_jain_friendly),
            allergens=list(row.allergens) if row.allergens is not None else None,
            price_paise=int(row.price_paise),
            prep_time_minutes=int(row.prep_time_minutes),
            is_available=bool(row.is_available),
        )

    async def get_cart_items_with_catalogue(
        self,
        cart_id: uuid.UUID,
    ) -> list[CartItemWithCatalogue]:
        stmt = (
            select(
                CartItem,
                Dish.name.label("dish_name"),
                Dish.dietary_category.label("dish_dietary_category"),
                Dish.is_jain_friendly.label("dish_is_jain_friendly"),
                Dish.allergens.label("dish_allergens"),
                Dish.price_paise.label("current_price_paise"),
                Dish.prep_time_minutes.label("dish_prep_minutes"),
                Dish.is_available.label("dish_is_available"),
                Restaurant.name.label("restaurant_name"),
                Restaurant.city.label("restaurant_city"),
                Restaurant.is_open.label("restaurant_is_open"),
                Restaurant.latitude.label("restaurant_lat"),
                Restaurant.longitude.label("restaurant_lng"),
            )
            .join(Dish, Dish.id == CartItem.dish_id)
            .join(Restaurant, Restaurant.id == CartItem.restaurant_id)
            .where(CartItem.cart_id == cart_id)
            .order_by(CartItem.created_at.asc(), CartItem.id.asc())
        )
        rows = (await self._session.execute(stmt)).all()
        return [
            CartItemWithCatalogue(
                item=r[0],
                dish_name=r.dish_name,
                dish_dietary_category=r.dish_dietary_category,
                dish_is_jain_friendly=bool(r.dish_is_jain_friendly),
                dish_allergens=list(r.dish_allergens) if r.dish_allergens is not None else None,
                current_price_paise=int(r.current_price_paise),
                dish_prep_minutes=int(r.dish_prep_minutes),
                dish_is_available=bool(r.dish_is_available),
                restaurant_name=r.restaurant_name,
                restaurant_city=r.restaurant_city,
                restaurant_is_open=bool(r.restaurant_is_open),
                restaurant_lat=float(r.restaurant_lat),
                restaurant_lng=float(r.restaurant_lng),
            )
            for r in rows
        ]

    async def find_cart_item(
        self,
        *,
        cart_id: uuid.UUID,
        item_or_dish_id: str,
        for_update: bool = True,
    ) -> CartItem | None:
        try:
            item_uuid = uuid.UUID(item_or_dish_id)
            stmt = select(CartItem).where(CartItem.cart_id == cart_id, CartItem.id == item_uuid)
        except ValueError:
            stmt = select(CartItem).where(
                CartItem.cart_id == cart_id,
                CartItem.dish_id == item_or_dish_id,
            )
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def invalidate_pending_confirmations(
        self,
        *,
        user_id: uuid.UUID,
        now: datetime,
    ) -> int:
        stmt = (
            update(CheckoutConfirmation)
            .where(
                CheckoutConfirmation.user_id == user_id,
                CheckoutConfirmation.consumed_at.is_(None),
                CheckoutConfirmation.invalidated_at.is_(None),
                CheckoutConfirmation.approval_stage.in_(
                    [
                        ApprovalStage.INITIAL_PENDING.value,
                        ApprovalStage.FIRST_APPROVED.value,
                        ApprovalStage.SECOND_APPROVAL_REQUIRED.value,
                        ApprovalStage.SECOND_APPROVED.value,
                    ]
                ),
            )
            .values(
                approval_stage=ApprovalStage.INVALIDATED.value,
                invalidated_at=now,
            )
        )
        res = await self._session.execute(stmt)
        return int(res.rowcount or 0)  # type: ignore[attr-defined]

    async def get_idempotency_record(
        self,
        *,
        user_id: uuid.UUID,
        operation: str,
        idempotency_key: str,
    ) -> CartIdempotencyRecord | None:
        stmt = select(CartIdempotencyRecord).where(
            CartIdempotencyRecord.user_id == user_id,
            CartIdempotencyRecord.operation == operation,
            CartIdempotencyRecord.idempotency_key == idempotency_key,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def save_idempotency_record(
        self,
        *,
        user_id: uuid.UUID,
        operation: str,
        idempotency_key: str,
        request_digest: str,
        response_status: int,
        response_body: dict[str, object],
        expires_at: datetime,
    ) -> None:
        record = CartIdempotencyRecord(
            id=uuid.uuid4(),
            user_id=user_id,
            operation=operation,
            idempotency_key=idempotency_key,
            request_digest=request_digest,
            response_status=response_status,
            response_body=response_body,
            expires_at=expires_at,
        )
        self._session.add(record)
        await self._session.flush()
