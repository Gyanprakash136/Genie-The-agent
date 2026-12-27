"""Small deterministic renderers for commerce-backed conversational responses."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pydantic import ValidationError

from app.mcp.schemas import (
    CartViewOutput,
    GetMenuOutput,
    McpCartItem,
    SearchRestaurantsOutput,
    TrackOrderOutput,
)


class ResponseKind(StrEnum):
    MENU = "menu"
    CART = "cart"
    ORDER_STATUS = "order_status"
    RECOVERABLE_ERROR = "recoverable_error"


@dataclass(frozen=True, slots=True)
class GroundedResponse:
    kind: ResponseKind
    text: str


def render_checkout_preview(data: dict[str, Any]) -> str | None:
    """Describe only validated preview fields; confirmation credentials stay private."""
    raw_items = data.get("items")
    total = data.get("total_paise")
    if not isinstance(raw_items, list) or not isinstance(total, int) or total < 0:
        return None
    try:
        items = [McpCartItem.model_validate(item) for item in raw_items]
    except ValidationError:
        return None
    if not items:
        return None
    description = ", ".join(f"{item.quantity} x {item.dish_name}" for item in items)
    warning_data = data.get("warnings")
    warnings = (
        [warning for warning in warning_data if isinstance(warning, str)][:5]
        if isinstance(warning_data, list)
        else []
    )
    warning_text = f" Warnings: {'; '.join(warnings)}." if warnings else ""
    extra = (
        " A separate second approval will be required."
        if data.get("requires_additional_approval") is True
        else ""
    )
    return (
        f"Please review your order: {description}. Total: ₹{total // 100}.{total % 100:02d}."
        f"{warning_text}{extra} Would you like me to place this order?"
    )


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
        if tool_name in ("add_to_cart", "update_cart_item", "remove_from_cart"):
            cart = CartViewOutput.model_validate(data)
            if not cart.items:
                return GroundedResponse(ResponseKind.CART, "Your cart is now empty.")
            items = ", ".join(f"{item.quantity} x {item.dish_name}" for item in cart.items)
            total = f"₹{cart.total_paise // 100}.{cart.total_paise % 100:02d}"
            warning = (
                " Some items need attention before checkout."
                if not cart.is_valid_for_checkout
                else ""
            )
            return GroundedResponse(
                ResponseKind.CART, f"Your cart is updated: {items}. Total: {total}.{warning}"
            )
        if tool_name == "get_menu":
            menu = GetMenuOutput.model_validate(data)
            if not menu.is_open:
                return GroundedResponse(ResponseKind.MENU, "This restaurant is currently closed.")
            available = [item for item in menu.items if item.is_available]
            if not available:
                return GroundedResponse(ResponseKind.MENU, "No matching menu items were found.")
            lines = [
                f"{item.name}: ₹{item.price_paise // 100}.{item.price_paise % 100:02d}"
                for item in available[:5]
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
    for index, item in enumerate(verified.results[:5], start=1):
        allergens = (
            ", ".join(item.declared_allergens) or "none listed"
            if item.declared_allergens is not None
            else "unknown"
        )
        lines.append(
            f"{index}. {item.dish_name} — {item.restaurant_name}, "
            f"₹{item.price_paise // 100}.{item.price_paise % 100:02d}, "
            f"ETA ~{item.estimated_eta_minutes} min; {item.dietary_category}; "
            f"rating {item.dish_rating}/5; "
            f"listed allergens: {allergens}"
        )
    return (
        "Here are the top matching options:\n"
        + "\n".join(lines)
        + "\nListed allergens do not guarantee the absence of cross-contact."
    )
