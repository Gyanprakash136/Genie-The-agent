# Server-Sent Events (SSE) Streaming

## Endpoint & Authentication
- `GET /api/orders/{order_id}/events` requires `order:read` scope via `Authorization: Bearer <token>` (never query-string tokens) and verifies order ownership before streaming.
- No database transaction is held open across the stream lifetime.

## Reconnection & Recovery
1. Subscribes to `twiggy:events:user:{user_id}` in Redis Pub/Sub first to avoid missing events during catch-up.
2. Reads missed `OrderStatusEvent` rows from PostgreSQL (`sequence_number > Last-Event-ID`) in a short read-only session.
3. Deduplicates live Redis messages and periodic PostgreSQL catch-up polls by `sequence_number`, emitting SSE frames (`id: <seq>`, `event: order_status`, `data: <json>`) and `: heartbeat` comments.
4. On disconnect or shutdown, unsubscribes and closes the Redis Pub/Sub connection cleanly.
