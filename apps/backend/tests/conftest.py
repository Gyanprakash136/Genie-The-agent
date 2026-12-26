"""Shared pytest fixtures for unit and integration tests."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator

import pytest
from app.core.config import Settings
from app.main import create_app
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sse_starlette.sse import _shutdown_watcher


@pytest.fixture(autouse=True)
async def close_sse_shutdown_watcher() -> AsyncGenerator[None, None]:
    """Cancel the SDK's per-loop polling watcher before pytest closes that loop."""
    yield
    watchers = [
        task
        for task in asyncio.all_tasks()
        if getattr(task.get_coro(), "cr_code", None) is _shutdown_watcher.__code__
    ]
    for task in watchers:
        task.cancel()
    if watchers:
        await asyncio.gather(*watchers, return_exceptions=True)


@pytest.fixture
def base_settings() -> Settings:
    """Return isolated testing settings with no external dependencies configured."""
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="testing",
        debug=False,
        database_url=None,
        redis_url=None,
        cors_origins=["http://localhost:5173"],
    )


@pytest.fixture
def test_app(base_settings: Settings) -> FastAPI:
    """Create a fresh FastAPI application instance for testing."""
    return create_app(base_settings)


@pytest.fixture
async def client(test_app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    """Yield an async HTTPX client bound to the test FastAPI app with lifespan."""
    async with test_app.router.lifespan_context(test_app):
        transport = ASGITransport(app=test_app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
            yield ac
