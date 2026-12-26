"""Phase 09 unit tests for MCP tool registry, annotations, error mapping, and schemas."""

from __future__ import annotations

import json

import pytest
from app.core.config import Settings
from app.core.exceptions import ConflictError
from app.mcp.context import MCPServiceContext
from app.mcp.errors import build_mcp_error_result
from app.mcp.server import create_mcp_server
from app.mcp.tools.catalogue import _to_paise
from fastapi import FastAPI

EXPECTED_MCP_TOOLS = {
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


@pytest.mark.unit
async def test_mcp_server_registers_exact_eleven_tools_and_annotations() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    app = FastAPI()
    ctx = MCPServiceContext(settings=settings, host_app=app)
    mcp = create_mcp_server(ctx)

    tools = await mcp.list_tools()
    tool_names = {t.name for t in tools}
    assert tool_names == EXPECTED_MCP_TOOLS
    assert len(tools) == 11

    by_name = {t.name: t for t in tools}
    for ro_name in ("search_restaurants", "get_menu", "view_cart", "track_order"):
        assert by_name[ro_name].annotations is not None
        assert by_name[ro_name].annotations.read_only_hint is True

    # preview_order creates a confirmation, so it must NOT be marked read_only_hint=True
    assert by_name["preview_order"].annotations is not None
    assert by_name["preview_order"].annotations.read_only_hint is False

    # Destructive hints
    assert by_name["remove_from_cart"].annotations is not None
    assert by_name["remove_from_cart"].annotations.destructive_hint is True
    assert by_name["cancel_order"].annotations is not None
    assert by_name["cancel_order"].annotations.destructive_hint is True


@pytest.mark.unit
def test_mcp_error_mapping_and_inr_conversion() -> None:
    domain_exc = ConflictError("Restaurant is closed.")
    domain_exc.error_code = "RESTAURANT_CLOSED"
    res = build_mcp_error_result(domain_exc)
    assert res.is_error is True
    payload = json.loads(res.content[0].text)  # type: ignore[union-attr]
    assert payload["error"]["code"] == "RESTAURANT_CLOSED"

    unhandled_res = build_mcp_error_result(RuntimeError("secret_db_password=123"))
    assert unhandled_res.is_error is True
    unhandled_payload = json.loads(unhandled_res.content[0].text)  # type: ignore[union-attr]
    assert unhandled_payload["error"]["code"] == "INTERNAL_ERROR"
    assert "secret_db_password" not in unhandled_payload["error"]["message"]

    assert _to_paise(300) == 30000
    assert _to_paise(199.99) == 19999
    assert _to_paise(None) is None
