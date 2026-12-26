"""Unit tests for database session cleanup/rollback, health timeouts, and shutdown."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.core.config import Settings
from app.infrastructure.database.engine import check_database_health
from app.infrastructure.database.session import session_scope
from app.infrastructure.redis.client import RedisClientManager
from app.main import create_app
from pydantic import SecretStr


@pytest.mark.unit
async def test_database_health_check_timeout() -> None:
    slow_conn = AsyncMock()

    async def slow_execute(*_args: object, **_kwargs: object) -> None:
        await asyncio.sleep(0.5)

    slow_conn.execute = slow_execute
    connect_cm = AsyncMock()
    connect_cm.__aenter__.return_value = slow_conn
    connect_cm.__aexit__.return_value = None

    mock_engine = MagicMock()
    mock_engine.connect.return_value = connect_cm

    status = await check_database_health(mock_engine, timeout_seconds=0.05)
    assert status == "unavailable"


@pytest.mark.unit
async def test_redis_health_check_timeout(base_settings: Settings) -> None:
    settings = base_settings.model_copy(update={"redis_url": SecretStr("redis://localhost:6379/0")})
    manager = RedisClientManager(settings)
    mock_client = AsyncMock()

    async def slow_ping() -> bool:
        await asyncio.sleep(0.5)
        return True

    mock_client.ping = slow_ping
    manager._client = mock_client

    status = await manager.ping(timeout_seconds=0.05)
    assert status == "unavailable"


@pytest.mark.unit
async def test_database_session_cleanup_and_rollback() -> None:
    mock_session = AsyncMock()
    factory = MagicMock(return_value=mock_session)

    # Normal exit closes session without rollback
    async for session in session_scope(factory):
        assert session is mock_session
    mock_session.rollback.assert_not_awaited()
    mock_session.close.assert_awaited_once()

    # Exception triggers rollback and still closes session
    mock_session.reset_mock()
    with pytest.raises(RuntimeError, match="boom"):
        gen = session_scope(factory)
        await anext(gen)
        await gen.athrow(RuntimeError("boom"))

    mock_session.rollback.assert_awaited_once()
    mock_session.close.assert_awaited_once()


@pytest.mark.unit
async def test_redis_connection_cleanup_and_application_shutdown(
    base_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app(base_settings)
    mock_dispose = AsyncMock()
    monkeypatch.setattr("app.core.lifespan.dispose_db_engine", mock_dispose)

    async with app.router.lifespan_context(app):
        mock_redis_close = AsyncMock()
        app.state.redis_manager.close = mock_redis_close

    mock_redis_close.assert_awaited_once()
    mock_dispose.assert_awaited_once()
