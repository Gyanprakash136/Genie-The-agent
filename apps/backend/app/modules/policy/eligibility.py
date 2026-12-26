"""Shared deterministic eligibility evaluation for search, cart, and checkout."""

from __future__ import annotations

from app.infrastructure.database.enums import PriceComparison
from app.modules.policy.allergens import check_allergen_eligibility
from app.modules.policy.dietary import is_diet_compatible
from app.modules.policy.schemas import EffectiveConstraints, EligibilityResult


def is_price_within_limit(
    price_paise: int,
    max_price_paise: int | None,
    comparison: PriceComparison,
) -> bool:
    """Check strict (<) or inclusive (<=) price constraint in integer paise."""
    if max_price_paise is None:
        return True
    if comparison == PriceComparison.LT:
        return price_paise < max_price_paise
    return price_paise <= max_price_paise


def evaluate_dish_eligibility(
    *,
    restaurant_is_open: bool,
    dish_is_available: bool,
    dish_dietary_category: str,
    dish_is_jain_friendly: bool,
    dish_allergens: list[str] | None,
    dish_price_paise: int,
    eta_minutes: int | None,
    constraints: EffectiveConstraints,
    quantity: int = 1,
) -> EligibilityResult:
    """Evaluate all hard safety, availability, budget, and ETA rules for a dish."""
    if not restaurant_is_open:
        return EligibilityResult(
            is_eligible=False,
            rejection_code="RESTAURANT_CLOSED",
            rejection_reason="Restaurant is currently closed.",
        )

    if not dish_is_available:
        return EligibilityResult(
            is_eligible=False,
            rejection_code="DISH_UNAVAILABLE",
            rejection_reason="Dish is currently unavailable.",
        )

    if constraints.unverified_allergens:
        joined = ", ".join(constraints.unverified_allergens)
        return EligibilityResult(
            is_eligible=False,
            rejection_code="UNVERIFIED_ALLERGEN_METADATA",
            rejection_reason=(
                f"Catalogue allergen metadata does not declare {joined}; safety cannot be verified."
            ),
        )

    diet_ok, diet_reason = is_diet_compatible(
        constraints.effective_diet,
        dish_dietary_category,
        dish_is_jain_friendly,
    )
    if not diet_ok:
        return EligibilityResult(
            is_eligible=False,
            rejection_code="DIETARY_CONFLICT",
            rejection_reason=diet_reason,
        )

    allergen_ok, conflicts, allergen_code, allergen_reason = check_allergen_eligibility(
        dish_allergens,
        constraints.restricted_allergens,
    )
    if not allergen_ok:
        return EligibilityResult(
            is_eligible=False,
            rejection_code=allergen_code,
            rejection_reason=allergen_reason,
            allergen_conflicts=conflicts,
        )

    line_total = dish_price_paise * quantity
    if not is_price_within_limit(
        line_total,
        constraints.max_price_paise,
        constraints.price_comparison,
    ):
        return EligibilityResult(
            is_eligible=False,
            rejection_code="BUDGET_EXCEEDED",
            rejection_reason="Dish price exceeds the requested spending limit.",
        )

    if (
        constraints.max_eta_minutes is not None
        and eta_minutes is not None
        and eta_minutes > constraints.max_eta_minutes
    ):
        return EligibilityResult(
            is_eligible=False,
            rejection_code="ETA_EXCEEDED",
            rejection_reason=(
                f"Estimated delivery time ({eta_minutes} min) exceeds "
                f"limit ({constraints.max_eta_minutes} min)."
            ),
        )

    exceeds_default = (
        constraints.default_budget_paise is not None
        and line_total > constraints.default_budget_paise
    )
    return EligibilityResult(
        is_eligible=True,
        exceeds_default_budget=exceeds_default,
    )
