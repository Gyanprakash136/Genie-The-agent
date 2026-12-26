"""Error mapping from commerce domain exceptions to MCP ToolError and CallToolResult."""

from __future__ import annotations

import json

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent

from app.core.exceptions import AppError, get_request_id


def format_mcp_error_json(exc: Exception) -> str:
    """Format a domain or unexpected exception as a safe, structured JSON error string."""
    if isinstance(exc, AppError):
        payload: dict[str, object] = {
            "error": {
                "code": exc.error_code,
                "message": exc.message,
                "retryable": exc.retryable,
                "details": exc.details,
            },
            "request_id": get_request_id(),
        }
    else:
        payload = {
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "An unexpected error occurred while executing the tool.",
                "retryable": False,
                "details": None,
            },
            "request_id": get_request_id(),
        }
    return json.dumps(payload, separators=(",", ":"), default=str)


def build_mcp_tool_error(exc: Exception) -> ToolError:
    """Create an MCP ToolError carrying a structured JSON payload."""
    return ToolError(format_mcp_error_json(exc))


def build_mcp_error_result(exc: Exception) -> CallToolResult:
    """Convert a domain exception into a structured MCP CallToolResult(isError=True)."""
    return CallToolResult(
        isError=True,
        content=[TextContent(type="text", text=format_mcp_error_json(exc))],
    )
