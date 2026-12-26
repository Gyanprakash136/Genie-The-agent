"""Small deterministic renderers for commerce-backed conversational responses."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pydantic import ValidationError

from app.mcp.schemas import GetMenuOutput, SearchRestaurantsOutput, TrackOrderOutput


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


_UNGROUNDED_CLAIM_RE = re.compile(
    r"(?:₹|\brs\.?\s*\d|\binr\s*\d|\b[RD]\d{3,4}\b|\border\s+(?:has\s+been\s+|is\s+)?placed\b)",
    re.IGNORECASE,
)


_SAFE_CLARIFICATION_RE = re.compile(
    r"^(?:which|what) (?:cuisine|dish|meal|food|restaurant|dietary restrictions?|allergens?) "
    r"(?:would you (?:like|prefer)|do you (?:want|prefer|have)|"
    r"are you (?:in the mood for|looking for))\?$",
    re.IGNORECASE,
)


def sanitize_ungrounded_prose(text: str) -> str:
    """Allow a bounded non-factual question when no verified commerce result exists."""
    cleaned = text.strip()
    if not cleaned:
        return "What cuisine or dish would you like me to search for?"
    if not _UNGROUNDED_CLAIM_RE.search(cleaned) and _SAFE_CLARIFICATION_RE.fullmatch(cleaned):
        return cleaned
    return (
        "I can only share verified dishes, prices, and order statuses from live results. "
        "What cuisine or dish would you like me to search for?"
    )


def render_recommendations_response(verified: SearchRestaurantsOutput) -> str:
    """Render factual dish, restaurant, price, and ETA lines from verified search results."""
    if not verified.results:
        return "I couldn't find a matching dish. Try changing your search."
    lines = []
    for item in verified.results[:5]:
        allergens = (
            ", ".join(item.declared_allergens) or "none listed"
            if item.declared_allergens is not None
            else "unknown"
        )
        lines.append(
            f"- {item.dish_name} ({item.dish_id}) — {item.restaurant_name}, "
            f"₹{item.price_paise // 100}.{item.price_paise % 100:02d}, "
            f"ETA ~{item.estimated_eta_minutes} min; {item.dietary_category}; "
            f"listed allergens: {allergens}"
        )
    return (
        "Here are the top matching options:\n"
        + "\n".join(lines)
        + "\nListed allergens do not guarantee the absence of cross-contact."
    )
