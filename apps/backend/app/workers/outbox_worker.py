"""Durable transactional outbox worker with idempotent notifications and Redis fan-out."""

from __future__ import annotations

import asyncio
import contextlib
import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.infrastructure.database.enums import OutboxStatus
from app.infrastructure.database.session import session_context
from app.infrastructure.events.models import Notification, OutboxEvent
from app.infrastructure.events.publisher import publish_user_event
from app.infrastructure.redis.client import RedisClientManager

logger = structlog.get_logger(__name__)

ORDER_EVENT_NOTIFICATIONS: dict[str, tuple[str, str]] = {
    "ORDER_PLACED": (
        "Order placed",
        "Your simulated order has been placed and recorded.",
    ),
    "ORDER_ACCEPTED": (
        "Order accepted",
        "Your order has been accepted by the simulated restaurant.",
    ),
    "ORDER_PREPARING": (
        "Preparing your food",
        "Your food is being prepared (simulated order).",
    ),
    "ORDER_OUT_FOR_DELIVERY": (
        "Out for delivery",
        "Your simulated order is out for delivery.",
    ),
    "ORDER_DELIVERED": (
        "Order delivered",
        "Your simulated order has been delivered.",
    ),
    "ORDER_CANCELLED": (
        "Order cancelled",
        "Your simulated order has been cancelled.",
    ),
}


def compute_retry_delay_seconds(
    *,
    attempt: int,
    base_delay: float,
    max_delay: float,
    jitter_fraction: float = 0.2,
) -> float:
    """Compute bounded exponential backoff with jitter."""
    raw = min(max_delay, base_delay * (2 ** max(0, attempt - 1)))
    jitter = raw * jitter_fraction * random.random()  # noqa: S311
    return float(min(max_delay, raw + jitter))


def build_notification_copy(event_type: str, order_number: str | None) -> tuple[str, str]:
    """Return human-readable title and body for an order lifecycle outbox event."""
    title, body = ORDER_EVENT_NOTIFICATIONS[event_type]
    if order_number:
        return title, f"[{order_number}] {body}"
    return title, body


async def process_pending_outbox_batch(
    session: AsyncSession,
    settings: Settings,
    *,
    redis_manager: RedisClientManager | None = None,
    now: datetime | None = None,
) -> int:
    """Claim due outbox events, persist notifications idempotently, and publish post-commit."""
    current_time = now or datetime.now(UTC)
    stmt = (
        select(OutboxEvent)
        .where(
            OutboxEvent.status.in_([OutboxStatus.PENDING.value, OutboxStatus.RETRY.value]),
            OutboxEvent.available_at <= current_time,
        )
        .order_by(OutboxEvent.available_at.asc(), OutboxEvent.created_at.asc())
        .limit(settings.outbox_batch_size)
        .with_for_update(skip_locked=True)
    )
    events = list((await session.execute(stmt)).scalars().all())
    if not events:
        return 0

    to_publish: list[tuple[uuid.UUID, dict[str, Any]]] = []
    processed_count = 0

    for event in events:
        if event.event_type not in ORDER_EVENT_NOTIFICATIONS:
            event.status = OutboxStatus.DEAD_LETTER.value
            event.last_error = f"Unsupported event_type: {event.event_type}"
            continue

        payload = event.payload or {}
        raw_user_id = payload.get("user_id")
        if not isinstance(raw_user_id, str):
            event.status = OutboxStatus.DEAD_LETTER.value
            event.last_error = "Missing or invalid user_id in outbox payload."
            continue

        try:
            user_id = uuid.UUID(raw_user_id)
        except ValueError:
            event.status = OutboxStatus.DEAD_LETTER.value
            event.last_error = "Malformed user_id UUID in outbox payload."
            continue

        order_number = payload.get("order_number")
        title, body = build_notification_copy(
            event.event_type,
            str(order_number) if order_number else None,
        )

        try:
            insert_stmt = (
                pg_insert(Notification)
                .values(
                    id=uuid.uuid4(),
                    user_id=user_id,
                    source_event_id=event.id,
                    notification_type=event.event_type.lower(),
                    resource_type=event.aggregate_type,
                    resource_id=event.aggregate_id,
                    title=title,
                    body=body,
                )
                .on_conflict_do_nothing(
                    index_elements=["source_event_id"],
                    index_where=text("source_event_id IS NOT NULL"),
                )
            )
            await session.execute(insert_stmt)
            event.status = OutboxStatus.PROCESSED.value
            event.processed_at = current_time
            event.last_error = None
            processed_count += 1

            to_publish.append(
                (
                    user_id,
                    {
                        "event_id": str(event.id),
                        "type": "ORDER_STATUS_CHANGED",
                        "event_type": event.event_type,
                        "order_id": payload.get("order_id", event.aggregate_id),
                        "order_number": order_number,
                        "status": payload.get("status"),
                        "sequence_number": payload.get("sequence_number"),
                        "timestamp": current_time.isoformat(),
                    },
                )
            )
        except Exception as exc:
            event.attempt_count += 1
            event.last_error = f"{type(exc).__name__}: {str(exc)[:400]}"
            if event.attempt_count >= settings.outbox_max_attempts:
                event.status = OutboxStatus.DEAD_LETTER.value
            else:
                delay = compute_retry_delay_seconds(
                    attempt=event.attempt_count,
                    base_delay=settings.outbox_base_retry_seconds,
                    max_delay=settings.outbox_max_retry_seconds,
                )
                event.status = OutboxStatus.RETRY.value
                event.available_at = current_time + timedelta(seconds=delay)

    await session.commit()

    # Best-effort real-time publication only AFTER PostgreSQL commit
    for user_id, pub_payload in to_publish:
        await publish_user_event(
            redis_manager,
            user_id=user_id,
            payload=pub_payload,
            timeout_seconds=settings.redis_socket_timeout,
        )

    return processed_count


class OutboxWorker:
    """Managed asynchronous worker processing outbox events."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        redis_manager: RedisClientManager | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._redis_manager = redis_manager
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    async def run_once(self) -> int:
        async with session_context(self._session_factory) as session:
            return await process_pending_outbox_batch(
                session,
                self._settings,
                redis_manager=self._redis_manager,
            )

    async def _loop(self) -> None:
        logger.info("outbox_worker_started")
        while not self._stop_event.is_set():
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "outbox_worker_iteration_failed",
                    error_type=type(exc).__name__,
                )
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self._settings.outbox_poll_interval_seconds,
                )
        logger.info("outbox_worker_stopped")

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop(), name="outbox-worker")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
