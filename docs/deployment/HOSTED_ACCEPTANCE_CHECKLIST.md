# Twiggy Genie — Hosted Acceptance & Release Checklist

## Release & Submission Summary
- **Submission Deadline (Confirmed):** 27 December 2026, 11:59 PM IST
- **GitHub Repository:** `https://github.com/Gyanprakash136/Genie-The-agent`
- **Release Branch:** `main`
- **Live Frontend URL:** `https://frontend-mlq7swmyl-gyanprakash136s-projects.vercel.app` (Vercel)
- **Public HTTPS MCP Endpoint:** `https://68.233.110.141.sslip.io/mcp` (Oracle Cloud E2 Micro + Caddy)
- **Health Endpoints:** `https://68.233.110.141.sslip.io/health/ready` and `https://68.233.110.141.sslip.io/health/live`
- **Developer Portal URL:** `https://frontend-mlq7swmyl-gyanprakash136s-projects.vercel.app/#dev`
- **Demo Instructions:** [`docs/demo/DEMO_SCRIPT.md`](../demo/DEMO_SCRIPT.md)
- **Latest Gemini 2.5 Flash Evaluation Summary:** `19/25` confirmed passes (`76%` overall planned-intent success, `86.4%` success among decidable cases, `0` observed constraint violations, `3` failed `#5/#11/#15`, `2` unresolved `#20` and rate-limited `#24`, `#25` not run).
- **Known Limitations:** Simulated payments & order lifecycle (`OrderSimulatorWorker`/`OutboxWorker`), Haversine ETA estimates, non-atomic 2-step dish replacement, and pending organizer clearance for dataset redistribution / hosted seeding.

Replace `BACKEND_URL` (e.g. `https://api.example.com` or `https://<oci-ip>.sslip.io`) and `FRONTEND_URL` (e.g. `https://twiggy-genie.vercel.app`) with your deployed endpoints.

## 1. Backend Liveness & Readiness
```bash
curl -sf "$BACKEND_URL/health/live"
curl -sf "$BACKEND_URL/health/ready"
```
Expected: `{"status":"ready","services":{"postgresql":"healthy","redis":"healthy"}}`.

## 2. Evaluation Token Creation
```bash
EVAL_TOKEN=$(curl -sf -X POST "$BACKEND_URL/api/eval/token" \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['token'])")
```

## 3. Official MCP Discovery & 4. Authenticated `view_cart`
```bash
uv run --project apps/backend python evals/mcp_smoke.py --base-url "$BACKEND_URL"
```
Expected: `MCP discovery and authenticated view_cart passed (11 tools).`

Optional interactive check via MCP Inspector CLI:
```bash
npx @modelcontextprotocol/inspector --cli "$BACKEND_URL/mcp" \
  --transport http \
  --header "Authorization: Bearer $EVAL_TOKEN" \
  --method tools/list
```

## 5. Standard Checkout & 6. High-Value Second Approval (`> ₹2,000`)
Using the isolated `$EVAL_TOKEN`:
1. `GET $BACKEND_URL/api/catalogue/restaurants/R001/menu` (or `POST /api/search/dishes`) to pick an eligible dish (`D0001`..`D3000`).
2. `POST $BACKEND_URL/api/cart/items` with `{"dish_id":"<D_ID>","quantity":1}`.
3. `POST $BACKEND_URL/api/checkout/preview` -> capture `confirmation_id`.
4. `POST $BACKEND_URL/api/checkout/place` -> verify `PLACED` order (`TWG-...`).
5. Repeat with `quantity` chosen so `total_paise > 200000`:
   - First `POST /api/checkout/place` returns `409` `ADDITIONAL_APPROVAL_REQUIRED` with `challenge_id`.
   - `POST /api/checkout/approvals/$CHALLENGE_ID/approve` -> then `POST /api/checkout/place` with second confirmation completes placement.

## 7. SSE Order Tracking
```bash
curl -N -H "Authorization: Bearer $EVAL_TOKEN" \
  -H "Accept: text/event-stream" \
  "$BACKEND_URL/api/orders/$ORDER_ID/events"
```
Expected: unbuffered SSE `status_changed` / `snapshot` events as `OrderSimulatorWorker` advances `PLACED` -> `ACCEPTED` -> `PREPARING` -> `OUT_FOR_DELIVERY` -> `DELIVERED`.

## 8. Desktop (`1280x800`) & Mobile (`390x844`) Browser Acceptance
1. Open `$FRONTEND_URL/#login` on desktop and mobile.
2. Verify sign-in with confirmed Supabase account, session restoration on reload, profile & default address display, natural-language Genie search, `View menu`, cart mutation, full delivery-address checkout preview, standard & high-value orders, `#app/orders` tracking & cancellation, and `Log Out`.

## 9. Developer Portal (`#dev`) Hosted Configuration
1. Open `$FRONTEND_URL/#dev`.
2. Switch Environment selector and verify quickstart commands, 11-tool reference, and evaluation token helper work against `$BACKEND_URL`.
