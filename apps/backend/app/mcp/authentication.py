"""Bearer-token authentication middleware and request principal context for /mcp."""

from __future__ import annotations

import contextvars
import json
from typing import Any

import structlog
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.exceptions import AppError, AuthenticationError, get_request_id
from app.infrastructure.database.enums import TokenType
from app.infrastructure.database.session import session_context
from app.modules.identity.exceptions import InvalidTokenError
from app.modules.identity.schemas import AuthPrincipal
from app.modules.identity.service import IdentityService
from app.modules.identity.supabase_auth import SupabaseJWTVerifier
from app.modules.identity.token_service import is_opaque_twiggy_token

logger = structlog.get_logger(__name__)

current_mcp_principal: contextvars.ContextVar[AuthPrincipal | None] = contextvars.ContextVar(
    "current_mcp_principal",
    default=None,
)


def get_current_mcp_principal() -> AuthPrincipal:
    """Return the authenticated principal for the active MCP request."""
    principal = current_mcp_principal.get()
    if principal is None:
        raise AuthenticationError("Authentication is required for MCP tool execution.")
    return principal


async def _send_json_error(
    send: Any,
    *,
    status_code: int,
    error_code: str,
    message: str,
) -> None:
    body = json.dumps(
        {
            "success": False,
            "error": {
                "code": error_code,
                "message": message,
                "retryable": False,
            },
            "request_id": get_request_id(),
        }
    ).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status_code,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"www-authenticate", b"Bearer"),
                (b"cache-control", b"no-store"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class MCPBearerAuthMiddleware:
    """Pure-ASGI authentication gate for /mcp reusing IdentityService opaque token checks."""

    def __init__(
        self,
        asgi_app: Any,
        *,
        host_app: FastAPI,
        settings: Settings,
    ) -> None:
        self.app = asgi_app
        self._host_app = host_app
        self._settings = settings

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        session_factory: async_sessionmaker[AsyncSession] | None = getattr(
            self._host_app.state, "db_session_factory", None
        )
        jwt_verifier: SupabaseJWTVerifier | None = getattr(
            self._host_app.state, "jwt_verifier", None
        )
        if session_factory is None or jwt_verifier is None:
            await _send_json_error(
                send,
                status_code=503,
                error_code="DATABASE_UNAVAILABLE",
                message="Database service is unavailable.",
            )
            return

        auth_header: str | None = None
        for key, val in scope.get("headers", ()):
            if key.lower() == b"authorization":
                auth_header = val.decode("latin1")
                break

        if not auth_header:
            await _send_json_error(
                send,
                status_code=401,
                error_code="AUTHENTICATION_REQUIRED",
                message="Missing Authorization: Bearer <token> header.",
            )
            return

        parts = auth_header.split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            await _send_json_error(
                send,
                status_code=401,
                error_code="INVALID_TOKEN",
                message="Authorization header must use Bearer scheme.",
            )
            return

        raw_token = parts[1].strip()
        if not is_opaque_twiggy_token(raw_token):
            await _send_json_error(
                send,
                status_code=401,
                error_code="INVALID_TOKEN",
                message="MCP endpoint requires a Twiggy MCP or evaluation bearer token.",
            )
            return

        try:
            async with session_context(session_factory) as session:
                identity_svc = IdentityService(
                    session=session,
                    settings=self._settings,
                    jwt_verifier=jwt_verifier,
                )
                principal = await identity_svc.authenticate_opaque_token(
                    raw_token,
                    allowed_types=(TokenType.MCP_BEARER, TokenType.EVAL_BEARER),
                )
        except (AuthenticationError, InvalidTokenError, AppError) as exc:
            await _send_json_error(
                send,
                status_code=exc.status_code,
                error_code=exc.error_code,
                message=exc.message,
            )
            return

        ctx_token = current_mcp_principal.set(principal)
        try:
            await self.app(scope, receive, send)
        finally:
            current_mcp_principal.reset(ctx_token)
