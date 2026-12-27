"""Conservative routes for explicit read-only requests, with LLM fallback."""

import re
from enum import StrEnum


class Intent(StrEnum):
    FOOD_DISCOVERY = "food_discovery"
    RESTAURANT_DISCOVERY = "restaurant_discovery"
    MENU_EXPLORATION = "menu_exploration"
    CART_INSPECTION = "cart_inspection"
    CART_ADD = "cart_add"
    CART_UPDATE = "cart_update"
    CART_REMOVE = "cart_remove"
    CART_REPLACE = "cart_replace"
    CHECKOUT_PREVIEW = "checkout_preview"
    CHECKOUT_CONFIRMATION = "checkout_confirmation"
    CHECKOUT_DECLINE = "checkout_decline"
    ORDER_TRACKING = "order_tracking"
    ORDER_CANCELLATION = "order_cancellation"
    CLARIFICATION = "clarification"
    DEFER = "defer"


_FOOD = re.compile(
    r"^(?:find|search for|show me|suggest|recommend)\s+"
    r"(?:(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\s+portions?\s+of\s+)?"
    r"(?:(?:vegetarian|veg|jain|eggetarian)\s+)?"
    r"(?P<dish>food|meals?|dishes?|desserts?|something sweet|[a-z]{3,24})"
    r"(?:\s+(?:under|below|less than|up to|at most)\s*(?:₹|rs\.?\s*|inr\s*)?\d+(?:\.\d{1,2})?)?"
    r"(?:\s*,?\s*(?:no|without)\s+(?:peanuts?|dairy|gluten|soy|eggs?|shellfish))?"
    r"[.!?]?$",
    re.I,
)
_DISH_WITH_BUDGET = re.compile(
    r"^(?P<dish>[a-z]{3,24})\s+(?:under|below|less than|up to|at most)\s*"
    r"(?:₹|rs\.?\s*|inr\s*)?\d+(?:\.\d{1,2})?[.!?]?$",
    re.I,
)
_MEAL_WITH_BUDGET = re.compile(
    r"^(?:(?:vegetarian|veg|jain|eggetarian)\s+)?(?:dinner|lunch|breakfast|meal|food)\s+"
    r"(?:under|below|less than|up to|at most)\s*(?:₹|rs\.?\s*|inr\s*)?\d+(?:\.\d{1,2})?"
    r"(?:\s*,?\s*(?:no|without)\s+(?:peanuts?|dairy|gluten|soy|eggs?|shellfish))?[.!?]?$",
    re.I,
)


def resolve_intent(text: str) -> Intent:
    normalized = " ".join(text.strip().split())
    if re.fullmatch(r"something nice[.!?]?", normalized, re.I):
        return Intent.CLARIFICATION
    if re.fullmatch(
        r"(?:review my order|(?:show|prepare|preview) (?:my |the )?(?:order |checkout )?"
        r"(?:review|preview|checkout)|preview my order(?: for checkout)?)[.!?]?",
        normalized,
        re.I,
    ):
        return Intent.CHECKOUT_PREVIEW
    if (
        _FOOD.fullmatch(normalized)
        or _DISH_WITH_BUDGET.fullmatch(normalized)
        or _MEAL_WITH_BUDGET.fullmatch(normalized)
        or re.fullmatch(
            r"(?:i want something sweet|i want desserts? for \d{1,2} people)[.!?]?",
            normalized,
            re.I,
        )
    ):
        return Intent.FOOD_DISCOVERY
    return Intent.DEFER


def direct_dish_name(text: str) -> str | None:
    """Preserve a clearly specified single-word dish instead of broadening a search."""
    normalized = " ".join(text.strip().split())
    if _MEAL_WITH_BUDGET.fullmatch(normalized):
        return None
    match = _FOOD.fullmatch(normalized) or _DISH_WITH_BUDGET.fullmatch(normalized)
    if not match:
        return None
    dish = match.group("dish").lower()
    return None if dish in {"food", "meal", "meals", "dish", "dishes"} else dish
