"""Official MCP SDK Streamable HTTP client adapter for Genie agent."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import httpx
from app.core.exceptions import AppError
from fastapi import status
from mcp.client.streamable_http import streamable_http_client

from mcp import ClientSession


class MCPTransportError(AppError):
    status_code = status.HTTP_502_BAD_GATEWAY
    error_code = "MCP_TRANSPORT_ERROR"
    default_message = "Unable to communicate with the Twiggy MCP commerce server."
    retryable = True


@dataclass(frozen=True, slots=True)
class DiscoveredMCPTool:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True, slots=True)
class MCPCallOutcome:
    tool_name: str
    is_error: bool
    data: dict[str, Any]
    error_code: str | None = None
    error_message: str | None = None


def _extract_outcome(tool_name: str, result: Any) -> MCPCallOutcome:
    is_error = bool(getattr(result, "is_error", False))
    structured = getattr(result, "structured_content", None)
    if isinstance(structured, dict) and not is_error:
        return MCPCallOutcome(tool_name=tool_name, is_error=False, data=dict(structured))

    content = getattr(result, "content", None) or []
    raw_text = ""
    if content:
        raw_text = str(getattr(content[0], "text", "") or "")

    parsed: dict[str, Any] = {}
    if raw_text:
        try:
            loaded = json.loads(raw_text)
            if isinstance(loaded, dict):
                parsed = loaded
        except json.JSONDecodeError:
            parsed = {"raw": raw_text}

    if is_error:
        raw_err = parsed.get("error")
        err_obj: dict[str, Any] = raw_err if isinstance(raw_err, dict) else {}
        return MCPCallOutcome(
            tool_name=tool_name,
            is_error=True,
            data=parsed,
            error_code=str(err_obj.get("code") or "TOOL_EXECUTION_ERROR"),
            error_message=str(err_obj.get("message") or raw_text or "Tool execution failed."),
        )
    return MCPCallOutcome(tool_name=tool_name, is_error=False, data=parsed)


class GenieMCPClient:
    """Connects to /mcp over Streamable HTTP using user-scoped bearer tokens."""

    def __init__(
        self,
        *,
        mcp_url: str,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._mcp_url = mcp_url
        self._timeout_seconds = timeout_seconds

    async def discover_tools(self, *, bearer_token: str) -> list[DiscoveredMCPTool]:
        try:
            async with (
                httpx.AsyncClient(
                    headers={"Authorization": f"Bearer {bearer_token}"},
                    timeout=self._timeout_seconds,
                ) as http_c,
                streamable_http_client(
                    self._mcp_url,
                    http_client=http_c,  # type: ignore[arg-type]
                ) as (rs, ws),
                ClientSession(rs, ws) as session,
            ):
                await session.initialize()
                tools_res = await session.list_tools()
                return [
                    DiscoveredMCPTool(
                        name=t.name,
                        description=t.description or "",
                        input_schema=dict(t.input_schema or {"type": "object", "properties": {}}),
                    )
                    for t in tools_res.tools
                ]
        except Exception as exc:
            raise MCPTransportError() from exc

    async def call_tool(
        self,
        *,
        bearer_token: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> MCPCallOutcome:
        try:
            async with (
                httpx.AsyncClient(
                    headers={"Authorization": f"Bearer {bearer_token}"},
                    timeout=self._timeout_seconds,
                ) as http_c,
                streamable_http_client(
                    self._mcp_url,
                    http_client=http_c,  # type: ignore[arg-type]
                ) as (rs, ws),
                ClientSession(rs, ws) as session,
            ):
                await session.initialize()
                result = await session.call_tool(tool_name, arguments)
                return _extract_outcome(tool_name, result)
        except Exception as exc:
            raise MCPTransportError() from exc
