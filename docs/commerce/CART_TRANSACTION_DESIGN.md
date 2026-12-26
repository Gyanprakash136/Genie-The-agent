# Twiggy Genie — Cart Transaction & Concurrency Design

## 1. Lock Ordering
All cart/constraint mutations acquire `SELECT ... FOR UPDATE` in deterministic order:
`users` (per-user serialization point) → `carts` → `order_constraints` → `cart_items` → `checkout_confirmations` (bulk invalidation).
No external HTTP or Redis calls occur while holding DB locks.

## 2. Optimistic Versioning & Confirmation Invalidation
- `carts.version` increments on every item or constraint state change.
- `update_cart_item` and `remove_from_cart` honor `expected_cart_version`, raising `409 CART_VERSION_CONFLICT` on mismatch.
- Every state change invalidates pending `checkout_confirmations` (`approval_stage='invalidated'`, `invalidated_at=now()`) in the same transaction.

## 3. Durable Idempotency
`twiggy.cart_idempotency_keys` (`UNIQUE (user_id, operation, idempotency_key)`) stores a SHA-256 `request_digest` and serialized response JSONB within the mutating transaction. Replays with identical digests return the stored response without re-mutating; mismatched payloads raise `409 IDEMPOTENCY_CONFLICT`.

## 4. Local Benchmark (`GET /api/cart`, 15 requests, Isolated Local PG + Redis)
- `p50 = 2.42 ms`, `p95 = 3.07 ms`, 0 unexpected failures.
