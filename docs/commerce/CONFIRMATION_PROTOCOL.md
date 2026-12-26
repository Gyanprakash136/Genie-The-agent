# Confirmation Protocol

## Credential Design
- Generated via `secrets.token_urlsafe(32)` with prefix `twg_chk_` (256+ bits CSPRNG entropy).
- Only the irreversible SHA-256 hex digest (`confirmation_digest`) is stored in `twiggy.checkout_confirmations`.
- Raw confirmation credentials are never persisted in PostgreSQL, Redis, logs, audit metadata, or outbox payloads.
- Default TTL: `CHECKOUT_CONFIRMATION_TTL_SECONDS=300` (configurable).

## Canonical Snapshot Binding
`compute_snapshot_fingerprint()` hashes canonical JSON (`sort_keys=True, separators=(",", ":")`) binding:
- `user_id`, `cart_id`, `cart_version`, `restaurant_id`
- `profile_version`, `constraint_version`
- Sorted items (`dish_id`, `quantity`, `unit_price_paise`, `line_total_paise`)
- `total_paise`, `currency` (`INR`)
- `delivery_location` (`city`, `latitude`, `longitude`, `source`, `address_id`)
- `effective_restrictions` (`effective_diet`, sorted `restricted_allergens`, `max_price_paise`, `price_comparison`, `max_eta_minutes`, `mandatory_restaurant_id`)

## Invalidation & Replay
- Any cart mutation, constraint update, profile update, or address update invalidates pending confirmations.
- Catalogue price drift raises `CHECKOUT_PRICE_CHANGED`; restaurant closure raises `RESTAURANT_CLOSED`; dish unavailability raises `DISH_UNAVAILABLE`.
- Replaying a consumed confirmation for an already-placed order returns `ORDER_ALREADY_PLACED` with the existing `order_id`, `order_number`, and `status`.
