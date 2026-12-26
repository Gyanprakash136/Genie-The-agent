# Order Cancellation Policy

## Allowed States
- Customers may cancel orders in `PLACED` or `ACCEPTED` via `POST /api/orders/{order_id}/cancel` (`order:cancel` scope).
- Orders in `PREPARING`, `OUT_FOR_DELIVERY`, or `DELIVERED` return `409 ORDER_NOT_CANCELLABLE`.
- Cancelling an already `CANCELLED` order returns an idempotent `200` response (`already_cancelled: true`) without creating duplicate status events.

## Transactional Atomicity
`OrderService.cancel_order` acquires `SELECT ... FOR UPDATE` on the order row, revalidates the FSM transition to `CANCELLED`, sets `cancelled_at`, clears `next_transition_at = NULL`, appends `OrderStatusEvent` with monotonic `sequence_number`, inserts `ORDER_CANCELLED` into `outbox_events`, and records `AuditLog` in a single transaction.
