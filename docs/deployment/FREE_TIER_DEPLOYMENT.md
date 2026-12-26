# Twiggy Genie — Free-Tier Production Deployment Guide

## 1. Recommended Free-Tier Stack

| Component | Free-Tier Provider | Notes & Limitations |
| --- | --- | --- |
| **Frontend (SPA)** | Vercel / Cloudflare Pages | Build `apps/frontend` (`pnpm build`); set `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`. |
| **Backend + MCP + Workers** | Render / Koyeb / Fly.io (Docker `apps/backend/Dockerfile`) | Free web services sleep after ~15 min inactivity (cold start ~30–50s); run 1 Uvicorn worker so in-process `OrderSimulatorWorker` & `OutboxWorker` run reliably. |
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
