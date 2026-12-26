"""Conservative recognition of a small set of explicit ordering restrictions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.modules.identity.schemas import ALLERGEN_ALIASES


@dataclass(frozen=True, slots=True)
class ExtractedConstraints:
    constraints: dict[str, Any]
    clarification: str | None = None


def needs_initial_food_clarification(text: str) -> bool:
    """Recognize only preference-free opening requests, not menu or follow-up intents."""
    normalized = re.sub(r"[^a-z0-9\s]", "", text.casefold())
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized in {
        "i want something to eat",
        "i need something to eat",
        "i want food",
        "i need food",
        "im hungry",
        "i am hungry",
        "something nice",
    }


def extract_explicit_constraints(text: str) -> ExtractedConstraints:
    """Recognize common literal constraints; uncertain allergy language fails closed."""
    lowered = text.lower()
    constraints: dict[str, Any] = {}
    if re.search(r"\b(?:sesame|til)\s*[- ]?free\b", lowered) or (
        re.search(r"\b(?:sesame|til)\b", lowered)
        and re.search(r"\b(?:no|without|avoid|exclude|allerg\w*|intoleran\w*)\b", lowered)
    ):
        return ExtractedConstraints(
            {}, "I cannot verify sesame or til safety from the available ingredient data."
        )
    if re.search(r"\b(?:not|no longer|isn't|isnt)\s+allergic\b", lowered):
        return ExtractedConstraints({}, "Which allergens must I exclude from this order?")
    if re.search(r"(?<!tree )(?<!tree_)\bnuts?\b", lowered) and re.search(
        r"\b(?:allerg(?:y|ic|ies)|without|avoid|exclude|no)\b", lowered
    ):
        return ExtractedConstraints({}, "Should I exclude peanuts, tree nuts, or both?")
    allergy_cue = re.search(
        r"\b(?:allerg(?:y|ic|ies)|intoleran\w*|without|avoid|exclude|no|"
        r"cannot eat|can't eat|free of)\b",
        lowered,
    )
    if allergy_cue:
        explicit_target = re.search(
            r"\b(?:allergic to|without|avoid|exclude|cannot eat|can't eat|free of)\s+([\w-]+)",
            lowered,
        )
        if explicit_target and explicit_target.group(1) not in ALLERGEN_ALIASES:
            return ExtractedConstraints({}, "Which supported allergens must I exclude?")
        no_target = re.search(r"\bno\s+([\w-]+)", lowered)
        if (
            no_target
            and no_target.group(1) not in ALLERGEN_ALIASES
            and no_target.group(1) not in {"thanks", "thank", "preference", "restrictions"}
        ):
            return ExtractedConstraints({}, "Which ingredients or allergens must I exclude?")
        # Check conjunctions immediately following a declared allergen within the same
        # allergy phrase (e.g. "no peanuts and mustard"), without bleeding across commas
        # into unrelated clauses like ", I am vegetarian" or ", under 300".
        conj_match = re.search(
            r"\b(?:allergic to|without|avoid|exclude|no)\s+"
            r"(?:peanuts?|groundnuts?|dairy|milk|lactose|gluten|wheat|soya?|soybeans?|"
            r"eggs?|shellfish|tree[ _-]?nuts?)\s+(?:and|or)\s+(?:no\s+)?([\w-]+)",
            lowered,
        )
        if conj_match:
            next_tok = conj_match.group(1).strip().lower()
            if next_tok not in ALLERGEN_ALIASES and next_tok not in {
                "under",
                "below",
                "within",
                "up",
                "at",
                "vegetarian",
                "veg",
                "jain",
                "eggetarian",
                "spicy",
                "mild",
                "arrives",
                "delivered",
                "i",
            }:
                return ExtractedConstraints({}, "Which allergens must I exclude from this order?")
        found = {
            canonical
            for alias, canonical in ALLERGEN_ALIASES.items()
            if re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", lowered)
        }
        if found:
            constraints["additional_allergens"] = sorted(found)
        elif re.search(r"\b(?:allerg(?:y|ic|ies)|intoleran\w*)\b", lowered):
            return ExtractedConstraints({}, "Which supported allergens must I exclude?")
    if re.search(r"\bjain\b", lowered):
        constraints["diet"] = "jain"
    elif re.search(r"\beggetarian\b", lowered):
        constraints["diet"] = "eggetarian"
    elif re.search(r"\b(?:vegetarian|veg)\b", lowered) and not re.search(
        r"\b(?:non[- ]?veg|nonvegetarian|not vegetarian)\b", lowered
    ):
        constraints["diet"] = "veg"
    budget = re.search(
        r"\b(under|below|less than|up to|at most|maximum of)\s*"
        r"(?:₹|rs\.?\s*|inr\s*)?(\d+(?:\.\d{1,2})?)(?![\d.]|\s*(?:min|minutes?))",
        lowered,
    )
    if budget:
        constraints["max_budget_inr"] = float(budget.group(2))
        constraints["price_comparison"] = (
            "lt" if budget.group(1) in ("under", "below", "less than") else "lte"
        )
    eta = re.search(r"\b(?:within|in|under|up to|at most)\s*(\d+)\s*(?:min|minutes?)\b", lowered)
    if eta:
        constraints["max_eta_minutes"] = int(eta.group(1))
    return ExtractedConstraints(constraints)
