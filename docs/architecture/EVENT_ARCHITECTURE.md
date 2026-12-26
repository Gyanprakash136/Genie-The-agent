# Event-Driven Architecture

## Transactional Outbox + Redis Pub/Sub
1. Every order placement or lifecycle transition (`PLACED`, `ACCEPTED`, `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`, `CANCELLED`) inserts an `OrderStatusEvent` (with unique `(order_id, sequence_number)`) and an `OutboxEvent` in the same PostgreSQL transaction.
2. `OutboxWorker` processes outbox rows asynchronously, creates durable `Notification` records in PostgreSQL, and publishes compact JSON events to Redis Pub/Sub (`twiggy:events:user:{user_id}`) **after** the PostgreSQL commit.
3. Redis is strictly best-effort real-time fan-out; if Redis is unavailable, all order transitions, notifications, and SSE catch-up remain intact in PostgreSQL.
