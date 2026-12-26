"""Typed schemas for deterministic dietary, allergen, and constraint policies."""

from __future__ import annotations

from dataclasses import dataclass

from app.infrastructure.database.enums import DietType, PriceComparison

ALLERGEN_SAFETY_CAVEAT = (
    "Allergen data reflects declared dataset metadata only; "
    "real-world cross-contamination cannot be ruled out."
)


@dataclass(frozen=True, slots=True)
class EffectiveConstraints:
    """Resolved hard and soft constraints combining profile, order, and request inputs."""

    effective_diet: DietType
    restricted_allergens: frozenset[str]
    max_price_paise: int | None
    price_comparison: PriceComparison
    default_budget_paise: int | None
    max_eta_minutes: int | None
    mandatory_restaurant_id: str | None = None
    spice_preference: str | None = None
    cuisine_preferences: tuple[str, ...] = ()
    diet_loosening_blocked: bool = False
    unverified_allergens: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class EligibilityResult:
    """Outcome of deterministic dish/restaurant eligibility evaluation."""

    is_eligible: bool
    rejection_code: str | None = None
    rejection_reason: str | None = None
    allergen_conflicts: tuple[str, ...] = ()
    exceeds_default_budget: bool = False
