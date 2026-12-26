# Twiggy Genie — Database Design

## 1. Architectural Overview
- **Engine:** Managed PostgreSQL (Supabase), accessed asynchronously via SQLAlchemy 2.x + `asyncpg`.
- **Schema Isolation:** All 37 application tables reside in the private `twiggy` schema (`Base.metadata.schema = "twiggy"`). Supabase-managed schemas (`auth`, `storage`, `realtime`) are never modified or inspected by Alembic.
- **Monetary Representation:** `BIGINT` integer paise (e.g., ₹300 = `30000`, ₹2,000 = `200000`). Floating-point types are never used for money.
- **Allergen Representation:** `VARCHAR(32)[]` (`TEXT[]` in PostgreSQL) constrained to the 7 canonical allergens (`dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`) via `<@`. On `dishes.allergens`, `NULL` explicitly represents **unknown** allergen metadata, while `{}` represents an explicitly declared empty allergen array.

## 2. Module Breakdown (37 Tables)
1. **Identity & Access (5):** `users`, `user_profiles`, `addresses`, `access_tokens`, `restaurant_memberships`
2. **Restaurant & Catalogue (2):** `restaurants`, `dishes`
3. **Cart & Constraints (3):** `carts`, `cart_items`, `order_constraints`
4. **Checkout & Approvals (3):** `checkout_confirmations`, `authorization_challenges`, `approval_events`
5. **Orders (3):** `orders`, `order_items`, `order_status_events`
6. **Payments (4, optional):** `payment_sessions`, `payments`, `payment_webhook_events`, `refunds`
7. **Restaurant Operations (1, optional):** `restaurant_order_operations`
8. **Logistics (4, optional):** `riders`, `delivery_assignments`, `delivery_routes`, `rider_location_events`
9. **Customer Support (2, optional):** `support_tickets`, `support_ticket_events`
10. **AI & Conversations (4):** `conversations`, `conversation_messages`, `tool_execution_logs`, `inference_usage`
11. **Security & Audit (4):** `security_model_versions`, `security_incidents`, `account_risk_states`, `audit_logs`
12. **Event Infrastructure (2):** `outbox_events`, `notifications`

## 3. Database-Enforced vs. Service-Enforced Invariants

### Enforced by PostgreSQL Constraints & Indexes
- Evaluation users cannot hold privileged roles (`eval_user_customer_only`).
- Registered users require `supabase_user_id`; evaluation users forbid it (`subject_matches_account_type`).
- At most one default address per user (`uq_addresses_one_default_per_user`).
- Valid coordinate, rating, price, quantity, prep-time, and risk-score ranges.
- Jain-friendly dishes must have `dietary_category = 'veg'` (`jain_requires_veg`).
- At most one active cart per user (`uq_carts_one_active_per_user`).
- Single-restaurant carts enforced via composite FKs `(cart_id, restaurant_id)` + `(dish_id, restaurant_id)`.
- Unique dish per cart (`uq_cart_items_cart_dish`).
- Order ownership, restaurant consistency, 1:1 cart/confirmation binding, and `line_total_paise = unit_price_paise * quantity`.
- Active delivery exclusivity: at most one active assignment per order and per rider.
- Unique provider webhook event deduplication (`uq_payment_webhook_events_provider_event`).

### Enforced by Future Application Services (Phase 03+)
- Dietary compatibility & allergen intersection checks during search, cart add/update, and checkout.
- Confirmation expiration (`expires_at > now()`), version-match verification (`cart_version`, `profile_version`, `constraint_version`), and invalidation on cart/profile/constraint edits.
- High-value second approval (`total_paise > 200000`) workflow.
- Order finite-state machine transition validation (`PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`, cancellation from `PLACED`/`ACCEPTED`).
- Payment webhook signature verification and state machine transitions.

## 4. Deletion & Retention Strategy
- `ON DELETE RESTRICT` protects `orders`, `order_items`, `order_status_events`, `checkout_confirmations`, `approval_events`, `payments`, `payment_sessions`, `refunds`, `restaurants`, and `dishes` from accidental parent deletion.
- `ON DELETE CASCADE` is restricted to lifecycle-dependent child/owned rows (`user_profiles`, `addresses`, `access_tokens`, `cart_items`, `authorization_challenges`, `conversation_messages`, `notifications`).
- Future GDPR/account deletion should anonymize PII on `users`/`addresses`/`delivery_snapshot` rather than hard-deleting financial/order history.

## 5. Least-Privilege & Security Boundaries
- Application tables live in `twiggy`, isolated from Supabase's `public`, `auth`, `storage`, and `realtime` schemas.
- `twiggy` should not be exposed to Supabase PostgREST `anon` or `authenticated` roles.
- All opaque bearer tokens and confirmation secrets are stored strictly as irreversible digests (`token_digest`, `confirmation_digest`, `challenge_digest`).
