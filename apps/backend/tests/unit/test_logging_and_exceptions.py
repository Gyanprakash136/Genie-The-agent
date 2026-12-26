"""Unit tests for secret redaction, logging, and centralized exception handling."""

from __future__ import annotations

import pytest
from app.core.config import Settings
from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.core.logging import redact_value
from app.main import create_app
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient


@pytest.mark.unit
def test_redact_value_scrubs_credentials_and_sensitive_keys() -> None:
    payload = {
        "database_url": "postgresql+asyncpg://user:my_secret_pw@db.host:5432/twiggy",
        "authorization": "Bearer secret-token-123",
        "nested": {
            "url": "redis://default:redis_pass@cache.host:6379/0",
            "api_key": "sk-12345",
            "safe_field": "ok",
        },
    }
    redacted = redact_value(payload)
    assert redacted["database_url"] == "[REDACTED]"
    assert redacted["authorization"] == "[REDACTED]"
    assert redacted["nested"]["api_key"] == "[REDACTED]"
    assert redacted["nested"]["url"] == "redis://***:***@cache.host:6379/0"
    assert redacted["nested"]["safe_field"] == "ok"


@pytest.mark.unit
async def test_structured_application_exceptions(base_settings: Settings) -> None:
    app: FastAPI = create_app(base_settings)

    @app.get("/test/not-found")
    async def raise_not_found() -> None:
        raise ResourceNotFoundError("Dish D9999 was not found.")

    @app.get("/test/conflict")
    async def raise_conflict() -> None:
        raise ConflictError(
            "Cart belongs to another restaurant.",
            error_code="CART_RESTAURANT_CONFLICT",
        )

    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as ac:
            resp_404 = await ac.get("/test/not-found", headers={"X-Request-ID": "req-404"})
            assert resp_404.status_code == 404
            body_404 = resp_404.json()
            assert body_404 == {
                "success": False,
                "error": {
                    "code": "RESOURCE_NOT_FOUND",
                    "message": "Dish D9999 was not found.",
                    "retryable": False,
                },
                "request_id": "req-404",
            }

            resp_409 = await ac.get("/test/conflict")
            assert resp_409.status_code == 409
            body_409 = resp_409.json()
            assert body_409["success"] is False
            assert body_409["error"]["code"] == "CART_RESTAURANT_CONFLICT"
            assert body_409["request_id"] == resp_409.headers["X-Request-ID"]


@pytest.mark.unit
async def test_unexpected_exception_sanitized(base_settings: Settings) -> None:
    app = create_app(base_settings)

    @app.get("/test/boom")
    async def boom() -> None:
        raise RuntimeError("SELECT * FROM secret_table WHERE password='leaked'")

    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://testserver",
        ) as ac:
            resp = await ac.get("/test/boom", headers={"X-Request-ID": "req-boom"})

    assert resp.status_code == 500
    body = resp.json()
    assert body == {
        "success": False,
        "error": {
            "code": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected internal error occurred.",
            "retryable": False,
        },
        "request_id": "req-boom",
    }
    assert "secret_table" not in resp.text
    assert "leaked" not in resp.text
