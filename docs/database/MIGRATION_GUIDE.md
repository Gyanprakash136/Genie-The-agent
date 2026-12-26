# Twiggy Genie — Alembic Migration Guide

## 1. Schema Isolation & Bootstrap
- All application tables live in the `twiggy` schema (`apps/backend/app/infrastructure/database/base.py`).
- `apps/backend/migrations/env.py` configures `include_schemas=True`, `version_table_schema="twiggy"`, and `include_name` to inspect **only** `schema == "twiggy"`.
- In both online (`do_run_migrations`) and offline (`run_migrations_offline`) modes, `CREATE SCHEMA IF NOT EXISTS twiggy` is executed before migrations run, ensuring clean initialization on a fresh database.
- `run_async_migrations` explicitly calls `await connection.commit()` after `run_sync(do_run_migrations)` so DDL and `twiggy.alembic_version` updates persist.

## 2. Deterministic Revision Sequence (Phase 02)
1. `0001_schema_bootstrap` — Bootstrap `twiggy` schema
2. `0002_identity_and_profiles` — `users`, `user_profiles`, `addresses`, `access_tokens`
3. `0003_restaurants_and_catalogue` — `restaurants`, `dishes`
4. `0004_memberships_and_cart` — `restaurant_memberships`, `carts`, `cart_items`, `order_constraints`
5. `0005_checkout_and_approvals` — `checkout_confirmations`, `authorization_challenges`, `approval_events`
6. `0006_orders_and_lifecycle` — `orders`, `order_items`, `order_status_events`
7. `0007_payments` — `payment_sessions`, `payments`, `payment_webhook_events`, `refunds`
8. `0008_ops_and_logistics` — `restaurant_order_operations`, `riders`, `delivery_assignments`, `delivery_routes`, `rider_location_events`
9. `0009_ai_support_security` — `conversations`, `conversation_messages`, `tool_execution_logs`, `inference_usage`, `support_tickets`, `support_ticket_events`, `security_model_versions`, `security_incidents`, `account_risk_states`, `audit_logs`
10. `0010_outbox_notifications` — `outbox_events`, `notifications`

## 3. Common Commands
Run from `apps/backend` with `MIGRATION_DATABASE_URL` set (use Supabase Session Pooler port `5432` or Direct URL, not Transaction Pooler):
```bash
uv run alembic heads          # Verify single head
uv run alembic current        # Inspect applied revision
uv run alembic upgrade head   # Apply all migrations
uv run alembic check          # Verify zero pending ORM drift
```

## 4. Supabase Security Hardening (Managed Deployment)
Ensure `twiggy` is not exposed to Supabase PostgREST (`anon` / `authenticated` roles) by keeping `twiggy` out of exposed API schemas in Supabase Dashboard (`Settings -> API -> Exposed schemas`) and optionally revoking `USAGE` from `anon, authenticated` on `SCHEMA twiggy`.
