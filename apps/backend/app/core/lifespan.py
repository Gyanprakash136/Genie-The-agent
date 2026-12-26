"""Application lifespan management for shared database, Redis, HTTP, and auth resources."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import httpx
import structlog
from fastapi import FastAPI

from app.agent.confirmation_gate import ConfirmationSecretStore
from app.agent.tool_registry import MCPToolRegistry
from app.core.config import Settings
from app.infrastructure.database.engine import create_db_engine, dispose_db_engine
from app.infrastructure.database.session import create_session_factory
from app.infrastructure.mcp.client import GenieMCPClient
from app.infrastructure.redis.client import RedisClientManager
from app.infrastructure.redis.rate_limiter import RateLimiter
from app.modules.identity.supabase_auth import SupabaseJWTVerifier
from app.workers.order_simulator import OrderSimulatorWorker
from app.workers.outbox_worker import OutboxWorker

logger = structlog.get_logger(__name__)


def create_lifespan(
    settings: Settings,
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    """Build a FastAPI lifespan context manager bound to the given settings."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        db_engine = create_db_engine(settings)
        session_factory = create_session_factory(db_engine) if db_engine is not None else None
        redis_manager = RedisClientManager(settings)
        http_client = httpx.AsyncClient(timeout=settings.supabase_jwks_timeout_seconds)
        jwt_verifier = SupabaseJWTVerifier(settings, http_client=http_client)
        rate_limiter = RateLimiter(redis_manager)

        simulator_worker: OrderSimulatorWorker | None = None
        outbox_worker: OutboxWorker | None = None

        if session_factory is not None and settings.order_simulator_enabled:
            simulator_worker = OrderSimulatorWorker(
                session_factory=session_factory,
                settings=settings,
            )
            simulator_worker.start()

        if session_factory is not None and settings.outbox_worker_enabled:
            outbox_worker = OutboxWorker(
                session_factory=session_factory,
                settings=settings,
                redis_manager=redis_manager,
            )
            outbox_worker.start()

        app.state.settings = settings
        app.state.db_engine = db_engine
        app.state.db_session_factory = session_factory
        app.state.redis_manager = redis_manager
        app.state.http_client = http_client
        app.state.jwt_verifier = jwt_verifier
        app.state.rate_limiter = rate_limiter
        app.state.order_simulator_worker = simulator_worker
        app.state.outbox_worker = outbox_worker
        mcp_client = GenieMCPClient(mcp_url=settings.genie_mcp_url)
        app.state.genie_mcp_client = mcp_client
        app.state.agent_tool_registry = MCPToolRegistry(mcp_client=mcp_client)
        app.state.agent_secret_store = ConfirmationSecretStore()

        logger.info("application_startup", **settings.safe_summary())

        mcp_server = getattr(app.state, "mcp_server", None)
        mcp_stop_event: asyncio.Event | None = None
        mcp_task: asyncio.Task[None] | None = None

        if mcp_server is not None:
            mcp_started = asyncio.Event()
            mcp_stop_event = asyncio.Event()

            async def _run_mcp_session_manager() -> None:
                async with mcp_server.session_manager.run():
                    mcp_started.set()
                    await mcp_stop_event.wait()

            mcp_task = asyncio.create_task(_run_mcp_session_manager(), name="mcp-session-manager")
            await mcp_started.wait()

        try:
            yield
        finally:
            if mcp_stop_event is not None and mcp_task is not None:
                mcp_stop_event.set()
                with contextlib.suppress(asyncio.CancelledError):
                    await mcp_task
            if outbox_worker is not None:
                await outbox_worker.stop()
            if simulator_worker is not None:
                await simulator_worker.stop()
            await http_client.aclose()
            await redis_manager.close()
            await dispose_db_engine(db_engine)
            logger.info("application_shutdown")

    return lifespan
