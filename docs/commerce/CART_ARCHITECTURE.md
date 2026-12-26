# Twiggy Genie — Cart Architecture

## 1. Lifecycle & Invariants
- **States:** `active`, `checked_out`, `abandoned`.
- **Single Active Cart:** Enforced by partial unique index `uq_carts_one_active_per_user` (`WHERE status = 'active'`).
- **Single Restaurant:** Enforced by `carts.restaurant_id` and composite FKs `(cart_id, restaurant_id)` + `(dish_id, restaurant_id)` on `cart_items`. Cross-restaurant additions return `409 CART_RESTAURANT_CONFLICT`.
- **Authoritative Pricing:** All prices and totals are computed in integer paise from PostgreSQL `dishes.price_paise` (`O(K)` for `K` items). `requires_additional_approval` is `true` strictly when `total_paise > 200000`.
- **Cart ETA:** `ceil(max(prep_time_minutes for items) + travel_minutes)` using parallel-prep assumption and Phase 05 Haversine + 4-tier location resolution.

## 2. REST Endpoints
- `GET /api/cart` (`cart:read`)
- `POST /api/cart/items` (`cart:write`, additive quantity)
- `PATCH /api/cart/items/{item_id}` (`cart:write`, absolute quantity; `0` removes item)
- `DELETE /api/cart/items/{item_id}` (`cart:write`)
- `GET /api/cart/constraints` (`cart:read`)
- `PATCH /api/cart/constraints` (`cart:write`, partial updates)
