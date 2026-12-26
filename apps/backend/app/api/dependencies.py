"""FastAPI dependency providers for settings, database sessions, and Redis."""

from __future__ import annotations

from collections.abc import AsyncGenerator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableError
from app.infrastructure.database.session import session_scope
from app.infrastructure.redis.client import RedisClientManager


def get_app_settings(request: Request) -> Settings:
    """Return the active application settings from app state."""
    return request.app.state.settings  # type: ignore[no-any-return]


def get_db_engine(request: Request) -> AsyncEngine | None:
    """Return the shared async database engine, or None if unconfigured."""
    return request.app.state.db_engine  # type: ignore[no-any-return]


def get_redis_manager(request: Request) -> RedisClientManager:
    """Return the shared Redis client manager."""
    return request.app.state.redis_manager  # type: ignore[no-any-return]


async def get_db_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """Yield an isolated AsyncSession for the current request."""
    factory: async_sessionmaker[AsyncSession] | None = request.app.state.db_session_factory
    if factory is None:
        raise ServiceUnavailableError(
            "PostgreSQL database is not configured.",
            error_code="DATABASE_UNAVAILABLE",
        )
    async for session in session_scope(factory):
        yield session
