"""Deterministic allergen safety policy and set-intersection checks."""

from __future__ import annotations

from collections.abc import Iterable


def check_allergen_eligibility(
    dish_allergens: Iterable[str] | None,
    restricted_allergens: frozenset[str],
) -> tuple[bool, tuple[str, ...], str | None, str | None]:
    """Evaluate dish allergen safety against restricted allergens.

    Returns (is_safe, conflicting_allergens, error_code, reason).
    """
    if not restricted_allergens:
        return True, (), None, None

    if dish_allergens is None:
        return (
            False,
            (),
            "ALLERGEN_DATA_UNKNOWN",
            "Dish has unknown allergen metadata and cannot be verified safe.",
        )

    dish_set = {a.strip().lower() for a in dish_allergens if a}
    conflicts = tuple(sorted(dish_set.intersection(restricted_allergens)))
    if conflicts:
        joined = ", ".join(conflicts)
        return (
            False,
            conflicts,
            "ALLERGEN_CONFLICT",
            f"Dish contains restricted allergen(s): {joined}.",
        )

    return True, (), None, None
