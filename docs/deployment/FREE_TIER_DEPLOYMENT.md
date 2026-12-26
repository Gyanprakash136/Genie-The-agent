# Twiggy Genie — Free-Tier Production Deployment Guide

## 1. Recommended Free-Tier Stack

| Component | Free-Tier Provider | Notes & Limitations |
| --- | --- | --- |
| **Frontend (SPA)** | Vercel / Cloudflare Pages | Set Vercel Root Directory to `apps/frontend` (uses [apps/frontend/vercel.json](file:///Users/gyanprakash09/Developer/Twiggy-genie/apps/frontend/vercel.json)); set `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`. |
| **Backend + MCP + Workers** | Render / Koyeb / Fly.io (Docker `apps/backend/Dockerfile`, [render.yaml](file:///Users/gyanprakash09/Developer/Twiggy-genie/render.yaml)) | Free web services sleep after ~15 min inactivity (cold start ~30–50s); run 1 Uvicorn worker (`PORT=8000`) so in-process `OrderSimulatorWorker` & `OutboxWorker` run reliably. |
| **PostgreSQL + Auth** | Supabase Free Tier | 500 MB DB; use Session Pooler (`5432`) or Transaction Pooler (`6543` with `DB_USE_NULL_POOL=true`, `DB_STATEMENT_CACHE_SIZE=0`). |
| **Managed Redis** | Upstash Redis Free / Redis Cloud Free | Use `rediss://...` wire-protocol URL (never `localhost`, never `https://` REST URL). If omitted, `/health/ready` returns `200` (`degraded`) using PostgreSQL directly. |
| **LLM Inference** | GroqCloud Free Tier | Verified `qwen/qwen3.8-27b` & `openai/gpt-oss-20b` at `8,000` TPM / `100` RPD; multi-tool turns may hit `429` retry-after delays under concurrent load. |

## 2. Production Environment Variables

Never use `127.0.0.1` or `localhost` for `REDIS_URL` or `VITE_API_BASE_URL` in cloud hosting:

- `APP_ENV=production`, `DEBUG=false`
- `DATABASE_URL=postgresql+asyncpg://...` (`?ssl=require`)
- `MIGRATION_DATABASE_URL=postgresql+asyncpg://...` (port `5432` direct/session pooler for Alembic)
- `REDIS_URL=rediss://...` (managed TLS Redis, or leave empty for degraded-mode without Redis)
- `GENIE_MCP_URL=http://127.0.0.1:8000/mcp` (internal loopback inside the backend container when running 1 worker, or your public `https://<backend-domain>/mcp` if scaling horizontally)
- `SUPABASE_URL=https://<project_ref>.supabase.co`, `SUPABASE_PUBLISHABLE_KEY=<anon_key>`
- `CORS_ORIGINS=["https://<frontend-domain>"]`
- `LLM_PROVIDER=groq`, `LLM_MODEL=qwen/qwen3.8-27b`, `GROQ_API_KEY=<key>`
- `ORDER_SIMULATOR_ENABLED=true`, `OUTBOX_WORKER_ENABLED=true`

## 3. Database Migration, Seeding & Auth Setup

1. Run Alembic migrations before starting traffic:
   ```bash
   cd apps/backend && uv run alembic upgrade head
   ```
2. Seed the `120` restaurants and `3,000` dishes idempotently:
   ```bash
   uv run --project apps/backend python scripts/seed_dataset.py
   ```
3. In **Supabase Dashboard → Authentication → URL Configuration**:
   - Set **Site URL** to `https://<frontend-domain>`.
   - Add `https://<frontend-domain>/**` to **Redirect URLs**.
   - Ensure email confirmation is configured as desired (when enabled, new signups must verify email before password login issues a JWT).
4. **SSE Streaming**: FastAPI emits `text/event-stream` on `/api/chat/conversations/{id}/messages` and `/api/orders/{id}/events` with `Cache-Control: no-cache`; ensure any reverse proxy does not buffer SSE responses.

## Readiness checkpoint — 2026-12-26

This guide is a deployment sketch, not a verified production topology. The earlier provider table is not a guarantee of current free availability. [Render's current free-tier documentation](https://render.com/docs/free) says its free services are not for production and spin down after inactivity; a sleeping process cannot advance this application's in-process workers, and process-local confirmation secrets may be lost. [Hugging Face's Spaces documentation](https://huggingface.co/docs/hub/en/spaces-overview) currently states that creating compute Spaces requires a paid plan, so do not assume its Docker hosting is free. [Supabase documents](https://supabase.com/docs/guides/platform/free-project-pausing) possible inactivity pauses on the free plan. Verify account-specific entitlements and charges before selecting any host; no provider has been provisioned or deployed in this checkpoint.

Production readiness remains blocked on agent constraint correctness, complete live provider and authenticated browser acceptance, hosted MCP/SSE and worker recovery tests, safe secrets and dataset publication review, and an appropriate hosting plan for durable background work. Simulated payments and delivery state are not real payment processing or live GPS.

## Acceptance checkpoint and deployment sequence — 2026-12-26

No host was provisioned or deployed. For a review/demo deployment after explicit authorization:

1. Confirm the repository's challenge eligibility and dataset redistribution permission; add migration `0016_user_unverified_allergens.py` to the reviewed release commit. Arrange the source dataset privately if redistribution is not permitted.
2. Confirm free-plan eligibility and quotas for each selected service. [Render](https://render.com/docs/free) says free web services spin down after inactivity and are not for production; [Supabase](https://supabase.com/docs/guides/platform/free-project-pausing) may pause inactive free projects. The free-tier sketch is not an always-on production architecture for simulator/outbox workers.
3. Configure backend environment-managed secrets for PostgreSQL, Supabase Auth, Redis and the approved Groq key; set `LLM_PROVIDER=groq`, `LLM_MODEL=openai/gpt-oss-20b`, explicit HTTPS frontend `CORS_ORIGINS`, and the correct internal `GENIE_MCP_URL`. Configure exactly one worker while confirmation secrets remain process-local. Verify provider billing status before inference.
4. Back up and review the managed target before running `cd apps/backend && uv run alembic upgrade head` against the intended migration URL. Seed only through the validated dataset process and verify the counts. Never point destructive test fixtures at this database.
5. Build the frontend with `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, and `VITE_SUPABASE_PUBLISHABLE_KEY`. These are browser-visible build-time values: do not supply a Supabase service-role key, database password, or other secret. The Dockerfile copies `public/` and pins pnpm 10.34.10; a local build with dummy public values passed.
6. Configure Supabase site/redirect URLs and ensure the reverse proxy supports unbuffered SSE and the public HTTPS `/mcp` endpoint. Verify `/health/live` and `/health/ready`; configure Redis with the documented degraded-mode policy. Verify simulator/outbox recovery after restarts and confirm how workers run when the host sleeps.
7. With a dedicated test customer, complete email confirmation, authenticated desktop/mobile ordering and account isolation, including both approval stages and recovery. Run the official MCP smoke and a separately reported formal evaluation within confirmed free quota. Hosted acceptance is a release blocker, not established by local tests.

The local `docker compose config -q` check passed. No managed database was modified in this checkpoint, and deployment still requires the developer's explicit authorization.

A clean public checkout excludes both the challenge dataset and `evals/scenarios/intents_v1.json`. Dataset-dependent integration and evaluation jobs require an authorized private provisioning mechanism if redistribution is not permitted; do not add the files to Git without permission.
