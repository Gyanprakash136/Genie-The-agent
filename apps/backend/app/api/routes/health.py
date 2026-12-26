"""Liveness and readiness health check endpoints."""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncEngine

from app.api.dependencies import get_app_settings, get_db_engine, get_redis_manager
from app.core.config import Settings
from app.infrastructure.database.engine import DependencyHealth, check_database_health
from app.infrastructure.redis.client import RedisClientManager, RedisHealth

router = APIRouter(prefix="/health", tags=["Health"])


class LiveResponse(BaseModel):
    status: Literal["alive"]


class ReadyServices(BaseModel):
    postgresql: DependencyHealth
    redis: RedisHealth


class ReadyResponse(BaseModel):
    status: Literal["ready", "degraded", "unavailable"]
    services: ReadyServices


@router.get(
    "/live",
    response_model=LiveResponse,
    status_code=status.HTTP_200_OK,
    summary="Liveness probe",
)
async def liveness() -> LiveResponse:
    """Return 200 OK when the application process is alive."""
    return LiveResponse(status="alive")


@router.get(
    "/ready",
    response_model=ReadyResponse,
    summary="Readiness probe",
    responses={
        200: {"description": "Application is ready or running in degraded Redis mode."},
        503: {"description": "PostgreSQL is unavailable or unconfigured."},
    },
)
async def readiness(
    settings: Settings = Depends(get_app_settings),
    db_engine: AsyncEngine | None = Depends(get_db_engine),
    redis_manager: RedisClientManager = Depends(get_redis_manager),
) -> JSONResponse:
    """Check PostgreSQL and Redis connectivity concurrently within bounded timeouts."""
    timeout = settings.health_check_timeout
    pg_status, redis_status = await asyncio.gather(
        check_database_health(db_engine, timeout_seconds=timeout),
        redis_manager.ping(timeout_seconds=timeout),
    )

    if pg_status != "healthy":
        payload = ReadyResponse(
            status="unavailable",
            services=ReadyServices(postgresql=pg_status, redis=redis_status),
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )

    overall_status: Literal["ready", "degraded"] = (
        "ready" if redis_status == "healthy" else "degraded"
    )
    payload = ReadyResponse(
        status=overall_status,
        services=ReadyServices(postgresql=pg_status, redis=redis_status),
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=payload.model_dump(),
    )
