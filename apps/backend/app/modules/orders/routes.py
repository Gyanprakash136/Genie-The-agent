"""REST and SSE endpoints for order tracking, history, cancellation, and notifications."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncGenerator
from typing import Any

from app.api.dependencies import get_app_settings, get_db_session
from app.core.config import Settings
from app.core.exceptions import get_request_id
from app.infrastructure.database.enums import OrderStatus
from app.infrastructure.database.session import session_context
from app.infrastructure.events.subscriber import parse_pubsub_message, subscribe_user_events
from app.infrastructure.redis.client import RedisClientManager
from app.modules.identity.authorization import require_scope
from app.modules.identity.schemas import AuthPrincipal
from app.modules.orders.exceptions import (
    EventStreamUnavailableError,
    InvalidEventCursorError,
    OrderNotFoundError,
)
from app.modules.orders.repository import OrderRepository
from app.modules.orders.schemas import (
    CancelOrderRequest,
    CancelOrderResponse,
    NotificationListResponse,
    NotificationResponse,
    OrderHistoryResponse,
    OrderTrackingResponse,
)
from app.modules.orders.service import OrderService
from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

router = APIRouter(tags=["Orders & Notifications"])


def get_order_service(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> OrderService:
    return OrderService(session=session, settings=settings)


def _format_sse(
    *,
    event_id: int | str,
    event_name: str,
    data: dict[str, Any],
) -> str:
    payload = json.dumps(data, separators=(",", ":"), default=str)
    return f"id: {event_id}\nevent: {event_name}\ndata: {payload}\n\n"


def _parse_cursor(raw_cursor: str | None) -> int | None:
    if raw_cursor is None or raw_cursor.strip() == "":
        return None
    try:
        seq = int(raw_cursor.strip())
    except ValueError as exc:
        raise InvalidEventCursorError() from exc
    if seq < 0:
        raise InvalidEventCursorError()
    return seq


@router.get(
    "/api/orders",
    response_model=OrderHistoryResponse,
    summary="List authenticated customer's order history",
)
async def list_orders(
    status: OrderStatus | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: AuthPrincipal = Depends(require_scope("order:read")),
    service: OrderService = Depends(get_order_service),
) -> OrderHistoryResponse:
    return await service.list_orders(
        principal=principal,
        status=status,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/api/orders/{order_id}",
    response_model=OrderTrackingResponse,
    summary="Track an authenticated customer's order and status history",
)
async def track_order(
    order_id: uuid.UUID,
    principal: AuthPrincipal = Depends(require_scope("order:read")),
    service: OrderService = Depends(get_order_service),
) -> OrderTrackingResponse:
    return await service.track_order(principal=principal, order_id=order_id)


@router.post(
    "/api/orders/{order_id}/cancel",
    response_model=CancelOrderResponse,
    summary="Cancel an eligible order (PLACED or ACCEPTED)",
)
async def cancel_order(
    order_id: uuid.UUID,
    payload: CancelOrderRequest | None = None,
    principal: AuthPrincipal = Depends(require_scope("order:cancel")),
    service: OrderService = Depends(get_order_service),
) -> CancelOrderResponse:
    return await service.cancel_order(
        principal=principal,
        order_id=order_id,
        reason=payload.reason if payload is not None else None,
        request_id=get_request_id(),
    )


@router.get(
    "/api/orders/{order_id}/events",
    summary="Stream real-time and catch-up order lifecycle events via SSE",
)
async def stream_order_events(
    order_id: uuid.UUID,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    max_events: int | None = Query(default=None, ge=1, le=100),
    principal: AuthPrincipal = Depends(require_scope("order:read")),
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> StreamingResponse:
    cursor_seq = _parse_cursor(last_event_id)

    # Authorize ownership before opening the stream (short DB check only)
    repo = OrderRepository(session)
    order = await repo.get_order_for_user(
        order_id=order_id,
        user_id=principal.user_id,
        for_update=False,
    )
    if order is None:
        raise OrderNotFoundError()

    session_factory: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "db_session_factory", None
    )
    if session_factory is None:
        raise EventStreamUnavailableError()
    redis_manager: RedisClientManager | None = getattr(request.app.state, "redis_manager", None)

    async def event_generator() -> AsyncGenerator[str, None]:
        seen_sequences: set[int] = set()
        last_seq = cursor_seq or 0
        emitted = 0

        async with subscribe_user_events(redis_manager, user_id=principal.user_id) as pubsub:
            # Initial PostgreSQL catch-up after subscribing so no events are missed in the gap
            async with session_context(session_factory) as catchup_session:
                catchup_repo = OrderRepository(catchup_session)
                events = await catchup_repo.get_order_status_events(
                    order_id,
                    after_sequence=cursor_seq,
                )
                for ev in events:
                    if ev.sequence_number in seen_sequences:
                        continue
                    seen_sequences.add(ev.sequence_number)
                    last_seq = max(last_seq, ev.sequence_number)
                    emitted += 1
                    yield _format_sse(
                        event_id=ev.sequence_number,
                        event_name="order_status",
                        data={
                            "event_id": str(ev.id),
                            "sequence_number": ev.sequence_number,
                            "type": "ORDER_STATUS_CHANGED",
                            "order_id": str(order_id),
                            "previous_status": ev.previous_status,
                            "status": ev.new_status,
                            "timestamp": ev.created_at.isoformat(),
                        },
                    )
                    if max_events is not None and emitted >= max_events:
                        return

            poll_slice = min(settings.sse_heartbeat_seconds, 0.5)
            elapsed_since_heartbeat = 0.0

            while not await request.is_disconnected():
                if pubsub is not None:
                    try:
                        raw_msg = await pubsub.get_message(
                            ignore_subscribe_messages=True,
                            timeout=poll_slice,
                        )
                    except Exception:
                        raw_msg = None
                    parsed = parse_pubsub_message(raw_msg)
                    if parsed is not None and parsed.get("order_id") == str(order_id):
                        seq_val = parsed.get("sequence_number")
                        if isinstance(seq_val, int) and seq_val not in seen_sequences:
                            seen_sequences.add(seq_val)
                            last_seq = max(last_seq, seq_val)
                            emitted += 1
                            yield _format_sse(
                                event_id=seq_val,
                                event_name="order_status",
                                data=parsed,
                            )
                            elapsed_since_heartbeat = 0.0
                            if max_events is not None and emitted >= max_events:
                                return
                            continue
                else:
                    await asyncio.sleep(poll_slice)

                # Reconcile missed durable events from PostgreSQL (handles Redis outages)
                async with session_context(session_factory) as poll_session:
                    poll_repo = OrderRepository(poll_session)
                    missed = await poll_repo.get_order_status_events(
                        order_id,
                        after_sequence=last_seq,
                    )
                    for ev in missed:
                        if ev.sequence_number in seen_sequences:
                            continue
                        seen_sequences.add(ev.sequence_number)
                        last_seq = max(last_seq, ev.sequence_number)
                        emitted += 1
                        yield _format_sse(
                            event_id=ev.sequence_number,
                            event_name="order_status",
                            data={
                                "event_id": str(ev.id),
                                "sequence_number": ev.sequence_number,
                                "type": "ORDER_STATUS_CHANGED",
                                "order_id": str(order_id),
                                "previous_status": ev.previous_status,
                                "status": ev.new_status,
                                "timestamp": ev.created_at.isoformat(),
                            },
                        )
                        elapsed_since_heartbeat = 0.0
                        if max_events is not None and emitted >= max_events:
                            return

                elapsed_since_heartbeat += poll_slice
                if elapsed_since_heartbeat >= settings.sse_heartbeat_seconds:
                    elapsed_since_heartbeat = 0.0
                    yield ": heartbeat\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/api/notifications",
    response_model=NotificationListResponse,
    summary="List authenticated customer's durable notifications",
)
async def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: AuthPrincipal = Depends(require_scope("order:read")),
    service: OrderService = Depends(get_order_service),
) -> NotificationListResponse:
    return await service.list_notifications(
        principal=principal,
        unread_only=unread_only,
        limit=limit,
        offset=offset,
    )


@router.patch(
    "/api/notifications/{notification_id}/read",
    response_model=NotificationResponse,
    summary="Mark a customer notification as read",
)
async def mark_notification_read(
    notification_id: uuid.UUID,
    principal: AuthPrincipal = Depends(require_scope("order:read")),
    service: OrderService = Depends(get_order_service),
) -> NotificationResponse:
    return await service.mark_notification_read(
        principal=principal,
        notification_id=notification_id,
    )
