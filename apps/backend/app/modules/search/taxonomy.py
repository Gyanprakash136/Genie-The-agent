"""Derived dish-level category taxonomy and lexical relevance helpers."""

from __future__ import annotations

import re

_DESSERT_QUERY_TERMS: frozenset[str] = frozenset(
    {"dessert", "desserts", "sweet", "sweets", "something sweet", "mithai"}
)

_DESSERT_DISH_KEYWORDS: tuple[str, ...] = (
    "gulab jamun",
    "rasmalai",
    "chocolate brownie",
    "brownie",
    "halwa",
    "kheer",
    "laddu",
    "laddoo",
    "barfi",
    "jalebi",
    "kulfi",
    "ice cream",
    "cake",
    "pastry",
    "payasam",
    "mysore pak",
    "shrikhand",
    "rasgulla",
    "sandesh",
    "phirni",
    "dessert",
    "mithai",
)

_SAVORY_DISH_KEYWORDS: tuple[str, ...] = (
    "biryani",
    "dosa",
    "idli",
    "vada",
    "poha",
    "upma",
    "curry",
    "fried rice",
    "noodles",
    "manchurian",
    "paneer",
    "tikka",
    "chole",
    "pav bhaji",
    "bhel",
    "samosa",
    "paratha",
    "roti",
    "naan",
    "dal",
    "khichdi",
    "masala",
    "fish",
    "prawn",
    "chicken",
    "mutton",
    "egg",
)


def extract_requested_category(dish_name: str | None) -> str | None:
    """Detect an explicit category query (e.g. 'dessert', 'something sweet', 'mithai')."""
    if not dish_name:
        return None
    normalized = re.sub(r"[^a-z0-9\s]", " ", dish_name.casefold())
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if normalized in _DESSERT_QUERY_TERMS:
        return "dessert"
    return None


_DESSERT_SENTENCE_RE = re.compile(
    r"\b(?:desserts?|mithai|sweets|something\s+sweet|sweet\s+dish(?:es)?)\b",
    re.IGNORECASE,
)


def extract_requested_category_from_text(user_text: str | None) -> str | None:
    """Detect an unambiguous dessert category request inside a natural-language sentence."""
    if not user_text:
        return None
    if _DESSERT_SENTENCE_RE.search(user_text):
        return "dessert"
    return None


def classify_dish_category(dish_name: str, restaurant_cuisine: str | None = None) -> str:
    """Classify a dish using dish-level lexical evidence; mark unknowns as 'uncertain'."""
    lowered = dish_name.casefold()
    if any(kw in lowered for kw in _DESSERT_DISH_KEYWORDS):
        return "dessert"
    if any(kw in lowered for kw in _SAVORY_DISH_KEYWORDS):
        return "savory"
    _ = restaurant_cuisine  # Cuisine alone does not prove every menu item's course.
    return "uncertain"


def compute_lexical_relevance(
    *,
    dish_name: str,
    restaurant_cuisine: str,
    query_dish_name: str | None,
    requested_category: str | None,
) -> float | None:
    """Return normalized [0, 1] lexical/category relevance when a dish or category was queried."""
    if requested_category is not None:
        cat = classify_dish_category(dish_name, restaurant_cuisine)
        if cat == requested_category:
            return 1.0
        return 0.0
    if not query_dish_name:
        return None
    q = query_dish_name.strip().casefold()
    d = dish_name.strip().casefold()
    if q == d:
        return 1.0
    if q in d:
        return 0.8
    q_tokens = {tok for tok in re.split(r"\W+", q) if tok}
    d_tokens = {tok for tok in re.split(r"\W+", d) if tok}
    if q_tokens and d_tokens:
        overlap = len(q_tokens & d_tokens) / len(q_tokens)
        return round(min(1.0, overlap * 0.7), 4)
    return 0.0
