"""Multi-objective deterministic recommendation ranking and reason generation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RankingWeights:
    taste: float = 0.25
    rating: float = 0.20
    price: float = 0.20
    eta: float = 0.15
    cuisine: float = 0.10
    lexical: float = 0.25


@dataclass(frozen=True, slots=True)
class RankedScore:
    score: float
    reasons: list[str]


def compute_spice_match(
    dish_spice: int | None,
    spice_preference: int | None,
) -> float | None:
    """Return normalized [0, 1] taste match when spice_preference is requested."""
    if spice_preference is None:
        return None
    if dish_spice is None:
        return 0.5
    diff = abs(dish_spice - spice_preference)
    return max(0.0, 1.0 - (diff / 5.0))


def compute_cuisine_match(
    restaurant_cuisine: str,
    preferred_cuisine: str | None,
) -> float | None:
    if not preferred_cuisine:
        return None
    return 1.0 if restaurant_cuisine.strip().lower() == preferred_cuisine.strip().lower() else 0.0


def compute_recommendation_score(
    *,
    dish_rating: float,
    restaurant_rating: float,
    price_paise: int,
    max_reference_price_paise: int,
    eta_minutes: int,
    max_reference_eta_minutes: int,
    dish_spice: int | None,
    spice_preference: int | None,
    restaurant_cuisine: str,
    preferred_cuisine: str | None,
    weights: RankingWeights,
    effective_diet: str,
    restricted_allergens: frozenset[str],
    within_explicit_price: bool,
    within_explicit_eta: bool,
    lexical_relevance: float | None = None,
) -> RankedScore:
    """Compute weighted recommendation score with active-weight redistribution."""
    # Combined rating normalized to [0, 1]
    rating_score = min(1.0, max(0.0, (0.6 * dish_rating + 0.4 * restaurant_rating) / 5.0))

    # Price suitability: lower price within reference ceiling scores higher
    price_denom = max(1, max_reference_price_paise)
    price_score = min(1.0, max(0.0, 1.0 - (price_paise / (price_denom * 1.2))))

    # ETA suitability: faster delivery scores higher
    eta_denom = max(1, max_reference_eta_minutes)
    eta_score = min(1.0, max(0.0, 1.0 - (eta_minutes / (eta_denom * 1.5))))

    taste_score = compute_spice_match(dish_spice, spice_preference)
    cuisine_score = compute_cuisine_match(restaurant_cuisine, preferred_cuisine)

    active: list[tuple[float, float]] = [
        (weights.rating, rating_score),
        (weights.price, price_score),
        (weights.eta, eta_score),
    ]
    if taste_score is not None:
        active.append((weights.taste, taste_score))
    if cuisine_score is not None:
        active.append((weights.cuisine, cuisine_score))
    if lexical_relevance is not None:
        active.append((weights.lexical, lexical_relevance))

    weight_sum = sum(w for w, _ in active)
    if weight_sum <= 0:
        final_score = rating_score
    else:
        final_score = sum((w / weight_sum) * val for w, val in active)

    reasons: list[str] = [f"Matches {effective_diet} dietary requirement"]
    if restricted_allergens:
        joined = ", ".join(sorted(restricted_allergens))
        reasons.append(f"No overlap with declared {joined} restriction")
    if within_explicit_price:
        reasons.append(f"Price (₹{price_paise / 100:.2f}) is within budget limit")
    if within_explicit_eta:
        reasons.append(f"Estimated delivery ({eta_minutes} min) meets ETA requirement")
    if taste_score is not None and taste_score >= 0.8:
        reasons.append(f"Spice level ({dish_spice}) matches preference")
    if cuisine_score == 1.0:
        reasons.append(f"Matches {restaurant_cuisine} cuisine preference")
    if dish_rating >= 4.3:
        reasons.append(f"High dish rating ({dish_rating:.1f}/5.0)")

    return RankedScore(score=round(final_score, 6), reasons=reasons)
