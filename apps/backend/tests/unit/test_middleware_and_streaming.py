"""Unit tests for streaming-safe middleware, log redaction, and disconnect cleanup."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator

import pytest
import structlog
from app.core.config import Settings
from app.core.logging import configure_logging
from app.main import create_app
from fastapi.responses import StreamingResponse


@pytest.mark.unit
def test_structured_logging_redacts_headers_cookies_and_dsn(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging("INFO", json_logs=True)
    log = structlog.get_logger("test.redaction")
    log.info(
        "sensitive_event",
        authorization="Bearer super-secret-jwt",
        cookie="session=abc123xyz",
        database_url="postgresql+asyncpg://admin:dbpass@host:5432/db",
        connection_hint="postgresql+asyncpg://admin:inlinepass@host:5432/db",
        safe="visible",
    )
    captured = capsys.readouterr().out
    assert "super-secret-jwt" not in captured
    assert "abc123xyz" not in captured
    assert "dbpass" not in captured
    assert "inlinepass" not in captured
    assert "[REDACTED]" in captured
    assert "postgresql+asyncpg://***:***@host:5432/db" in captured
    assert "visible" in captured


@pytest.mark.unit
async def test_streaming_response_is_not_buffered_and_cleans_up_on_disconnect(
    base_settings: Settings,
) -> None:
    app = create_app(base_settings)
    chunks_yielded = 0
    cleanup_called = False
    first_chunk_sent = asyncio.Event()
    gate = asyncio.Event()

    async def event_stream() -> AsyncGenerator[bytes, None]:
        nonlocal chunks_yielded, cleanup_called
        try:
            chunks_yielded += 1
            yield b"data: chunk-1\n\n"
            await gate.wait()
            chunks_yielded += 1
            yield b"data: chunk-2\n\n"
        finally:
            cleanup_called = True

    @app.get("/test/stream")
    async def stream_endpoint() -> StreamingResponse:
        return StreamingResponse(event_stream(), media_type="text/event-stream")

    sent_messages: list[dict[str, object]] = []

    async def receive() -> dict[str, object]:
        await asyncio.sleep(0)
        return {"type": "http.disconnect"}

    async def send(message: dict[str, object]) -> None:
        sent_messages.append(message)
        if message["type"] == "http.response.body" and message.get("body"):
            first_chunk_sent.set()

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/test/stream",
        "raw_path": b"/test/stream",
        "query_string": b"",
        "headers": [(b"x-request-id", b"stream-req-1")],
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }

    async with app.router.lifespan_context(app):
        task = asyncio.create_task(app(scope, receive, send))  # type: ignore[arg-type]
        await asyncio.wait_for(first_chunk_sent.wait(), timeout=2.0)

        # First chunk arrived BEFORE gate was released -> middleware did NOT buffer
        assert chunks_yielded == 1
        start_msg = next(m for m in sent_messages if m["type"] == "http.response.start")
        headers = dict(start_msg["headers"])  # type: ignore[arg-type]
        assert headers[b"x-request-id"] == b"stream-req-1"

        gate.set()
        await asyncio.wait_for(task, timeout=2.0)

    assert cleanup_called is True
