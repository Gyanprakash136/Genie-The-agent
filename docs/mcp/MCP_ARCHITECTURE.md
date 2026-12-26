# MCP Server Architecture

## Overview
- **Endpoint:** `/mcp` (exact route on the FastAPI host, no `/mcp/mcp` or trailing-slash redirects)
- **SDK & Transport:** Official MCP Python SDK `mcp==2.4.1` (`MCPServer`) configured with `stateless_http=True`, `json_response=False`, and `TransportSecuritySettings` (DNS-rebinding protection enabled).
- **Lifecycle:** `MCPServer.streamable_http_app` session manager runs inside a dedicated task managed by `create_lifespan` (`app/core/lifespan.py`), ensuring clean startup and shutdown.
- **Delegation:** All 11 MCP tools are thin adapters that validate Pydantic inputs, enforce scopes via `execute_mcp_tool`, open an independent `AsyncSession`, and delegate to the shared commerce services (`SearchService`, `CatalogueService`, `CartService`, `CheckoutService`, `OrderService`).
- **Observability:** Every tool invocation writes a sanitized `ToolExecutionLog` row (`conversation_id=None`, `message_id=None`) in a separate short session without leaking bearer tokens or confirmation secrets.
