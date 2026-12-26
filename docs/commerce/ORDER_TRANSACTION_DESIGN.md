# Order Transaction & Locking Design

## Lock Hierarchy
All mutating checkout and order operations acquire row locks in deterministic order to prevent deadlocks:
1. `twiggy.users` (`SELECT ... FOR UPDATE` on `user_id`)
2. `twiggy.carts` (`SELECT ... FOR UPDATE` on active cart)
3. `twiggy.order_constraints` (`SELECT ... FOR UPDATE`)
4. `twiggy.checkout_confirmations` (`SELECT ... FOR UPDATE` by `confirmation_digest`)
5. `twiggy.authorization_challenges` (`SELECT ... FOR UPDATE`)
6. Catalogue rows during `place_order`: `twiggy.restaurants` first, then `twiggy.dishes` ordered by `id ASC`.

## Atomic Order Placement
Inside one PostgreSQL `READ COMMITTED` transaction:
1. Lock user, confirmation, cart, restaurant, and dishes.
2. Revalidate ownership, expiration, approval stage, versions, catalogue availability/prices, policy rules, and `snapshot_fingerprint`.
3. Insert `Order` (`status = PLACED`), immutable `OrderItem` snapshots, `OrderStatusEvent` (`PLACED`), and `OutboxEvent` (`ORDER_PLACED`).
4. Mark confirmation `consumed`, invalidate other pending confirmations for the cart, mark cart `checked_out` (`version + 1`), and record `AuditLog`.
5. Commit; any exception rolls back all writes atomically.

## Duplicate Order Prevention
- Database unique constraints on `orders.cart_id` and `orders.checkout_confirmation_id` guarantee at most one order per cart and per confirmation under concurrent `place_order` races.
