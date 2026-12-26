# Checkout Architecture

## Overview
Phase 07 separates cart validation, checkout preview, order confirmation, high-value additional approval, simulated payment, and atomic order creation into explicit backend stages:

1. **Cart Validation**: Revalidates active cart, restaurant availability, dish availability, dietary/allergen policies, explicit budget, and ETA.
2. **Checkout Preview (`POST /api/checkout/preview`)**: Locks the user's active cart, computes authoritative integer-paise totals and delivery ETA, computes a canonical SHA-256 `snapshot_fingerprint`, persists a version-bound `CheckoutConfirmation` (`initial_pending`), and returns an expiring opaque `confirmation_id` with `Cache-Control: no-store`.
3. **Order Confirmation (`POST /api/checkout/place`)**: Validates confirmation ownership, expiration, approval stage, cart/profile/constraint versions, current catalogue prices/availability, and `snapshot_fingerprint`.
4. **High-Value Approval (`total_paise > 200000`)**: First-stage `place_order` never creates an order; it transitions the first confirmation to `second_approval_required`, creates an `AuthorizationChallenge`, sends a `Notification`, and issues a fresh second-stage confirmation credential (`SECOND_APPROVAL_REQUIRED`).
5. **Simulated Payment**: `payment_mode = "simulated"` keeps payment state decoupled from order placement without external gateway dependencies.
6. **Atomic Order Creation**: Single PostgreSQL transaction creates `Order` (`PLACED`), immutable `OrderItem` snapshots, `OrderStatusEvent` (`PLACED`), and `OutboxEvent` (`ORDER_PLACED`), consumes the confirmation, invalidates other pending confirmations for the cart, and marks the cart `checked_out`.
