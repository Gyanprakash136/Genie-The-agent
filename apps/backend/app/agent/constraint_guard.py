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


def extract_explicit_constraints(text: str) -> ExtractedConstraints:
    """Recognize common literal constraints; uncertain allergy language fails closed."""
    lowered = text.lower()
    constraints: dict[str, Any] = {}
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
        if re.search(
            r"\b(?:allergic to|without|avoid|exclude|no)\s+[^.!?;]+?(?:\band\b|\bor\b|,)\s+"
            r"(?!(?:peanuts?|groundnuts?|dairy|milk|gluten|wheat|soya?|soybeans?|"
            r"eggs?|shellfish|tree[ _-]?nuts?|nuts|under|below|within|up|at|"
            r"vegetarian|veg|jain)\b)",
            lowered,
        ):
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
    eta = re.search(r"\b(?:within|under|up to|at most)\s*(\d+)\s*(?:min|minutes?)\b", lowered)
    if eta:
        constraints["max_eta_minutes"] = int(eta.group(1))
    return ExtractedConstraints(constraints)
