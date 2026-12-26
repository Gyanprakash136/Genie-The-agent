"""Strict MCP tool allowlist, schema caching, and state-aware tool authorization."""

from __future__ import annotations

import time
from enum import StrEnum

from app.infrastructure.llm.schemas import LLMToolDefinition
from app.infrastructure.mcp.client import DiscoveredMCPTool, GenieMCPClient

ALLOWED_MCP_TOOLS: frozenset[str] = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "set_order_constraints",
        "add_to_cart",
        "view_cart",
        "update_cart_item",
        "remove_from_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
)


class AgentState(StrEnum):
    IDLE = "IDLE"
    UNDERSTANDING = "UNDERSTANDING"
    AWAITING_CLARIFICATION = "AWAITING_CLARIFICATION"
    SEARCHING = "SEARCHING"
    RECOMMENDING = "RECOMMENDING"
    CART_EDITING = "CART_EDITING"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    AWAITING_SECOND_APPROVAL = "AWAITING_SECOND_APPROVAL"
    ORDER_PLACED = "ORDER_PLACED"
    TRACKING = "TRACKING"
    ERROR = "ERROR"


_STATE_PERMITTED_TOOLS: dict[AgentState, frozenset[str]] = {
    AgentState.IDLE: frozenset(
        {
            "set_order_constraints",
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart",
            "update_cart_item",
            "remove_from_cart",
            "preview_order",
            "track_order",
            "cancel_order",
        }
    ),
    AgentState.UNDERSTANDING: frozenset(
        {
            "set_order_constraints",
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart",
            "update_cart_item",
            "remove_from_cart",
            "preview_order",
            "track_order",
            "cancel_order",
        }
    ),
    AgentState.AWAITING_CLARIFICATION: frozenset(
        {
            "set_order_constraints",
            "search_restaurants",
            "get_menu",
            "view_cart",
            "add_to_cart",
            "track_order",
            "cancel_order",
        }
    ),
    AgentState.SEARCHING: frozenset(
        {
            "set_order_constraints",
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart",
            "track_order",
        }
    ),
    AgentState.RECOMMENDING: frozenset(
        {
            "set_order_constraints",
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart",
            "update_cart_item",
            "remove_from_cart",
            "preview_order",
            "track_order",
        }
    ),
    AgentState.CART_EDITING: frozenset(
        {
            "set_order_constraints",
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart",
            "update_cart_item",
            "remove_from_cart",
            "preview_order",
        }
    ),
    AgentState.AWAITING_CONFIRMATION: frozenset(
        {
            "view_cart",
            "set_order_constraints",
            "add_to_cart",
            "update_cart_item",
            "remove_from_cart",
            "preview_order",
        }
    ),
    AgentState.AWAITING_SECOND_APPROVAL: frozenset(
        {
            "view_cart",
            "track_order",
        }
    ),
    AgentState.ORDER_PLACED: frozenset(
        {
            "track_order",
            "cancel_order",
            "search_restaurants",
            "view_cart",
        }
    ),
    AgentState.TRACKING: frozenset(
        {
            "track_order",
            "cancel_order",
            "search_restaurants",
            "view_cart",
        }
    ),
    AgentState.ERROR: frozenset(
        {
            "view_cart",
            "search_restaurants",
            "track_order",
        }
    ),
}


def permitted_tools_for_state(state: AgentState) -> frozenset[str]:
    """Return the set of MCP tools permitted for the given conversation state."""
    return _STATE_PERMITTED_TOOLS[state]


def is_tool_permitted(tool_name: str, state: AgentState) -> bool:
    """Validate that tool_name is in the strict allowlist and allowed in state."""
    return tool_name in ALLOWED_MCP_TOOLS and tool_name in _STATE_PERMITTED_TOOLS[state]


class MCPToolRegistry:
    """Discovers, validates, and caches MCP tool schemas with bounded TTL."""

    def __init__(self, *, mcp_client: GenieMCPClient, cache_ttl_seconds: float = 300.0) -> None:
        self._client = mcp_client
        self._ttl = cache_ttl_seconds
        self._cached_tools: dict[str, LLMToolDefinition] = {}
        self._cached_at: float = 0.0

    async def get_tools_for_state(
        self,
        *,
        bearer_token: str,
        state: AgentState,
    ) -> list[LLMToolDefinition]:
        now = time.monotonic()
        if not self._cached_tools or (now - self._cached_at) > self._ttl:
            discovered: list[DiscoveredMCPTool] = await self._client.discover_tools(
                bearer_token=bearer_token
            )
            self._cached_tools = {
                t.name: LLMToolDefinition(
                    name=t.name,
                    description=(
                        t.description.strip().splitlines()[0].strip() if t.description else ""
                    ),
                    parameters=t.input_schema,
                )
                for t in discovered
                if t.name in ALLOWED_MCP_TOOLS
            }
            self._cached_at = now

        permitted = permitted_tools_for_state(state)
        return [tool_def for name, tool_def in self._cached_tools.items() if name in permitted]
