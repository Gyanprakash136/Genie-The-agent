# Checkout Security & Concurrency Verification

## Unit Tests (`tests/unit/test_phase07_checkout_unit.py`)
- Opaque `twg_chk_` CSPRNG generation and SHA-256 digest verification.
- Strict threshold boundary checks (`199999`, `200000`, `200001` paise).
- Canonical `snapshot_fingerprint` determinism and mutation sensitivity.
- `ApprovalStage` and `ChallengeStatus` state machine transition enforcement.

## PostgreSQL Integration & Concurrency Tests (`tests/integration/test_phase07_checkout_integration.py`)
Verified against isolated PostgreSQL (with seeded 120-restaurant, 3,000-dish dataset) and Redis:
- Empty cart rejection, fabricated confirmation rejection, cross-user confirmation rejection, expired confirmation rejection, consumed confirmation replay (`ORDER_ALREADY_PLACED`).
- Invalidation on cart edit, constraint edit, profile edit, address edit, restaurant switch after cart unbinding, catalogue price drift (`CHECKOUT_PRICE_CHANGED`), restaurant closure (`RESTAURANT_CLOSED`), and dish unavailability (`DISH_UNAVAILABLE`).
- High-value boundary (`200000` single-stage vs `200001` two-stage), first-stage retry safety, MCP second-stage placement, eval token blocked from native approval routes, `GET` approval read-only guarantee, native `decline` blocking placement, and native `approve` enabling placement.
- Immutable `order_items` snapshots verified after post-order dish price/name mutation.
- Concurrent `place_order` with identical confirmation (`[200, 409]`), concurrent `place_order` with two distinct confirmations for the same cart (`[200, 409]`), and injected post-order failure rollback leaving confirmation unconsumed and zero partial orders.
- Local benchmark (10 independent customers): `preview_order` `p50=3.38ms, p95=3.87ms`; `place_order` `p50=5.82ms, p95=6.20ms`.
