"""Constraint resolution combining persistent profile, order constraints, and request filters."""

from __future__ import annotations

from collections.abc import Iterable

from app.infrastructure.database.enums import DietType, PriceComparison
from app.modules.cart.models import OrderConstraint
from app.modules.identity.models import UserProfile
from app.modules.policy.dietary import merge_diets
from app.modules.policy.schemas import EffectiveConstraints


def strictest_budget(
    a_paise: int | None,
    a_cmp: PriceComparison,
    b_paise: int | None,
    b_cmp: PriceComparison,
) -> tuple[int | None, PriceComparison]:
    """Return the stricter of two explicit spending limits."""
    if a_paise is None and b_paise is None:
        return None, PriceComparison.LTE
    if a_paise is None:
        return b_paise, b_cmp
    if b_paise is None:
        return a_paise, a_cmp
    if a_paise < b_paise:
        return a_paise, a_cmp
    if b_paise < a_paise:
        return b_paise, b_cmp
    # Equal amounts: lt is strictly tighter than lte
    cmp_val = (
        PriceComparison.LT
        if (a_cmp == PriceComparison.LT or b_cmp == PriceComparison.LT)
        else PriceComparison.LTE
    )
    return a_paise, cmp_val


def strictest_eta(a_eta: int | None, b_eta: int | None) -> int | None:
    """Return the stricter (minimum) of two ETA bounds."""
    if a_eta is None:
        return b_eta
    if b_eta is None:
        return a_eta
    return min(a_eta, b_eta)


def resolve_effective_constraints(
    *,
    profile: UserProfile | None,
    order_constraint: OrderConstraint | None = None,
    request_diet: DietType | None = None,
    request_allergens: Iterable[str] = (),
    request_max_price_paise: int | None = None,
    request_price_comparison: PriceComparison = PriceComparison.LTE,
    request_max_eta_minutes: int | None = None,
    request_unverified_allergens: Iterable[str] = (),
) -> EffectiveConstraints:
    """Merge persistent profile, persistent order constraints, and request constraints."""
    base_diet = DietType(profile.diet) if profile is not None else DietType.NONVEG
    order_diet = (
        DietType(order_constraint.required_diet)
        if order_constraint is not None and order_constraint.required_diet is not None
        else None
    )
    diet_after_order, blocked_order = merge_diets(base_diet, order_diet)
    effective_diet, blocked_req = merge_diets(diet_after_order, request_diet)

    profile_allergens = (
        {a.strip().lower() for a in profile.restricted_allergens if a}
        if profile is not None
        else set()
    )
    order_allergens = (
        {a.strip().lower() for a in order_constraint.additional_allergens if a}
        if order_constraint is not None
        else set()
    )
    req_allergens = {a.strip().lower() for a in request_allergens if a}
    effective_allergens = frozenset(profile_allergens | order_allergens | req_allergens)

    profile_unverified = (
        {a.strip().lower() for a in getattr(profile, "unverified_allergens", ()) or () if a}
        if profile is not None
        else set()
    )
    req_unverified = {a.strip().lower() for a in request_unverified_allergens if a}
    unverified_allergens = tuple(sorted(profile_unverified | req_unverified))

    order_budget = order_constraint.max_budget_paise if order_constraint is not None else None
    order_cmp = (
        PriceComparison(order_constraint.price_comparison)
        if order_constraint is not None and order_constraint.price_comparison is not None
        else PriceComparison.LTE
    )
    max_price_paise, price_cmp = strictest_budget(
        order_budget,
        order_cmp,
        request_max_price_paise,
        request_price_comparison,
    )

    order_eta = order_constraint.max_eta_minutes if order_constraint is not None else None
    max_eta = strictest_eta(order_eta, request_max_eta_minutes)

    default_budget = profile.default_budget_paise if profile is not None else None
    mandatory_rest = (
        order_constraint.mandatory_restaurant_id if order_constraint is not None else None
    )
    spice_pref = order_constraint.spice_preference if order_constraint is not None else None
    cuisines = (
        tuple(order_constraint.cuisine_preferences)
        if order_constraint is not None and order_constraint.cuisine_preferences
        else ()
    )

    return EffectiveConstraints(
        effective_diet=effective_diet,
        restricted_allergens=effective_allergens,
        max_price_paise=max_price_paise,
        price_comparison=price_cmp,
        default_budget_paise=default_budget,
        max_eta_minutes=max_eta,
        mandatory_restaurant_id=mandatory_rest,
        spice_preference=spice_pref,
        cuisine_preferences=cuisines,
        diet_loosening_blocked=(blocked_order or blocked_req),
        unverified_allergens=unverified_allergens,
    )
