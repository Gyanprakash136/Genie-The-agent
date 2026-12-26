"""Integration tests against isolated PostgreSQL and Redis services."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncGenerator

import pytest
from app.core.config import Settings, validate_test_database_url
from app.infrastructure.database.session import session_context
from app.main import create_app
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


def _require_or_skip_test_urls() -> tuple[str, str]:
    test_db = os.environ.get("TEST_DATABASE_URL")
    test_redis = os.environ.get("TEST_REDIS_URL")
    ci_mode = os.environ.get("CI") == "true" or os.environ.get("REQUIRE_INTEGRATION_TESTS") == "1"

    if not test_db or not test_redis:
        missing = [
            name
            for name, val in (("TEST_DATABASE_URL", test_db), ("TEST_REDIS_URL", test_redis))
            if not val
        ]
        msg = f"Missing isolated integration test config: {', '.join(missing)}."
        if ci_mode:
            pytest.fail(f"{msg} Integration tests cannot be skipped when CI is enabled.")
        pytest.skip(msg)

    validated_db = validate_test_database_url(
        test_db,
        dev_url=os.environ.get("DATABASE_URL"),
        migration_url=os.environ.get("MIGRATION_DATABASE_URL"),
    )
    return validated_db, test_redis


@pytest.fixture
async def isolated_app() -> AsyncGenerator[tuple[Settings, object], None]:
    db_url, redis_url = _require_or_skip_test_urls()
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="testing",
        database_url=db_url,
        redis_url=redis_url,
        db_pool_size=3,
        db_max_overflow=2,
        health_check_timeout=2.0,
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        yield settings, app


@pytest.mark.integration
async def test_postgresql_and_redis_readiness(isolated_app: tuple[Settings, object]) -> None:
    _, app = isolated_app
    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as ac:
        response = await ac.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "services": {
            "postgresql": "healthy",
            "redis": "healthy",
        },
    }


@pytest.mark.integration
async def test_database_session_acquisition_release_and_pool_recovery(
    isolated_app: tuple[Settings, object],
) -> None:
    _, app = isolated_app
    factory: async_sessionmaker[AsyncSession] = app.state.db_session_factory  # type: ignore[attr-defined]
    engine = app.state.db_engine  # type: ignore[attr-defined]

    async with session_context(factory) as session:
        result = await session.execute(text("SELECT 1"))
        assert result.scalar_one() == 1

    # Connection must be returned to the pool after scope exit
    assert engine.pool.checkedout() == 0

    # Pool recovery after invalidating a connection
    async with engine.connect() as conn:
        await conn.invalidate()
    async with session_context(factory) as session:
        result = await session.execute(text("SELECT 42"))
        assert result.scalar_one() == 42
    assert engine.pool.checkedout() == 0


@pytest.mark.integration
async def test_database_rollback_after_exception(
    isolated_app: tuple[Settings, object],
) -> None:
    _, app = isolated_app
    factory: async_sessionmaker[AsyncSession] = app.state.db_session_factory  # type: ignore[attr-defined]

    async with session_context(factory) as session:
        await session.execute(
            text("CREATE TABLE IF NOT EXISTS rollback_probe (id INT PRIMARY KEY)")
        )
        await session.execute(text("DELETE FROM rollback_probe"))
        await session.commit()

    try:
        with pytest.raises(RuntimeError, match="force_rollback"):
            async with session_context(factory) as session:
                await session.execute(text("INSERT INTO rollback_probe (id) VALUES (1)"))
                raise RuntimeError("force_rollback")

        async with session_context(factory) as verify_session:
            res = await verify_session.execute(text("SELECT COUNT(*) FROM rollback_probe"))
            assert int(res.scalar_one()) == 0
    finally:
        async with session_context(factory) as cleanup_session:
            await cleanup_session.execute(text("DROP TABLE IF EXISTS rollback_probe"))
            await cleanup_session.commit()


@pytest.mark.integration
async def test_concurrent_independent_database_sessions(
    isolated_app: tuple[Settings, object],
) -> None:
    _, app = isolated_app
    factory: async_sessionmaker[AsyncSession] = app.state.db_session_factory  # type: ignore[attr-defined]
    engine = app.state.db_engine  # type: ignore[attr-defined]

    async def run_query(value: int) -> int:
        async with session_context(factory) as session:
            res = await session.execute(text("SELECT CAST(:val AS INTEGER)"), {"val": value})
            return int(res.scalar_one())

    results = await asyncio.gather(*[run_query(i) for i in range(10)])
    assert results == list(range(10))
    assert engine.pool.checkedout() == 0


@pytest.mark.integration
async def test_redis_unavailable_degraded_and_postgres_unavailable_503() -> None:
    db_url, redis_url = _require_or_skip_test_urls()

    # Valid PostgreSQL, unreachable Redis port -> 200 degraded
    degraded_settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="testing",
        database_url=db_url,
        redis_url="redis://127.0.0.1:59999/0",
        redis_connect_timeout=0.3,
        redis_socket_timeout=0.3,
        health_check_timeout=0.5,
    )
    degraded_app = create_app(degraded_settings)
    async with degraded_app.router.lifespan_context(degraded_app):
        async with AsyncClient(
            transport=ASGITransport(app=degraded_app),
            base_url="http://testserver",
        ) as ac:
            resp = await ac.get("/health/ready")
    assert resp.status_code == 200
    assert resp.json()["status"] == "degraded"
    assert resp.json()["services"]["postgresql"] == "healthy"
    assert resp.json()["services"]["redis"] == "unavailable"

    # Unreachable PostgreSQL port, valid Redis -> 503 unavailable
    down_settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="testing",
        database_url="postgresql+asyncpg://postgres:postgres@127.0.0.1:59998/nope",
        redis_url=redis_url,
        db_pool_timeout=1,
        health_check_timeout=0.5,
    )
    down_app = create_app(down_settings)
    async with down_app.router.lifespan_context(down_app):
        async with AsyncClient(
            transport=ASGITransport(app=down_app),
            base_url="http://testserver",
        ) as ac:
            resp_down = await ac.get("/health/ready")
    assert resp_down.status_code == 503
    assert resp_down.json()["status"] == "unavailable"
    assert resp_down.json()["services"]["postgresql"] == "unavailable"
    assert resp_down.json()["services"]["redis"] == "healthy"


@pytest.mark.integration
async def test_redis_timeout_and_shutdown_cleanup() -> None:
    db_url, redis_url = _require_or_skip_test_urls()
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="testing",
        database_url=db_url,
        redis_url=redis_url,
        health_check_timeout=2.0,
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        assert app.state.redis_manager.get_client() is not None
        assert await app.state.redis_manager.ping(timeout_seconds=1.0) == "healthy"
        assert await app.state.redis_manager.ping(timeout_seconds=0.000001) in {
            "healthy",
            "unavailable",
        }
    # After lifespan exit, Redis client must be cleared
    assert app.state.redis_manager._client is None


@pytest.mark.integration
async def test_concurrent_request_context_isolation_with_live_services(
    isolated_app: tuple[Settings, object],
) -> None:
    _, app = isolated_app
    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as ac:
        responses = await asyncio.gather(
            *[ac.get("/health/ready", headers={"X-Request-ID": f"int-req-{i}"}) for i in range(12)]
        )

    for i, resp in enumerate(responses):
        assert resp.status_code == 200
        assert resp.headers["X-Request-ID"] == f"int-req-{i}"
