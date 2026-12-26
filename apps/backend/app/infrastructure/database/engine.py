"""Asynchronous PostgreSQL engine factory and health checks."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings

logger = structlog.get_logger(__name__)

DependencyHealth = Literal["healthy", "unconfigured", "unavailable"]


def create_db_engine(settings: Settings) -> AsyncEngine | None:
    """Create a shared AsyncEngine for the application process, or None if unconfigured."""
    database_url = settings.get_database_url()
    if database_url is None:
        return None

    connect_args: dict[str, Any] = {
        "timeout": settings.db_pool_timeout,
    }
    if settings.db_statement_cache_size is not None:
        connect_args["statement_cache_size"] = settings.db_statement_cache_size

    engine_kwargs: dict[str, Any] = {
        "echo": settings.debug,
        "pool_pre_ping": True,
        "connect_args": connect_args,
    }

    if settings.db_use_null_pool:
        engine_kwargs["poolclass"] = NullPool
    else:
        engine_kwargs["pool_size"] = settings.db_pool_size
        engine_kwargs["max_overflow"] = settings.db_max_overflow
        engine_kwargs["pool_timeout"] = settings.db_pool_timeout
        engine_kwargs["pool_recycle"] = settings.db_pool_recycle

    return create_async_engine(database_url, **engine_kwargs)


async def check_database_health(
    engine: AsyncEngine | None,
    *,
    timeout_seconds: float,
) -> DependencyHealth:
    """Run a bounded non-mutating connectivity check against PostgreSQL."""
    if engine is None:
        return "unconfigured"

    try:
        async with asyncio.timeout(timeout_seconds):
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        return "healthy"
    except TimeoutError:
        logger.warning("postgresql_health_check_timeout", timeout_seconds=timeout_seconds)
        return "unavailable"
    except Exception as exc:
        logger.warning(
            "postgresql_health_check_failed",
            error_type=type(exc).__name__,
        )
        return "unavailable"


async def dispose_db_engine(engine: AsyncEngine | None) -> None:
    """Gracefully dispose of the shared SQLAlchemy engine."""
    if engine is not None:
        await engine.dispose()
