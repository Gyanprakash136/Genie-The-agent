# Twiggy Genie — Persistent Constraint Model

## 1. Pre-Cart Shopping Context
`twiggy.carts.restaurant_id` is nullable so an active empty cart can be created before a restaurant is selected. `twiggy.order_constraints` attaches to `(user_id, cart_id)` and persists across search, menu, and cart mutations. When the first dish is added, `carts.restaurant_id` binds atomically to that dish's restaurant; when the last item is removed, `carts.restaurant_id` returns to `NULL` while retaining `order_constraints`.

## 2. Three-Layer Constraint Merging
`resolve_effective_constraints` merges:
1. **Persistent User Profile (`user_profiles`):** authoritative baseline diet, restricted allergens, default budget.
2. **Persistent Order Constraints (`order_constraints`):** `required_diet`, `additional_allergens`, `max_budget_paise` + `price_comparison` (`lt`/`lte`), `max_eta_minutes`, `mandatory_restaurant_id`, plus soft `spice_preference` and `cuisine_preferences`.
3. **Request Parameters:** per-search/menu tightening filters.

- **Allergens:** Union (`profile | order | request`).
- **Diet:** Intersection (`jain ⊂ veg ⊂ eggetarian ⊂ nonveg`); looser requests are blocked (`diet_loosening_blocked=true` or `DIETARY_CONFLICT`).
- **Budget & ETA:** Strictest explicit bound (`min` paise, `lt` tighter than `lte`; `min` ETA).
- **Partial Updates:** Omitted fields preserve existing values; increasing an explicit budget or ETA requires `allow_budget_loosening=true` / `allow_eta_loosening=true`.
