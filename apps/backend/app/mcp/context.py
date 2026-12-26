"""Shared execution wrapper for MCP tools: scope check, DB session, and sanitized telemetry."""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable
from typing import TypeVar

import structlog
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.exceptions import AppError, get_request_id
from app.infrastructure.database.enums import ToolExecutionStatus
from app.infrastructure.database.session import session_context
from app.infrastructure.redis.client import RedisClientManager
from app.mcp.authentication import get_current_mcp_principal
from app.mcp.errors import build_mcp_tool_error
from app.modules.conversations.models import ToolExecutionLog
from app.modules.identity.exceptions import InsufficientScopeError
from app.modules.identity.schemas import AuthPrincipal

logger = structlog.get_logger(__name__)
T = TypeVar("T")


class MCPServiceContext:
    """Holds shared backend dependencies injected into MCP tool handlers."""

    def __init__(
        self,
        *,
        settings: Settings,
        host_app: FastAPI,
    ) -> None:
        self.settings = settings
        self._host_app = host_app

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession] | None:
        return getattr(self._host_app.state, "db_session_factory", None)

    @property
    def redis_manager(self) -> RedisClientManager:
        mgr: RedisClientManager | None = getattr(self._host_app.state, "redis_manager", None)
        if mgr is None:
            return RedisClientManager(self.settings)
        return mgr


async def _record_tool_log(
    *,
    session_factory: async_sessionmaker[AsyncSession] | None,
    user_id: uuid.UUID,
    tool_name: str,
    request_id: str,
    status: ToolExecutionStatus,
    duration_ms: int,
    error_code: str | None = None,
) -> None:
    if session_factory is None:
        return
    try:
        async with session_context(session_factory) as log_session:
            log_session.add(
                ToolExecutionLog(
                    id=uuid.uuid4(),
                    conversation_id=None,
                    message_id=None,
                    user_id=user_id,
                    tool_name=tool_name,
                    request_id=request_id,
                    status=status.value,
                    duration_ms=max(0, duration_ms),
                    error_code=error_code,
                )
            )
            await log_session.commit()
    except Exception as exc:
        logger.warning(
            "mcp_tool_telemetry_failed",
            tool_name=tool_name,
            error_type=type(exc).__name__,
        )


async def execute_mcp_tool[T](
    *,
    ctx: MCPServiceContext,
    tool_name: str,
    required_scope: str,
    handler: Callable[[AuthPrincipal, AsyncSession], Awaitable[T]],
) -> T:
    """Authenticate, enforce scope, provide an isolated AsyncSession, and log telemetry."""
    principal = get_current_mcp_principal()
    request_id = get_request_id() or str(uuid.uuid4())
    started = time.perf_counter()

    if not principal.has_scope(required_scope):
        exc = InsufficientScopeError()
        duration_ms = int((time.perf_counter() - started) * 1000)
        await _record_tool_log(
            session_factory=ctx.session_factory,
            user_id=principal.user_id,
            tool_name=tool_name,
            request_id=request_id,
            status=ToolExecutionStatus.DENIED,
            duration_ms=duration_ms,
            error_code=exc.error_code,
        )
        raise build_mcp_tool_error(exc)

    if ctx.session_factory is None:
        raise build_mcp_tool_error(RuntimeError("Database session factory is unavailable."))

    try:
        async with session_context(ctx.session_factory) as session:
            result = await handler(principal, session)
    except AppError as exc:
        duration_ms = int((time.perf_counter() - started) * 1000)
        status = (
            ToolExecutionStatus.DENIED
            if exc.status_code in (401, 403)
            else ToolExecutionStatus.FAILED
        )
        logger.warning(
            "mcp_tool_rejected",
            tool_name=tool_name,
            error_code=exc.error_code,
            duration_ms=duration_ms,
        )
        await _record_tool_log(
            session_factory=ctx.session_factory,
            user_id=principal.user_id,
            tool_name=tool_name,
            request_id=request_id,
            status=status,
            duration_ms=duration_ms,
            error_code=exc.error_code,
        )
        raise build_mcp_tool_error(exc) from exc
    except Exception as exc:
        duration_ms = int((time.perf_counter() - started) * 1000)
        logger.exception("mcp_tool_unexpected_error", tool_name=tool_name)
        await _record_tool_log(
            session_factory=ctx.session_factory,
            user_id=principal.user_id,
            tool_name=tool_name,
            request_id=request_id,
            status=ToolExecutionStatus.FAILED,
            duration_ms=duration_ms,
            error_code=type(exc).__name__,
        )
        raise build_mcp_tool_error(exc) from exc

    duration_ms = int((time.perf_counter() - started) * 1000)
    logger.info("mcp_tool_succeeded", tool_name=tool_name, duration_ms=duration_ms)
    await _record_tool_log(
        session_factory=ctx.session_factory,
        user_id=principal.user_id,
        tool_name=tool_name,
        request_id=request_id,
        status=ToolExecutionStatus.SUCCEEDED,
        duration_ms=duration_ms,
    )
    return result
