"""Unit tests for Phase 06 persistent constraint resolution and cart semantics."""

from __future__ import annotations

import uuid

import pytest
from app.infrastructure.database.enums import DietType, PriceComparison
from app.modules.cart.models import OrderConstraint
from app.modules.cart.schemas import HIGH_VALUE_THRESHOLD_PAISE, SetOrderConstraintsRequest
from app.modules.identity.models import UserProfile
from app.modules.policy.constraints import (
    resolve_effective_constraints,
    strictest_budget,
    strictest_eta,
)


@pytest.mark.unit
def test_strictest_budget_and_eta_semantics() -> None:
    assert strictest_budget(None, PriceComparison.LTE, 30000, PriceComparison.LT) == (
        30000,
        PriceComparison.LT,
    )
    assert strictest_budget(30000, PriceComparison.LTE, 30000, PriceComparison.LT) == (
        30000,
        PriceComparison.LT,
    )
    assert strictest_budget(25000, PriceComparison.LTE, 30000, PriceComparison.LT) == (
        25000,
        PriceComparison.LTE,
    )
    assert strictest_eta(None, 30) == 30
    assert strictest_eta(45, 30) == 30


@pytest.mark.unit
def test_three_layer_constraint_merging() -> None:
    uid = uuid.uuid4()
    profile = UserProfile(
        user_id=uid,
        diet=DietType.VEG.value,
        restricted_allergens=["peanut"],
        default_budget_paise=50000,
        city="Bengaluru",
        version=1,
    )
    order_c = OrderConstraint(
        id=uuid.uuid4(),
        user_id=uid,
        cart_id=uuid.uuid4(),
        required_diet=DietType.JAIN.value,
        additional_allergens=["dairy"],
        max_budget_paise=30000,
        price_comparison=PriceComparison.LT.value,
        max_eta_minutes=30,
        mandatory_restaurant_id="R001",
        spice_preference="spicy",
        cuisine_preferences=["South Indian"],
        version=1,
    )

    eff = resolve_effective_constraints(
        profile=profile,
        order_constraint=order_c,
        request_diet=DietType.NONVEG,  # attempt to loosen must be blocked
        request_allergens=["soy"],
        request_max_price_paise=35000,
        request_price_comparison=PriceComparison.LTE,
        request_max_eta_minutes=40,
    )
    assert eff.effective_diet == DietType.JAIN
    assert eff.diet_loosening_blocked is True
    assert eff.restricted_allergens == frozenset({"peanut", "dairy", "soy"})
    assert eff.max_price_paise == 30000
    assert eff.price_comparison == PriceComparison.LT
    assert eff.max_eta_minutes == 30
    assert eff.mandatory_restaurant_id == "R001"
    assert eff.spice_preference == "spicy"
    assert eff.cuisine_preferences == ("South Indian",)


@pytest.mark.unit
def test_high_value_boundary_and_partial_constraint_schema() -> None:
    assert (199_999 > HIGH_VALUE_THRESHOLD_PAISE) is False
    assert (200_000 > HIGH_VALUE_THRESHOLD_PAISE) is False
    assert (200_001 > HIGH_VALUE_THRESHOLD_PAISE) is True

    req = SetOrderConstraintsRequest(spice_preference="less_spicy")
    assert req.additional_allergens is None
    assert req.max_budget_paise is None
    assert req.max_eta_minutes is None
    assert req.spice_preference == "less_spicy"
