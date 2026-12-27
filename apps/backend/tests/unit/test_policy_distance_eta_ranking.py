"""Unit tests for policy engine, Haversine distance, ETA estimation, and ranking."""

from __future__ import annotations

import pytest
from app.infrastructure.database.enums import DietType, PriceComparison
from app.modules.policy.allergens import check_allergen_eligibility
from app.modules.policy.constraints import resolve_effective_constraints
from app.modules.policy.dietary import is_diet_compatible, merge_diets
from app.modules.policy.eligibility import evaluate_dish_eligibility, is_price_within_limit
from app.modules.search.distance import haversine_km
from app.modules.search.eta import estimate_eta
from app.modules.search.ranking import RankingWeights, compute_recommendation_score


@pytest.mark.unit
def test_dietary_compatibility_and_strict_intersection() -> None:
    assert is_diet_compatible(DietType.VEG, "veg", False)[0] is True
    assert is_diet_compatible(DietType.VEG, "egg", False)[0] is False
    assert is_diet_compatible(DietType.VEG, "nonveg", False)[0] is False

    assert is_diet_compatible(DietType.JAIN, "veg", True)[0] is True
    assert is_diet_compatible(DietType.JAIN, "veg", False)[0] is False
    assert is_diet_compatible(DietType.JAIN, "nonveg", False)[0] is False

    assert is_diet_compatible(DietType.EGGETARIAN, "veg", False)[0] is True
    assert is_diet_compatible(DietType.EGGETARIAN, "egg", False)[0] is True
    assert is_diet_compatible(DietType.EGGETARIAN, "nonveg", False)[0] is False

    assert is_diet_compatible(DietType.NONVEG, "nonveg", False)[0] is True

    # Profile diet cannot be loosened by request diet
    eff, blocked = merge_diets(DietType.VEG, DietType.NONVEG)
    assert eff == DietType.VEG
    assert blocked is True

    eff2, blocked2 = merge_diets(DietType.VEG, DietType.JAIN)
    assert eff2 == DietType.JAIN
    assert blocked2 is False


@pytest.mark.unit
def test_allergen_and_price_policies() -> None:
    ok, conflicts, code, _ = check_allergen_eligibility(["dairy", "peanut"], frozenset({"peanut"}))
    assert ok is False
    assert conflicts == ("peanut",)
    assert code == "ALLERGEN_CONFLICT"

    # Missing allergen metadata (None) is unsafe when user has restrictions
    ok_null, _, code_null, _ = check_allergen_eligibility(None, frozenset({"peanut"}))
    assert ok_null is False
    assert code_null == "ALLERGEN_DATA_UNKNOWN"

    # Empty array is permitted when no restricted allergens match
    ok_empty, _, _, _ = check_allergen_eligibility([], frozenset({"peanut"}))
    assert ok_empty is True

    # Strict vs inclusive price comparisons
    assert is_price_within_limit(29999, 30000, PriceComparison.LT) is True
    assert is_price_within_limit(30000, 30000, PriceComparison.LT) is False
    assert is_price_within_limit(30000, 30000, PriceComparison.LTE) is True

    constraints = resolve_effective_constraints(
        profile=None,
        request_diet=DietType.VEG,
        request_allergens=["peanut"],
        request_max_price_paise=30000,
        request_price_comparison=PriceComparison.LT,
        request_max_eta_minutes=30,
    )
    elig = evaluate_dish_eligibility(
        restaurant_is_open=True,
        dish_is_available=True,
        dish_dietary_category="veg",
        dish_is_jain_friendly=False,
        dish_allergens=[],
        dish_price_paise=25000,
        eta_minutes=28,
        constraints=constraints,
    )
    assert elig.is_eligible is True


@pytest.mark.unit
def test_haversine_distance_and_eta_estimation() -> None:
    # Identical coordinates
    assert haversine_km(12.9716, 77.5946, 12.9716, 77.5946) == 0.0

    # Symmetry
    d1 = haversine_km(12.9716, 77.5946, 19.0760, 72.8777)
    d2 = haversine_km(19.0760, 72.8777, 12.9716, 77.5946)
    assert abs(d1 - d2) < 1e-9
    # Bengaluru -> Mumbai is ~840-850 km straight-line
    assert 830.0 < d1 < 860.0

    # Small distance
    small = haversine_km(12.9716, 77.5946, 12.9806, 77.5946)
    assert 0.9 < small < 1.1

    # Invalid coordinates rejected
    with pytest.raises(ValueError):
        haversine_km(91.0, 77.5, 12.9, 77.5)
    with pytest.raises(ValueError):
        haversine_km(12.9, 181.0, 12.9, 77.5)

    # ETA rounding: 3.0 km * 1.25 / 25 km/h * 60 = 9.0 min + 18 prep = 27 min
    eta = estimate_eta(
        straight_line_distance_km=3.0,
        prep_time_minutes=18,
        average_speed_kmh=25.0,
        route_multiplier=1.25,
        is_approximate=False,
    )
    assert eta.estimated_route_km == 3.75
    assert eta.estimated_travel_minutes == 9.0
    assert eta.delivery_eta_minutes == 27


@pytest.mark.unit
def test_ranking_determinism_and_weight_redistribution() -> None:
    weights = RankingWeights()
    s1 = compute_recommendation_score(
        dish_rating=4.5,
        restaurant_rating=4.6,
        price_paise=20000,
        max_reference_price_paise=30000,
        eta_minutes=22,
        max_reference_eta_minutes=30,
        dish_spice=4,
        spice_preference=4,
        restaurant_cuisine="South Indian",
        preferred_cuisine="South Indian",
        weights=weights,
        effective_diet="veg",
        restricted_allergens=frozenset({"peanut"}),
        within_explicit_price=True,
        within_explicit_eta=True,
    )
    s2 = compute_recommendation_score(
        dish_rating=4.5,
        restaurant_rating=4.6,
        price_paise=20000,
        max_reference_price_paise=30000,
        eta_minutes=22,
        max_reference_eta_minutes=30,
        dish_spice=4,
        spice_preference=4,
        restaurant_cuisine="South Indian",
        preferred_cuisine="South Indian",
        weights=weights,
        effective_diet="veg",
        restricted_allergens=frozenset({"peanut"}),
        within_explicit_price=True,
        within_explicit_eta=True,
    )
    assert s1.score == s2.score
    assert 0.0 <= s1.score <= 1.0
    assert any("Matches veg dietary requirement" in r for r in s1.reasons)
    assert any("peanut" in r for r in s1.reasons)


def test_dessert_taxonomy_classification_and_ambiguous_dishes() -> None:
    from app.modules.search.taxonomy import (
        classify_dish_category,
        compute_lexical_relevance,
        extract_requested_category,
    )

    assert extract_requested_category("dessert") == "dessert"
    assert extract_requested_category("something sweet") == "dessert"
    assert extract_requested_category("gulab jamun") is None
    assert extract_requested_category("biryani") is None

    assert classify_dish_category("Chocolate Brownie", "Desserts") == "dessert"
    assert classify_dish_category("Gulab Jamun", "North Indian") == "dessert"
    assert classify_dish_category("Veg Puff", "Desserts") != "dessert"
    assert classify_dish_category("Paneer Tikka", "North Indian") == "savory"
    assert classify_dish_category("Sweet Corn Soup", "Chinese") != "dessert"
    assert classify_dish_category("Chef Special", "Desserts") == "uncertain"

    dessert_rel = compute_lexical_relevance(
        dish_name="Chocolate Brownie",
        restaurant_cuisine="Desserts",
        query_dish_name="dessert",
        requested_category="dessert",
    )
    savory_rel = compute_lexical_relevance(
        dish_name="Paneer Tikka",
        restaurant_cuisine="North Indian",
        query_dish_name="dessert",
        requested_category="dessert",
    )
    assert dessert_rel is not None and savory_rel is not None and dessert_rel > savory_rel


def test_lexical_relevance_improves_dessert_ranking() -> None:
    weights = RankingWeights()
    high_lex = compute_recommendation_score(
        dish_rating=4.3,
        restaurant_rating=4.3,
        price_paise=18000,
        max_reference_price_paise=30000,
        eta_minutes=20,
        max_reference_eta_minutes=30,
        dish_spice=1,
        spice_preference=None,
        restaurant_cuisine="Desserts",
        preferred_cuisine=None,
        weights=weights,
        effective_diet="veg",
        restricted_allergens=frozenset(),
        within_explicit_price=True,
        within_explicit_eta=True,
        lexical_relevance=1.0,
    )
    low_lex = compute_recommendation_score(
        dish_rating=4.3,
        restaurant_rating=4.3,
        price_paise=18000,
        max_reference_price_paise=30000,
        eta_minutes=20,
        max_reference_eta_minutes=30,
        dish_spice=1,
        spice_preference=None,
        restaurant_cuisine="Desserts",
        preferred_cuisine=None,
        weights=weights,
        effective_diet="veg",
        restricted_allergens=frozenset(),
        within_explicit_price=True,
        within_explicit_eta=True,
        lexical_relevance=0.0,
    )
    assert high_lex.score > low_lex.score


def test_strict_vs_inclusive_budget_bounds() -> None:
    from app.infrastructure.database.enums import DietType, PriceComparison
    from app.modules.policy.eligibility import evaluate_dish_eligibility
    from app.modules.policy.schemas import EffectiveConstraints

    lt_constraints = EffectiveConstraints(
        effective_diet=DietType.VEG,
        restricted_allergens=frozenset(),
        max_price_paise=30000,
        price_comparison=PriceComparison.LT,
        default_budget_paise=None,
        max_eta_minutes=None,
    )
    lte_constraints = EffectiveConstraints(
        effective_diet=DietType.VEG,
        restricted_allergens=frozenset(),
        max_price_paise=30000,
        price_comparison=PriceComparison.LTE,
        default_budget_paise=None,
        max_eta_minutes=None,
    )
    assert (
        evaluate_dish_eligibility(
            constraints=lt_constraints,
            dish_dietary_category="veg",
            dish_is_jain_friendly=False,
            dish_allergens=[],
            dish_price_paise=30000,
            dish_is_available=True,
            restaurant_is_open=True,
            eta_minutes=20,
        ).is_eligible
        is False
    )
    assert (
        evaluate_dish_eligibility(
            constraints=lte_constraints,
            dish_dietary_category="veg",
            dish_is_jain_friendly=False,
            dish_allergens=[],
            dish_price_paise=30000,
            dish_is_available=True,
            restaurant_is_open=True,
            eta_minutes=20,
        ).is_eligible
        is True
    )


def test_delivery_serviceability_rejects_cross_city_and_out_of_range_eta() -> None:
    from app.core.exceptions import ValidationError
    from app.modules.search.eta import ResolvedLocation, validate_delivery_serviceability

    bengaluru_loc = ResolvedLocation(
        city="Bengaluru",
        latitude=12.9716,
        longitude=77.5946,
        source="default_address",
        is_approximate=False,
    )
    validate_delivery_serviceability(
        location=bengaluru_loc,
        restaurant_name="Local Kitchen",
        restaurant_city="Bengaluru",
        eta_minutes=30,
    )
    with pytest.raises(ValidationError) as cross_city_exc:
        validate_delivery_serviceability(
            location=bengaluru_loc,
            restaurant_name="Masala Cafe 68",
            restaurant_city="Mumbai",
            eta_minutes=2517,
        )
    assert cross_city_exc.value.error_code == "DELIVERY_LOCATION_UNSERVICEABLE"

    with pytest.raises(ValidationError) as out_of_range_exc:
        validate_delivery_serviceability(
            location=bengaluru_loc,
            restaurant_name="Far Kitchen",
            restaurant_city="Bengaluru",
            eta_minutes=361,
        )
    assert out_of_range_exc.value.error_code == "DELIVERY_LOCATION_UNSERVICEABLE"
