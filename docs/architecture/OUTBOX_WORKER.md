# Outbox Worker & Idempotency

## Processing & Retry Strategy
Implemented in `app/workers/outbox_worker.py`:
- Claims due `pending` or `retry` events using `SELECT ... FOR UPDATE SKIP LOCKED`.
- Supported event types (`ORDER_PLACED`, `ORDER_ACCEPTED`, `ORDER_PREPARING`, `ORDER_OUT_FOR_DELIVERY`, `ORDER_DELIVERED`, `ORDER_CANCELLED`) insert a `Notification` with `ON CONFLICT (source_event_id) WHERE source_event_id IS NOT NULL DO NOTHING`, guaranteeing zero duplicate notifications on retries or concurrent workers.
- Unsupported event types or malformed payloads transition immediately to `dead_letter`.
- Transient failures increment `attempt_count` and schedule `retry` using bounded exponential backoff with jitter (`min(max_delay, base_delay * 2^(attempt - 1)) + jitter`), moving to `dead_letter` after `outbox_max_attempts`.
