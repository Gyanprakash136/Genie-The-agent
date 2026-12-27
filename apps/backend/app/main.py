"""FastAPI application factory and default ASGI entrypoint."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.routing import Route

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.lifespan import create_lifespan
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.mcp.server import build_mcp_asgi_app


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    resolved_settings = settings or get_settings()

    configure_logging(
        log_level=resolved_settings.log_level,
        json_logs=resolved_settings.is_production,
    )

    docs_url = "/docs" if resolved_settings.expose_docs else None
    redoc_url = "/redoc" if resolved_settings.expose_docs else None
    openapi_url = "/openapi.json" if resolved_settings.expose_docs else None

    app = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        debug=resolved_settings.debug,
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=create_lifespan(resolved_settings),
    )

    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Correlation-ID"],
        expose_headers=["X-Request-ID"],
    )

    register_exception_handlers(app)
    app.include_router(api_router)

    mcp_server, mcp_asgi_app = build_mcp_asgi_app(settings=resolved_settings, host_app=app)
    app.state.mcp_server = mcp_server
    app.router.routes.append(
        Route(
            "/mcp",
            endpoint=mcp_asgi_app,
            methods=["GET", "POST", "DELETE"],
            include_in_schema=False,
        )
    )

    return app


app = create_app()
