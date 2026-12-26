"""Small deterministic renderers for commerce-backed conversational responses."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pydantic import ValidationError

from app.mcp.schemas import GetMenuOutput, TrackOrderOutput


class ResponseKind(StrEnum):
    MENU = "menu"
    CART = "cart"
    ORDER_STATUS = "order_status"
    RECOVERABLE_ERROR = "recoverable_error"


@dataclass(frozen=True, slots=True)
class GroundedResponse:
    kind: ResponseKind
    text: str


def render_tool_response(tool_name: str, data: dict[str, Any]) -> GroundedResponse | None:
    """Render only allowlisted fields from typed MCP output, never model prose."""
    if tool_name == "view_cart" and isinstance(data.get("items"), list):
        text = (
            "Your cart is empty."
            if not data["items"]
            else "Your current cart is shown in the cart panel."
        )
        return GroundedResponse(ResponseKind.CART, text)
    try:
        if tool_name == "get_menu":
            menu = GetMenuOutput.model_validate(data)
            if not menu.is_open:
                return GroundedResponse(ResponseKind.MENU, "This restaurant is currently closed.")
            if not menu.items:
                return GroundedResponse(ResponseKind.MENU, "No matching menu items were found.")
            lines = [
                f"{item.name} ({item.dish_id}): "
                f"₹{item.price_paise // 100}.{item.price_paise % 100:02d}"
                for item in menu.items[:8]
            ]
            return GroundedResponse(
                ResponseKind.MENU, "Menu for " + menu.restaurant_name + ":\n" + "\n".join(lines)
            )
        if tool_name == "track_order":
            order = TrackOrderOutput.model_validate(data)
            if order.status.lower() not in {
                "placed",
                "accepted",
                "preparing",
                "out_for_delivery",
                "delivered",
                "cancelled",
            }:
                raise ValueError("Unknown order status")
            return GroundedResponse(
                ResponseKind.ORDER_STATUS,
                f"Order {order.order_number} is {order.status.replace('_', ' ').lower()}. "
                f"Estimated delivery: {order.estimated_eta_minutes} minutes.",
            )
    except (ValidationError, ValueError):
        return GroundedResponse(
            ResponseKind.RECOVERABLE_ERROR, "I couldn't verify that result. Please try again."
        )
    return None
