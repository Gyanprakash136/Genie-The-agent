# Twiggy Genie — Policy Enforcement

All search, menu, and cart mutations share `app/modules/policy/` (`dietary.py`, `allergens.py`, `constraints.py`, `eligibility.py`):
- **Closed Restaurants & Unavailable Dishes:** Rejected with `RESTAURANT_CLOSED` / `DISH_UNAVAILABLE` on cart additions and quantity increases; removals remain permitted to recover invalid carts.
- **Retroactive Constraint Tightening:** Adding a new allergen or stricter diet via `PATCH /api/cart/constraints` always persists the safety restriction, marks conflicting `cart_items` with `is_eligible=false` + `rejection_code`, and sets `is_valid_for_checkout=false` without silently deleting user items.
- **Search Integration:** `SearchService.search_dishes` and `CatalogueService.get_menu` load the active `OrderConstraint` automatically and filter additions against remaining explicit cart budget.
