"""Application service for order tracking, history, cancellation, and notifications."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.core.config import Settings
from app.infrastructure.database.enums import OrderStatus
from app.modules.checkout.repository import CheckoutRepository
from app.modules.identity.schemas import AuthPrincipal
from app.modules.orders.exceptions import (
    NotificationNotFoundError,
    OrderNotFoundError,
)
from app.modules.orders.repository import OrderRepository
from app.modules.orders.schemas import (
    CancelOrderResponse,
    NotificationListResponse,
    NotificationResponse,
    OrderHistoryResponse,
    OrderItemResponse,
    OrderStatusEventResponse,
    OrderSummaryResponse,
    OrderTrackingResponse,
)
from app.modules.orders.state_machine import is_cancellable_status, validate_order_transition
from sqlalchemy.ext.asyncio import AsyncSession


class OrderService:
    """Authoritative order tracking, history, cancellation, and notification service."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._repo = OrderRepository(session)
        self._checkout_repo = CheckoutRepository(session)

    async def track_order(
        self,
        *,
        principal: AuthPrincipal,
        order_id: uuid.UUID,
    ) -> OrderTrackingResponse:
        order = await self._repo.get_order_for_user(
            order_id=order_id,
            user_id=principal.user_id,
            for_update=False,
        )
        if order is None:
            raise OrderNotFoundError()

        restaurant_name = await self._repo.get_restaurant_name(order.restaurant_id)
        items = await self._repo.get_order_items(order.id)
        events = await self._repo.get_order_status_events(order.id)

        return OrderTrackingResponse(
            order_id=order.id,
            order_number=order.order_number,
            restaurant_id=order.restaurant_id,
            restaurant_name=restaurant_name,
            items=[
                OrderItemResponse(
                    item_id=oi.id,
                    dish_id=oi.dish_id,
                    dish_name=oi.dish_name_snapshot,
                    dietary_category=oi.dietary_category_snapshot,
                    is_jain_friendly=oi.is_jain_friendly_snapshot,
                    allergens=oi.allergens_snapshot,
                    unit_price_paise=oi.unit_price_paise,
                    quantity=oi.quantity,
                    line_total_paise=oi.line_total_paise,
                )
                for oi in items
            ],
            subtotal_paise=order.subtotal_paise,
            delivery_fee_paise=order.delivery_fee_paise,
            total_paise=order.total_paise,
            status=order.status,
            created_at=order.created_at,
            updated_at=order.updated_at,
            estimated_eta_minutes=order.estimated_eta_minutes,
            delivered_at=order.delivered_at,
            cancelled_at=order.cancelled_at,
            cancellation_reason=order.cancellation_reason,
            is_cancellable=is_cancellable_status(order.status),
            is_simulated=True,
            status_history=[
                OrderStatusEventResponse(
                    event_id=ev.id,
                    sequence_number=ev.sequence_number,
                    previous_status=ev.previous_status,
                    new_status=ev.new_status,
                    event_source=ev.event_source,
                    created_at=ev.created_at,
                    metadata=ev.metadata_json,
                )
                for ev in events
            ],
        )

    async def list_orders(
        self,
        *,
        principal: AuthPrincipal,
        status: OrderStatus | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> OrderHistoryResponse:
        rows, total = await self._repo.list_orders_for_user(
            user_id=principal.user_id,
            status=status.value if status is not None else None,
            limit=limit,
            offset=offset,
        )
        return OrderHistoryResponse(
            orders=[
                OrderSummaryResponse(
                    order_id=order.id,
                    order_number=order.order_number,
                    restaurant_id=order.restaurant_id,
                    restaurant_name=restaurant_name,
                    status=order.status,
                    total_paise=order.total_paise,
                    estimated_eta_minutes=order.estimated_eta_minutes,
                    is_cancellable=is_cancellable_status(order.status),
                    created_at=order.created_at,
                    updated_at=order.updated_at,
                )
                for order, restaurant_name in rows
            ],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def cancel_order(
        self,
        *,
        principal: AuthPrincipal,
        order_id: uuid.UUID,
        reason: str | None = None,
        request_id: str | None = None,
    ) -> CancelOrderResponse:
        order = await self._repo.get_order_for_user(
            order_id=order_id,
            user_id=principal.user_id,
            for_update=True,
        )
        if order is None:
            raise OrderNotFoundError()

        if order.status == OrderStatus.CANCELLED.value:
            return CancelOrderResponse(
                order_id=order.id,
                order_number=order.order_number,
                status=order.status,
                cancelled_at=order.cancelled_at or order.updated_at,
                cancellation_reason=order.cancellation_reason,
                already_cancelled=True,
                message="Order was already cancelled.",
            )

        validate_order_transition(order.status, OrderStatus.CANCELLED)

        now = datetime.now(UTC)
        previous_status = order.status
        order.status = OrderStatus.CANCELLED.value
        order.cancelled_at = now
        order.cancellation_reason = reason.strip() if reason else None
        order.next_transition_at = None

        await self._repo.append_transition_events(
            order=order,
            previous_status=previous_status,
            new_status=OrderStatus.CANCELLED,
            event_source="customer_cancel",
            metadata={"reason": order.cancellation_reason} if order.cancellation_reason else None,
        )
        await self._checkout_repo.record_audit_log(
            actor_user_id=principal.user_id,
            action="order.cancelled",
            resource_type="order",
            resource_id=str(order.id),
            request_id=request_id,
            metadata={"previous_status": previous_status},
        )
        await self._session.commit()

        return CancelOrderResponse(
            order_id=order.id,
            order_number=order.order_number,
            status=order.status,
            cancelled_at=now,
            cancellation_reason=order.cancellation_reason,
            already_cancelled=False,
            message="Order cancelled successfully.",
        )

    async def list_notifications(
        self,
        *,
        principal: AuthPrincipal,
        unread_only: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> NotificationListResponse:
        rows, total = await self._repo.list_notifications_for_user(
            user_id=principal.user_id,
            unread_only=unread_only,
            limit=limit,
            offset=offset,
        )
        return NotificationListResponse(
            notifications=[
                NotificationResponse(
                    notification_id=n.id,
                    notification_type=n.notification_type,
                    resource_type=n.resource_type,
                    resource_id=n.resource_id,
                    title=n.title,
                    body=n.body,
                    is_read=n.is_read,
                    read_at=n.read_at,
                    created_at=n.created_at,
                )
                for n in rows
            ],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def mark_notification_read(
        self,
        *,
        principal: AuthPrincipal,
        notification_id: uuid.UUID,
    ) -> NotificationResponse:
        notif = await self._repo.get_notification_for_user(
            notification_id=notification_id,
            user_id=principal.user_id,
            for_update=True,
        )
        if notif is None:
            raise NotificationNotFoundError()
        if not notif.is_read:
            notif.is_read = True
            notif.read_at = datetime.now(UTC)
            await self._session.commit()
            await self._session.refresh(notif)
        return NotificationResponse(
            notification_id=notif.id,
            notification_type=notif.notification_type,
            resource_type=notif.resource_type,
            resource_id=notif.resource_id,
            title=notif.title,
            body=notif.body,
            is_read=notif.is_read,
            read_at=notif.read_at,
            created_at=notif.created_at,
        )
