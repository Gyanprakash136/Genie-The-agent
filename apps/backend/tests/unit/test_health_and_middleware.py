"""Unit tests for health endpoints, request IDs, concurrency, and CORS."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest
from app.core.config import Settings
from app.main import create_app
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient


@pytest.mark.unit
async def test_liveness_endpoint(client: AsyncClient) -> None:
    response = await client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}
    assert "x-request-id" in response.headers
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.unit
async def test_readiness_with_unconfigured_dependencies(client: AsyncClient) -> None:
    response = await client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "services": {
            "postgresql": "unconfigured",
            "redis": "unconfigured",
        },
    }


@pytest.mark.unit
async def test_readiness_all_healthy(
    base_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app(base_settings)
    monkeypatch.setattr(
        "app.api.routes.health.check_database_health",
        AsyncMock(return_value="healthy"),
    )

    async with app.router.lifespan_context(app):
        app.state.redis_manager.ping = AsyncMock(return_value="healthy")
        async with AsyncClient(
            transport=ASGITransport(app=app),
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


@pytest.mark.unit
async def test_readiness_degraded_when_redis_unavailable(
    base_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app(base_settings)
    monkeypatch.setattr(
        "app.api.routes.health.check_database_health",
        AsyncMock(return_value="healthy"),
    )

    async with app.router.lifespan_context(app):
        app.state.redis_manager.ping = AsyncMock(return_value="unavailable")
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as ac:
            response = await ac.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "degraded",
        "services": {
            "postgresql": "healthy",
            "redis": "unavailable",
        },
    }


@pytest.mark.unit
async def test_readiness_unavailable_when_postgres_unavailable(
    base_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app(base_settings)
    monkeypatch.setattr(
        "app.api.routes.health.check_database_health",
        AsyncMock(return_value="unavailable"),
    )

    async with app.router.lifespan_context(app):
        app.state.redis_manager.ping = AsyncMock(return_value="healthy")
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as ac:
            response = await ac.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "services": {
            "postgresql": "unavailable",
            "redis": "healthy",
        },
    }


@pytest.mark.unit
async def test_request_id_generation_and_propagation(client: AsyncClient) -> None:
    generated = await client.get("/health/live")
    assert generated.headers["X-Request-ID"]

    propagated = await client.get(
        "/health/live",
        headers={"X-Request-ID": "custom-trace-123"},
    )
    assert propagated.headers["X-Request-ID"] == "custom-trace-123"

    invalid_replaced = await client.get(
        "/health/live",
        headers={"X-Request-ID": "invalid id with spaces!@#"},
    )
    assert invalid_replaced.headers["X-Request-ID"] != "invalid id with spaces!@#"


@pytest.mark.unit
async def test_concurrent_request_id_isolation(base_settings: Settings) -> None:
    app: FastAPI = create_app(base_settings)

    @app.get("/test/slow")
    async def slow_echo() -> dict[str, str]:
        await asyncio.sleep(0.01)
        from app.core.exceptions import get_request_id

        return {"request_id": get_request_id() or ""}

    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as ac:
            responses = await asyncio.gather(
                *[
                    ac.get("/test/slow", headers={"X-Request-ID": f"concurrent-{i}"})
                    for i in range(15)
                ]
            )

    for i, resp in enumerate(responses):
        assert resp.status_code == 200
        assert resp.headers["X-Request-ID"] == f"concurrent-{i}"
        assert resp.json()["request_id"] == f"concurrent-{i}"


@pytest.mark.unit
async def test_cors_behavior(client: AsyncClient) -> None:
    allowed = await client.options(
        "/health/live",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    disallowed = await client.options(
        "/health/live",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert disallowed.headers.get("access-control-allow-origin") is None
