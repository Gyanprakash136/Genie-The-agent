#!/usr/bin/env python3
"""Read-only evaluator-token/MCP discovery smoke test using the official MCP SDK."""

from __future__ import annotations

import argparse
import asyncio

import httpx
from mcp.client.streamable_http import streamable_http_client

from mcp import ClientSession

EXPECTED = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
    "set_order_constraints",
    "update_cart_item",
    "remove_from_cart",
}


async def main(base: str) -> None:
    async with httpx.AsyncClient(timeout=30) as http:
        response = await http.post(
            f"{base}/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
        )
        response.raise_for_status()
        token = response.json()["token"]
    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30) as auth:
        async with streamable_http_client(f"{base}/mcp", http_client=auth) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                names = {tool.name for tool in (await session.list_tools()).tools}
                if names != EXPECTED:
                    raise RuntimeError(
                        f"tool mismatch: missing={sorted(EXPECTED - names)}, "
                        f"unexpected={sorted(names - EXPECTED)}"
                    )
                result = await session.call_tool("view_cart", {})
                if result.is_error:
                    raise RuntimeError("view_cart failed")
                print(f"MCP discovery and authenticated view_cart passed ({len(names)} tools).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8000")
    asyncio.run(main(parser.parse_args().base_url.rstrip("/")))
