# Twiggy Genie — Transaction & Concurrency Design

## 1. Concurrency Baseline
- **Isolation Level:** PostgreSQL `READ COMMITTED` with explicit `SELECT ... FOR UPDATE` row locks on mutable aggregates.
- **Lock Acquisition Order (Deadlock Prevention):**
  1. `users` / `user_profiles` (read/lock if profile-sensitive)
  2. `carts` (`FOR UPDATE`)
  3. `order_constraints` (`FOR UPDATE`)
  4. `checkout_confirmations` (`FOR UPDATE`)
  5. `orders` (`FOR UPDATE`)
- **Rule:** Never hold database locks while awaiting LLM responses, external HTTP calls, payment gateways, or user input.

## 2. Core Transaction Boundaries

### Cart Mutation (`add_to_cart`, `update_cart_item`, `remove_from_cart`)
1. Lock active `carts` row (`FOR UPDATE`) or insert new active cart (protected by `uq_carts_one_active_per_user`).
2. Validate restaurant availability and dish eligibility.
3. Insert/update/delete `cart_items` (restaurant consistency enforced by composite FKs).
4. Increment `carts.version`.
5. Mark any `initial_pending` / `first_approved` `checkout_confirmations` for this cart as `invalidated_at = now(), approval_stage = 'invalidated'`.
6. Commit atomically.

### Checkout Preview (`preview_order`)
1. Read consistent `carts`, `cart_items`, `user_profiles`, `order_constraints`, and current `dishes`/`restaurants` prices & availability.
2. Calculate authoritative `total_paise` in integer paise.
3. Persist `checkout_confirmations` bound to `(cart_version, profile_version, constraint_version)` and `expires_at`.
4. Return confirmation token/ID only after commit.

### Order Placement (`place_order`)
1. Lock `checkout_confirmations` (`FOR UPDATE`) and `carts` (`FOR UPDATE`) in consistent order.
2. Validate ownership, `expires_at > now()`, `consumed_at IS NULL`, `invalidated_at IS NULL`.
3. Validate `cart.version == confirmation.cart_version`, `profile.version == confirmation.profile_version`, `constraint.version == confirmation.constraint_version`.
4. Revalidate dish/restaurant availability, dietary/allergen rules, and budget.
5. If `total_paise > 200000`, require `approval_stage == 'second_approved'` (otherwise issue `authorization_challenges`).
6. Insert `orders`, immutable `order_items`, initial `order_status_events` (`PLACED`), and `outbox_events`.
7. Mark `checkout_confirmations.consumed_at = now()`, `approval_stage = 'consumed'`, and `carts.status = 'checked_out'`.
8. Commit atomically.

### Order Simulator & Outbox Workers
- Claim due `orders` (`status IN (...) AND next_transition_at <= now()`) or due `outbox_events` (`status IN ('pending', 'retry') AND available_at <= now()`) using `FOR UPDATE SKIP LOCKED` in bounded batches so multiple workers never double-process the same row.
- Apply transition, append `order_status_events` / `outbox_events`, and commit.

### Payment Webhook (Future Optional)
- Verify provider signature outside the transaction.
- Insert `payment_webhook_events` (`UNIQUE (provider, provider_event_id)`) for idempotent deduplication.
- Update `payments` and `payment_sessions` atomically and emit `outbox_events`.
