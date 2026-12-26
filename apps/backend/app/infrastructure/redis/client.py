"""Asynchronous Redis client manager with graceful degradation."""

from __future__ import annotations

import asyncio
from typing import Literal

import redis.asyncio as aioredis
import structlog

from app.core.config import Settings

logger = structlog.get_logger(__name__)

RedisHealth = Literal["healthy", "unconfigured", "unavailable"]


class RedisClientManager:
    """Manages a shared async Redis connection pool for the application process."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: aioredis.Redis | None = None

    @property
    def is_configured(self) -> bool:
        return self._settings.get_redis_url() is not None

    def get_client(self) -> aioredis.Redis | None:
        """Lazily initialize and return the shared Redis client, or None if unconfigured."""
        redis_url = self._settings.get_redis_url()
        if redis_url is None:
            return None

        if self._client is None:
            # redis 5.3.x redis.asyncio.from_url lacks complete type annotations
            self._client = aioredis.from_url(  # type: ignore[no-untyped-call]
                redis_url,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=self._settings.redis_connect_timeout,
                socket_timeout=self._settings.redis_socket_timeout,
                health_check_interval=30,
            )
        return self._client

    async def ping(self, *, timeout_seconds: float) -> RedisHealth:
        """Check Redis connectivity within a bounded timeout."""
        client = self.get_client()
        if client is None:
            return "unconfigured"

        try:
            async with asyncio.timeout(timeout_seconds):
                result = await client.ping()
            return "healthy" if result else "unavailable"
        except TimeoutError:
            logger.warning("redis_health_check_timeout", timeout_seconds=timeout_seconds)
            return "unavailable"
        except Exception as exc:
            logger.warning(
                "redis_health_check_failed",
                error_type=type(exc).__name__,
            )
            return "unavailable"

    async def close(self) -> None:
        """Close the shared Redis client and its underlying connection pool."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None
