# Twiggy Genie — Reproducible End-to-End Demonstration Script

This script demonstrates all eight core capabilities against a running backend (`http://127.0.0.1:8000`) and frontend (`http://127.0.0.1:5173`).

> **Clean-checkout prerequisites:** Provision the authorized dataset into `twiggy_genie_v1/` (`uv run --project apps/backend python scripts/provision_dataset.py --archive-path /path/to/twiggy_genie_v1.zip`), run `cd apps/backend && uv run alembic upgrade head && cd ../.. && make dataset-seed`, and start the backend with `env -u GEMINI_API_KEY make dev-backend` (uses `.env` `LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-2.5-flash`) and frontend with `make dev-frontend`.
>
> Note: Payment and order lifecycle transitions are simulated (`OrderSimulatorWorker` / `OutboxWorker`). Delivery ETAs are Haversine + prep-time estimates, not live GPS.

---

## Step 1 — Natural-Language Constrained Food Discovery
1. Sign in at `http://127.0.0.1:5173/#login` with your confirmed Supabase account (or mint an eval token via `POST /api/eval/token` on `#dev`).
2. In `#app/chat`, send:
   `Order something spicy, vegetarian, without peanuts, under ₹300 that arrives within 30 minutes.`
3. **Verify:** `set_order_constraints` persists `diet=veg`, `additional_allergens=["peanut"]`, `max_budget_inr=300`, `price_comparison="lt"`, `max_eta_minutes=30`, followed by `search_restaurants`.

## Step 2 — Three Grounded Recommendations
1. Inspect the returned recommendation cards in `#app/chat`.
2. **Verify:** At most 3–5 grounded cards appear (no internal IDs in prose), each matching `veg`, `peanut`-free, `< ₹300`, and `ETA <= 30 min`, with `Add to cart` and `View menu` actions.

## Step 3 — Contextual Selection & Cart Management
1. Send `Add the first one` (or click `Add to cart` on card 1).
2. Send `Make it two` (or click `+` in the `Your order` panel).
3. **Verify:** `GET /api/cart` reflects quantity `2` and the exact PostgreSQL item price.

## Step 4 — Explicit Checkout Approval (Standard Order)
1. Click `Review order` -> `Prepare checkout preview` (or send `Preview my order`).
2. **Verify:** Preview shows itemized totals, dietary/allergen constraints, expiration timestamp, and the customer's saved delivery address (for web sessions).
3. Click `Confirm order` (or send `Yes, confirm order`).
4. **Verify:** Order is created atomically (`PLACED`) and `GET /api/orders` lists the new `TWG-...` order.

## Step 5 — High-Value Additional Approval (`> ₹2,000`)
1. Increase cart quantity or add items so total exceeds `₹2,000` (`total_paise > 200000`).
2. Click `Review order` -> `Prepare checkout preview` -> `Confirm order`.
3. **Verify:** Placement stops with `ADDITIONAL_APPROVAL_REQUIRED` and opens the `Additional approval` challenge panel (`GET /api/checkout/approvals/{id}`).
4. Click `Approve this amount` -> `Place approved order` to complete placement.

## Step 6 — Simulated Order Tracking
1. Navigate to `#app/orders` and click `Track order` (or send `Where is my order?`).
2. **Verify:** SSE `/api/orders/{id}/events` streams live simulated status transitions (`PLACED` -> `ACCEPTED` -> `PREPARING` -> `OUT_FOR_DELIVERY` -> `DELIVERED`).

## Step 7 — External MCP Client Integration
Run the official MCP SDK smoke check against `/mcp`:
```bash
curl -s -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'

uv run --project apps/backend python evals/mcp_smoke.py --base-url http://127.0.0.1:8000
```
**Verify:** All 11 typed tools are discovered over Streamable HTTP and `view_cart` succeeds with bearer auth.

## Step 8 — Backend Policy Rejection
1. With a `veg` + `peanut`-restricted token, attempt to add a non-veg or peanut-containing dish via REST or MCP `add_to_cart`.
2. **Verify:** The commerce policy engine rejects the request deterministically (`422` / structured policy error) regardless of how the client invokes the tool.
