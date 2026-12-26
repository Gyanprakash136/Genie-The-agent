"""Streaming-safe ASGI middleware for request tracing, logging, and security headers."""

from __future__ import annotations

import re
import time
import uuid

import structlog
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.exceptions import correlation_id_ctx, request_id_ctx

logger = structlog.get_logger(__name__)

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")

_SECURITY_HEADERS: list[tuple[bytes, bytes]] = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"x-xss-protection", b"0"),
]


def _extract_header(headers: list[tuple[bytes, bytes]], name: bytes) -> str | None:
    target = name.lower()
    for header_name, header_value in headers:
        if header_name.lower() == target:
            return header_value.decode("latin-1").strip()
    return None


def _validate_identifier(candidate: str | None) -> str | None:
    if candidate and _SAFE_ID_RE.match(candidate):
        return candidate
    return None


class RequestContextMiddleware:
    """Pure ASGI middleware that binds request/correlation IDs without buffering bodies."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers: list[tuple[bytes, bytes]] = scope.get("headers", [])
        incoming_request_id = _validate_identifier(_extract_header(headers, b"x-request-id"))
        request_id = incoming_request_id or uuid.uuid4().hex

        incoming_correlation_id = _validate_identifier(
            _extract_header(headers, b"x-correlation-id")
        )
        correlation_id = incoming_correlation_id or request_id

        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        state["correlation_id"] = correlation_id

        req_token = request_id_ctx.set(request_id)
        corr_token = correlation_id_ctx.set(correlation_id)
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            correlation_id=correlation_id,
        )

        start = time.monotonic()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                raw_headers: list[tuple[bytes, bytes]] = list(message.get("headers", []))
                raw_headers.append((b"x-request-id", request_id.encode("ascii")))
                raw_headers.extend(_SECURITY_HEADERS)
                message["headers"] = raw_headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration_ms = round((time.monotonic() - start) * 1000, 2)
            route = scope.get("route")
            route_path = getattr(route, "path", None) or scope.get("path", "")
            logger.info(
                "http_request",
                method=scope.get("method", ""),
                route=route_path,
                status_code=status_code,
                duration_ms=duration_ms,
            )
            structlog.contextvars.unbind_contextvars("request_id", "correlation_id")
            request_id_ctx.reset(req_token)
            correlation_id_ctx.reset(corr_token)
