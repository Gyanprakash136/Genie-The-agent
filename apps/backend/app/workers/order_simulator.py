"""Background worker for durable simulated order lifecycle progression."""

from __future__ import annotations

import asyncio
import contextlib

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.infrastructure.database.session import session_context
from app.modules.orders.simulator import process_due_order_transitions

logger = structlog.get_logger(__name__)


class OrderSimulatorWorker:
    """Managed asynchronous worker polling due order transitions."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    async def run_once(self) -> int:
        async with session_context(self._session_factory) as session:
            return await process_due_order_transitions(session, self._settings)

    async def _loop(self) -> None:
        logger.info("order_simulator_worker_started")
        while not self._stop_event.is_set():
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "order_simulator_iteration_failed",
                    error_type=type(exc).__name__,
                )
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self._settings.simulator_poll_interval_seconds,
                )
        logger.info("order_simulator_worker_stopped")

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop(), name="order-simulator-worker")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
