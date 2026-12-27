"""Small, bounded references to previously verified recommendation cards."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from app.agent.schemas import RecommendationSet
from app.mcp.schemas import SearchRestaurantsInput, SearchRestaurantsOutput

_ORDINAL = re.compile(
    r"^(?:(?:please\s+)?(?:i(?:'d|\s+would)?\s+(?:like|want)\s+to\s+)?)?"
    r"(?:add|order|get|select|pick|choose|buy)\s+"
    r"(?:(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\s+portions?\s+of\s+)?"
    r"(?:the\s+)?(first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th)"
    r"(?:\s+(?:one|option|dish|item))?"
    r"(?:\s*,?\s*(?:just\s+|only\s+)?(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\s+portions?)?"
    r"(?:\s+to\s+(?:my\s+)?cart)?[.!]?$",
    re.IGNORECASE,
)
_ORDINALS = {
    "first": 0,
    "1st": 0,
    "second": 1,
    "2nd": 1,
    "third": 2,
    "3rd": 2,
    "fourth": 3,
    "4th": 3,
    "fifth": 4,
    "5th": 4,
}
_GROUP = re.compile(r"\bfor\s+\d+\s+(?:people|persons|guests)\b", re.IGNORECASE)


def explicit_add_reference(text: str) -> int | None:
    """Recognize only unambiguous instructions to add one displayed option."""
    match = _ORDINAL.fullmatch(text.strip())
    return _ORDINALS[match.group(1).lower()] if match else None


def explicit_portion_count(text: str) -> int | None:
    """Accept an explicit serving count only, never infer it from number of people."""
    if re.fullmatch(
        r"(?:please\s+)?(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\s+portions?[.!]?",
        text.strip(),
        re.I,
    ):
        return explicit_search_portions(text)
    return None


def explicit_search_portions(text: str) -> int | None:
    """Find one unambiguous explicit portion count embedded in a search request."""
    if re.search(r"\b(?:not|except|instead of|rather than)\b", text, re.I):
        return None
    counts = re.findall(
        r"\b(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\s+portions?\b",
        text,
        re.I,
    )
    if len(counts) != 1:
        return None
    words = {
        word: number
        for number, word in enumerate(
            ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
        )
    }
    quantity = int(counts[0]) if counts[0].isdigit() else words[counts[0].lower()]
    return quantity if 1 <= quantity <= 50 else None


def explicit_menu_reference(text: str) -> int | None:
    """Recognize a menu request for the prior restaurant set; -1 means unqualified."""
    match = re.fullmatch(
        r"(?:please\s+)?show\s+(?:me\s+)?(?:the\s+)?"
        r"(first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th)\s+restaurant(?:'s)?\s+menu[.!?]?",
        text.strip(),
        re.IGNORECASE,
    )
    if match:
        return _ORDINALS[match.group(1).lower()]
    if re.fullmatch(
        r"(?:please\s+)?show\s+(?:me\s+)?(?:its\s+menu|(?:the\s+)?menu|"
        r"(?:the\s+)?menu\s+(?:for|of)\s+that\s+restaurant|"
        r"more\s+from\s+that\s+restaurant)[.!?]?",
        text.strip(),
        re.IGNORECASE,
    ):
        return -1
    return None


def resolve_restaurant_reference(
    data: object, index: int, *, now: datetime | None = None
) -> str | None:
    """Resolve unique restaurants in displayed order, rejecting stale evidence."""
    restaurants: list[str] = []
    for item_index in range(5):
        item = resolve_reference(data, item_index, now=now)
        if item is None:
            break
        if item["restaurant_id"] not in restaurants:
            restaurants.append(item["restaurant_id"])
    if index == -1:
        return restaurants[0] if len(restaurants) == 1 else None
    return restaurants[index] if 0 <= index < len(restaurants) else None


def has_group_request(messages: list[str]) -> bool:
    """Avoid assuming one portion when a recent request was for a group."""
    return any(_GROUP.search(message) for message in messages[-12:])


def build_references(
    result: SearchRestaurantsOutput, *, quantity: int | None, search: SearchRestaurantsInput
) -> dict[str, Any]:
    """Persist only bounded identifiers, quoted prices and the validated search for rechecking."""
    return {
        "created_at": datetime.now(UTC).isoformat(),
        "quantity": quantity,
        "city": result.city,
        "search": search.model_dump(mode="json", exclude_none=True),
        "items": [
            {
                "dish_id": item.dish_id,
                "restaurant_id": item.restaurant_id,
                "price_paise": item.price_paise,
            }
            for item in result.results[:3]
        ],
    }


def recommendation_set(result: SearchRestaurantsOutput, refs: dict[str, Any]) -> RecommendationSet:
    return RecommendationSet(
        **result.model_dump(),
        quantity=refs["quantity"],
        reference_id=refs["created_at"],
    )


def revalidate_references(
    refs: dict[str, Any], fresh: SearchRestaurantsOutput
) -> RecommendationSet | None:
    """Never attach an old ordinal to a new dish, restaurant, price or delivery city."""
    if not resolve_reference(refs, 0) or fresh.city != refs.get("city"):
        return None
    items = refs["items"]
    if not 1 <= len(items) <= 3:
        return None
    by_id = {item.dish_id: item for item in fresh.results}
    selected = []
    for item in items:
        match = by_id.get(item["dish_id"])
        if (
            not match
            or not match.is_open
            or match.restaurant_id != item["restaurant_id"]
            or match.price_paise != item.get("price_paise")
        ):
            return None
        selected.append(match)
    return recommendation_set(fresh.model_copy(update={"results": selected}), refs)


def resolve_reference(
    data: object, index: int, *, now: datetime | None = None
) -> dict[str, str] | None:
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return None
    try:
        created = datetime.fromisoformat(str(data.get("created_at")))
        age = (now or datetime.now(UTC)) - created
    except (ValueError, TypeError, OverflowError):
        return None
    items = data["items"]
    if age < timedelta(0) or age > timedelta(minutes=10) or not 0 <= index < min(len(items), 5):
        return None
    item = items[index]
    if not isinstance(item, dict):
        return None
    dish_id, restaurant_id = item.get("dish_id"), item.get("restaurant_id")
    if not isinstance(dish_id, str) or not isinstance(restaurant_id, str):
        return None
    return {"dish_id": dish_id, "restaurant_id": restaurant_id}
