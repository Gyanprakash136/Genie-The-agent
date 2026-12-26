# Twiggy Genie — Indexing Strategy & Query Plans

## 1. Index Inventory Rationale
- **Catalogue Discovery:** `ix_restaurants_city_open (city, is_open)`, `ix_restaurants_city_cuisine (city, cuisine)`, `ix_dishes_restaurant_available (restaurant_id, is_available)`, `ix_dishes_diet_price (dietary_category, price_paise)`, `ix_dishes_allergens_gin (allergens) USING gin`.
  - *GIN Allergen Trade-off:* PostgreSQL GIN indexes accelerate positive array overlap (`&&` / `@>`), **not** negated overlap predicates (`NOT (allergens && ARRAY[...])`). Candidate queries should filter by `(city, is_open)` and `(dietary_category, price_paise)` first, then evaluate `allergens IS NOT NULL AND NOT (allergens && ...)` on the narrowed candidate set.
- **Active Carts & Checkout:** `uq_carts_one_active_per_user (user_id) WHERE status = 'active'`, `ix_cart_items_cart_id (cart_id)`, `ix_checkout_confirmations_expires_at (expires_at)`.
- **Orders & Simulator:** `ix_orders_user_created (user_id, created_at)`, `ix_orders_status_next_transition (status, next_transition_at) WHERE next_transition_at IS NOT NULL`, `ix_order_status_events_order_created (order_id, created_at)`.
- **Outbox & Notifications:** `ix_outbox_pending_due (available_at, created_at) WHERE status IN ('pending', 'retry')`, `ix_notifications_unread_user_created (user_id, created_at) WHERE is_read = false`.
- **Logistics:** Partial unique indexes `uq_delivery_one_active_order` and `uq_delivery_one_active_rider` enforce active assignment exclusivity while also serving active-assignment lookups.

## 2. Observed `EXPLAIN ANALYZE` Plans (Disposable Synthetic Data: 20 Restaurants, 100 Dishes)
All 5 core access paths were verified against PostgreSQL 16 in `test_explain_analyze_core_query_plans`:
1. **Catalogue Candidate Retrieval:** `Index Scan using ix_dishes_diet_price on dishes d` + `Nested Loop` join to `restaurants r` (actual time `0.016..0.106 ms`).
2. **Active Cart Lookup:** `Index Scan using uq_carts_one_active_per_user on carts` (execution time `0.007 ms`).
3. **User Order History:** `Index Scan Backward using ix_orders_user_created on orders` (execution time `0.007 ms`).
4. **Due Order Transitions:** `Index Scan using ix_orders_status_next_transition on orders` + `Sort` (actual time `0.012..0.013 ms`).
5. **Pending Outbox Events:** `Index Scan using ix_outbox_pending_due on outbox_events` (execution time `0.008 ms`).

*Note:* On small synthetic tables, PostgreSQL's planner may switch between `Seq Scan` and `Index Scan` depending on row count; full dataset profiling (120 restaurants, 3,000 dishes) will be re-verified in Phase 04.
