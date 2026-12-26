"""Deterministic dietary compatibility and intersection rules."""

from __future__ import annotations

from app.infrastructure.database.enums import DietType, DishDietaryCategory

# Strictness ranking for subset/intersection resolution:
# jain ⊂ veg ⊂ eggetarian ⊂ nonveg
_DIET_STRICTNESS_RANK: dict[DietType, int] = {
    DietType.JAIN: 0,
    DietType.VEG: 1,
    DietType.EGGETARIAN: 2,
    DietType.NONVEG: 3,
}

_ALLOWED_DISH_CATEGORIES: dict[DietType, frozenset[str]] = {
    DietType.JAIN: frozenset({DishDietaryCategory.VEG.value}),
    DietType.VEG: frozenset({DishDietaryCategory.VEG.value}),
    DietType.EGGETARIAN: frozenset({DishDietaryCategory.VEG.value, DishDietaryCategory.EGG.value}),
    DietType.NONVEG: frozenset(
        {
            DishDietaryCategory.VEG.value,
            DishDietaryCategory.EGG.value,
            DishDietaryCategory.NONVEG.value,
        }
    ),
}


def merge_diets(
    profile_diet: DietType,
    request_diet: DietType | None,
) -> tuple[DietType, bool]:
    """Intersect profile and request diets; never loosen a stricter profile diet.

    Returns (effective_diet, loosening_blocked).
    """
    if request_diet is None:
        return profile_diet, False

    if _DIET_STRICTNESS_RANK[request_diet] > _DIET_STRICTNESS_RANK[profile_diet]:
        return profile_diet, True
    return request_diet, False


def is_diet_compatible(
    customer_diet: DietType,
    dish_dietary_category: str,
    is_jain_friendly: bool,
) -> tuple[bool, str | None]:
    """Check whether a dish satisfies the customer's effective dietary requirement."""
    allowed = _ALLOWED_DISH_CATEGORIES.get(customer_diet)
    if allowed is None:
        return False, f"Unsupported customer diet: {customer_diet!r}."

    if dish_dietary_category not in allowed:
        return (
            False,
            (
                f"Dish category '{dish_dietary_category}' is incompatible "
                f"with '{customer_diet.value}' diet."
            ),
        )

    if customer_diet == DietType.JAIN and not is_jain_friendly:
        return False, "Dish is not marked Jain-friendly."

    return True, None
