"""Best-effort Redis Pub/Sub event subscriber for SSE streaming."""

from __future__ import annotations

import contextlib
import json
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import structlog

from app.infrastructure.events.publisher import user_events_channel
from app.infrastructure.redis.client import RedisClientManager

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def subscribe_user_events(
    redis_manager: RedisClientManager | None,
    *,
    user_id: uuid.UUID,
) -> AsyncGenerator[Any, None]:
    """Subscribe to a user's Redis Pub/Sub channel and clean up on exit."""
    if redis_manager is None:
        yield None
        return

    client = redis_manager.get_client()
    if client is None:
        yield None
        return

    channel = user_events_channel(user_id)
    pubsub = client.pubsub()
    try:
        await pubsub.subscribe(channel)
        yield pubsub
    except Exception as exc:
        logger.warning(
            "redis_event_subscribe_failed",
            channel=channel,
            error_type=type(exc).__name__,
        )
        yield None
    finally:
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe(channel)
        with contextlib.suppress(Exception):
            # redis 5.3.x PubSub.aclose lacks complete type annotations
            await pubsub.aclose()  # type: ignore[no-untyped-call]


def parse_pubsub_message(raw_message: dict[str, Any] | None) -> dict[str, Any] | None:
    """Parse a Redis Pub/Sub message dict into a JSON payload if valid."""
    if not raw_message or raw_message.get("type") != "message":
        return None
    data = raw_message.get("data")
    if isinstance(data, bytes):
        data = data.decode("utf-8", errors="ignore")
    if not isinstance(data, str):
        return None
    try:
        parsed = json.loads(data)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None
