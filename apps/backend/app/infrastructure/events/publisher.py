"""Best-effort Redis Pub/Sub event publisher for real-time order updates."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import structlog

from app.infrastructure.redis.client import RedisClientManager

logger = structlog.get_logger(__name__)


def user_events_channel(user_id: uuid.UUID) -> str:
    """Return the namespaced Redis Pub/Sub channel for an authenticated user."""
    return f"twiggy:events:user:{user_id}"


async def publish_user_event(
    redis_manager: RedisClientManager | None,
    *,
    user_id: uuid.UUID,
    payload: dict[str, Any],
    timeout_seconds: float = 1.0,
) -> bool:
    """Publish a compact JSON event to the user's Redis channel without raising."""
    if redis_manager is None:
        return False
    client = redis_manager.get_client()
    if client is None:
        return False

    channel = user_events_channel(user_id)
    message = json.dumps(payload, separators=(",", ":"), default=str)
    try:
        async with asyncio.timeout(timeout_seconds):
            await client.publish(channel, message)
        return True
    except Exception as exc:
        logger.warning(
            "redis_event_publish_failed",
            channel=channel,
            error_type=type(exc).__name__,
        )
        return False
