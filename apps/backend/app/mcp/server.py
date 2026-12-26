"""Twiggy Genie MCPServer factory and Streamable HTTP ASGI mounting."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from app.core.config import Settings
from app.mcp.authentication import MCPBearerAuthMiddleware
from app.mcp.context import MCPServiceContext
from app.mcp.tools.cart import register_cart_tools
from app.mcp.tools.catalogue import register_catalogue_tools
from app.mcp.tools.checkout import register_checkout_tools
from app.mcp.tools.orders import register_order_tools


def create_mcp_server(ctx: MCPServiceContext) -> MCPServer:
    """Create the Twiggy Genie MCPServer and register all 11 approved commerce tools."""
    mcp = MCPServer(
        name="twiggy-genie-mcp",
        title="Twiggy Genie Commerce MCP Server",
        version=ctx.settings.app_version,
        instructions=(
            "Authenticated food ordering tools for Twiggy Genie. Always respect dietary, "
            "allergen, budget, and confirmation requirements."
        ),
        debug=ctx.settings.debug,
        log_level=ctx.settings.log_level,
    )
    register_catalogue_tools(mcp, ctx)
    register_cart_tools(mcp, ctx)
    register_checkout_tools(mcp, ctx)
    register_order_tools(mcp, ctx)
    return mcp


def build_mcp_asgi_app(
    *,
    settings: Settings,
    host_app: FastAPI,
) -> tuple[MCPServer, Any]:
    """Build the stateless Streamable HTTP ASGI app wrapped in MCPBearerAuthMiddleware."""
    ctx = MCPServiceContext(settings=settings, host_app=host_app)
    mcp = create_mcp_server(ctx)

    allowed_hosts = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    for host in settings.trusted_hosts:
        if host != "*" and host not in allowed_hosts:
            allowed_hosts.append(host)
    if settings.is_testing:
        allowed_hosts.append("test")

    allowed_origins = [*list(settings.cors_origins), "http://localhost:*", "http://127.0.0.1:*"]
    if settings.is_testing:
        allowed_origins.append("http://test")

    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    )

    starlette_app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=False,
        transport_security=transport_security,
    )
    authed_app = MCPBearerAuthMiddleware(
        starlette_app,
        host_app=host_app,
        settings=settings,
    )
    return mcp, authed_app
