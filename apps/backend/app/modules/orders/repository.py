"""PostgreSQL repository for orders, lifecycle transitions, outbox, and notifications."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.infrastructure.database.enums import OrderStatus, OutboxStatus
from app.infrastructure.events.models import Notification, OutboxEvent
from app.modules.catalogue.models import Restaurant
from app.modules.orders.models import Order, OrderItem, OrderStatusEvent
from app.modules.orders.state_machine import (
    ORDER_STATUS_OUTBOX_EVENT_TYPE,
    TERMINAL_ORDER_STATUSES,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


class OrderRepository:
    """Data-access layer for orders and lifecycle events. Never commits transactions directly."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_confirmation_id(
        self,
        *,
        confirmation_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Order | None:
        stmt = select(Order).where(
            Order.checkout_confirmation_id == confirmation_id,
            Order.user_id == user_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_cart_id(
        self,
        *,
        cart_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Order | None:
        stmt = select(Order).where(
            Order.cart_id == cart_id,
            Order.user_id == user_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_order_for_user(
        self,
        *,
        order_id: uuid.UUID,
        user_id: uuid.UUID,
        for_update: bool = False,
    ) -> Order | None:
        stmt = select(Order).where(Order.id == order_id, Order.user_id == user_id)
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_restaurant_name(self, restaurant_id: str) -> str:
        stmt = select(Restaurant.name).where(Restaurant.id == restaurant_id)
        name = (await self._session.execute(stmt)).scalar_one_or_none()
        return name if name is not None else restaurant_id

    async def get_order_items(self, order_id: uuid.UUID) -> list[OrderItem]:
        stmt = (
            select(OrderItem)
            .where(OrderItem.order_id == order_id)
            .order_by(OrderItem.dish_id.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_order_status_events(
        self,
        order_id: uuid.UUID,
        *,
        after_sequence: int | None = None,
    ) -> list[OrderStatusEvent]:
        stmt = select(OrderStatusEvent).where(OrderStatusEvent.order_id == order_id)
        if after_sequence is not None:
            stmt = stmt.where(OrderStatusEvent.sequence_number > after_sequence)
        stmt = stmt.order_by(
            OrderStatusEvent.sequence_number.asc(), OrderStatusEvent.created_at.asc()
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_next_sequence_number(self, order_id: uuid.UUID) -> int:
        stmt = select(func.coalesce(func.max(OrderStatusEvent.sequence_number), 0) + 1).where(
            OrderStatusEvent.order_id == order_id
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def list_orders_for_user(
        self,
        *,
        user_id: uuid.UUID,
        status: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[tuple[Order, str]], int]:
        base = (
            select(Order, Restaurant.name)
            .join(Restaurant, Order.restaurant_id == Restaurant.id)
            .where(Order.user_id == user_id)
        )
        count_stmt = select(func.count(Order.id)).where(Order.user_id == user_id)
        if status is not None:
            base = base.where(Order.status == status)
            count_stmt = count_stmt.where(Order.status == status)

        total = int((await self._session.execute(count_stmt)).scalar_one())
        rows = (
            await self._session.execute(
                base.order_by(Order.created_at.desc(), Order.id.desc()).limit(limit).offset(offset)
            )
        ).all()
        return [(row[0], str(row[1])) for row in rows], total

    async def create_order_atomic(
        self,
        *,
        order_number: str,
        user_id: uuid.UUID,
        restaurant_id: str,
        cart_id: uuid.UUID,
        checkout_confirmation_id: uuid.UUID,
        subtotal_paise: int,
        delivery_fee_paise: int,
        total_paise: int,
        delivery_snapshot: dict[str, Any],
        estimated_eta_minutes: int,
        next_transition_at: datetime | None,
        items: list[dict[str, Any]],
        event_source: str,
        outbox_payload: dict[str, Any],
    ) -> tuple[Order, list[OrderItem]]:
        order = Order(
            id=uuid.uuid4(),
            order_number=order_number,
            user_id=user_id,
            restaurant_id=restaurant_id,
            cart_id=cart_id,
            checkout_confirmation_id=checkout_confirmation_id,
            status=OrderStatus.PLACED.value,
            subtotal_paise=subtotal_paise,
            delivery_fee_paise=delivery_fee_paise,
            total_paise=total_paise,
            delivery_snapshot=delivery_snapshot,
            estimated_eta_minutes=estimated_eta_minutes,
            next_transition_at=next_transition_at,
        )
        self._session.add(order)
        await self._session.flush()

        order_items: list[OrderItem] = []
        for item in items:
            oi = OrderItem(
                id=uuid.uuid4(),
                order_id=order.id,
                dish_id=str(item["dish_id"]),
                dish_name_snapshot=str(item["dish_name"]),
                dietary_category_snapshot=str(item["dietary_category"]),
                is_jain_friendly_snapshot=bool(item["is_jain_friendly"]),
                allergens_snapshot=item["allergens"],
                unit_price_paise=int(item["unit_price_paise"]),
                quantity=int(item["quantity"]),
                line_total_paise=int(item["line_total_paise"]),
            )
            self._session.add(oi)
            order_items.append(oi)

        status_event = OrderStatusEvent(
            id=uuid.uuid4(),
            order_id=order.id,
            previous_status=None,
            new_status=OrderStatus.PLACED.value,
            sequence_number=1,
            event_source=event_source,
            metadata_json={"payment_mode": "simulated"},
        )
        self._session.add(status_event)

        outbox_event = OutboxEvent(
            id=uuid.uuid4(),
            aggregate_type="order",
            aggregate_id=str(order.id),
            event_type="ORDER_PLACED",
            payload={
                "event_id": str(uuid.uuid4()),
                "sequence_number": 1,
                "order_id": str(order.id),
                "order_number": order.order_number,
                "user_id": str(user_id),
                "restaurant_id": restaurant_id,
                "status": OrderStatus.PLACED.value,
                "total_paise": total_paise,
                **outbox_payload,
            },
            status=OutboxStatus.PENDING.value,
        )
        self._session.add(outbox_event)
        await self._session.flush()
        return order, order_items

    async def claim_due_orders_for_simulation(
        self,
        *,
        now: datetime,
        batch_size: int,
    ) -> list[Order]:
        terminal_values = [s.value for s in TERMINAL_ORDER_STATUSES]
        stmt = (
            select(Order)
            .where(
                Order.next_transition_at.is_not(None),
                Order.next_transition_at <= now,
                Order.status.notin_(terminal_values),
            )
            .order_by(Order.next_transition_at.asc(), Order.id.asc())
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def append_transition_events(
        self,
        *,
        order: Order,
        previous_status: str,
        new_status: OrderStatus,
        event_source: str,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[OrderStatusEvent, OutboxEvent]:
        seq = await self.get_next_sequence_number(order.id)
        status_event = OrderStatusEvent(
            id=uuid.uuid4(),
            order_id=order.id,
            previous_status=previous_status,
            new_status=new_status.value,
            sequence_number=seq,
            event_source=event_source,
            metadata_json=metadata,
        )
        self._session.add(status_event)

        event_id = uuid.uuid4()
        outbox_event = OutboxEvent(
            id=event_id,
            aggregate_type="order",
            aggregate_id=str(order.id),
            event_type=ORDER_STATUS_OUTBOX_EVENT_TYPE[new_status],
            payload={
                "event_id": str(event_id),
                "sequence_number": seq,
                "order_id": str(order.id),
                "order_number": order.order_number,
                "user_id": str(order.user_id),
                "restaurant_id": order.restaurant_id,
                "previous_status": previous_status,
                "status": new_status.value,
                "is_simulated": True,
                "payment_mode": "simulated",
            },
            status=OutboxStatus.PENDING.value,
        )
        self._session.add(outbox_event)
        await self._session.flush()
        return status_event, outbox_event

    async def list_notifications_for_user(
        self,
        *,
        user_id: uuid.UUID,
        unread_only: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Notification], int]:
        stmt = select(Notification).where(Notification.user_id == user_id)
        count_stmt = select(func.count(Notification.id)).where(Notification.user_id == user_id)
        if unread_only:
            stmt = stmt.where(Notification.is_read.is_(False))
            count_stmt = count_stmt.where(Notification.is_read.is_(False))
        total = int((await self._session.execute(count_stmt)).scalar_one())
        rows = (
            (
                await self._session.execute(
                    stmt.order_by(Notification.created_at.desc(), Notification.id.desc())
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return list(rows), total

    async def get_notification_for_user(
        self,
        *,
        notification_id: uuid.UUID,
        user_id: uuid.UUID,
        for_update: bool = True,
    ) -> Notification | None:
        stmt = select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()
