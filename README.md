# Twiggy Genie

AI-native food ordering platform built as a modular monolith with a FastAPI commerce backend, a Streamable HTTP MCP server (`/mcp` with 11 typed tools), and a React/TypeScript Genie web application.

> **Current status:** Release-candidate preparation complete (confirmed submission deadline: **27 December 2026, 11:59 PM IST**). Hosted deployment and final push await explicit developer authorization.
> See [ARCHITECTURE.md](ARCHITECTURE.md), [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md), [docs/agent/AGENT_ARCHITECTURE.md](docs/agent/AGENT_ARCHITECTURE.md), [docs/deployment/FREE_TIER_DEPLOYMENT.md](docs/deployment/FREE_TIER_DEPLOYMENT.md), and [docs/deployment/HOSTED_ACCEPTANCE_CHECKLIST.md](docs/deployment/HOSTED_ACCEPTANCE_CHECKLIST.md).
> **Dataset Note:** `twiggy_genie_v1/` and `evals/scenarios/intents_v1.json` are excluded from Git by `.gitignore` pending redistribution permission. On a clean checkout, provision the authorized archive with `uv run --project apps/backend python scripts/provision_dataset.py --archive-path /path/to/twiggy_genie_v1.zip` (or set `TWIGGY_DATASET_ARCHIVE_URL` + optional `TWIGGY_DATASET_ARCHIVE_SHA256` and run `make dataset-provision`), then run `make dataset-seed` (`120` restaurants, `3,000` dishes).

### Developer portal

Open **Developers** in the public app navigation (`#dev`) for the MCP quickstart, authentication, official Inspector/Python client instructions, ordering guide, and all 11 generated tool schemas. Hosted MCP is explicitly marked pending; integrations that have not been tested are labelled as such. The schemas are generated from backend Pydantic models with `uv run --project apps/backend python scripts/generate_mcp_tool_docs.py`.

### Evaluation Token Endpoint
```http
POST /api/eval/token
Content-Type: application/json

{
  "diet": "veg",
  "allergens": ["peanut"],
  "city": "Bengaluru",
  "budget": 500
}
```
Returns `201 Created` (`Cache-Control: no-store`):
```json
{
  "token": "twg_eval_..."
}
```

## Technology Stack

- **Backend:** Python 3.12, `uv`, FastAPI, Uvicorn, Pydantic v2, Pydantic Settings, SQLAlchemy 2.x (async), `asyncpg`, Alembic, `redis` (asyncio), HTTPX, `structlog`, `pytest`, Ruff, `mypy`
- **Frontend:** React 19, TypeScript (strict), Vite, `pnpm`, Tailwind CSS v4, TanStack Query, Zustand, ESLint, Prettier, Vitest
- **Infrastructure:** Supabase managed PostgreSQL, Redis-compatible managed service, Docker, Docker Compose, GitHub Actions

## Prerequisites

- Python 3.12 (or `uv` to manage Python 3.12 automatically)
- `uv` (`>= 0.5`)
- Node.js 22+ and `pnpm` (`>= 10`)
- Docker & Docker Compose (optional for containerized runs and isolated integration test DBs)

## Installation

From the repository root:

```bash
make setup
```

Direct alternatives:

```bash
# Backend
cd apps/backend && uv sync

# Frontend
cd apps/frontend && pnpm install
```

## Environment Configuration

Copy `.env.example` to `.env` in the repository root and fill in your credentials:

```bash
cp .env.example .env
```

### Supabase PostgreSQL Configuration

- **`DATABASE_URL`**: Runtime async connection string (`postgresql+asyncpg://...`).
  - **Session Pooler (port 5432)** or **Direct connection**: Works with default SQLAlchemy pooling (`DB_POOL_SIZE=5`, `DB_MAX_OVERFLOW=2`, `DB_USE_NULL_POOL=false`).
  - **Transaction Pooler / PgBouncer (port 6543)**: Set `DB_USE_NULL_POOL=true` and `DB_STATEMENT_CACHE_SIZE=0` to avoid double-pooling and prepared-statement errors.
- **`MIGRATION_DATABASE_URL`**: Direct or session-mode PostgreSQL URL for Alembic migrations.
- **`TEST_DATABASE_URL`**: Must point to an isolated test database (never Supabase dev/prod).

### Redis Configuration

- **`REDIS_URL`**: Standard `redis://...` or TLS `rediss://...` connection string.
  - Do **not** pass an HTTP REST endpoint (e.g., Upstash REST `https://...`) to `REDIS_URL`; `redis.asyncio` requires the Redis wire protocol.
  - If Redis is unconfigured or unavailable, the backend starts and `/health/ready` reports `degraded` (HTTP 200) as long as PostgreSQL is healthy.

## Running Locally

```bash
# Start backend (http://localhost:8000)
make dev-backend
# or: cd apps/backend && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Start frontend (http://localhost:5173)
make dev-frontend
# or: cd apps/frontend && pnpm dev
```

## Quality Checks & Testing

```bash
make check          # Non-mutating lint, typecheck, and unit + frontend tests
make lint           # Ruff + ESLint + Prettier checks
make format         # Auto-format backend and frontend code
make typecheck      # mypy (strict) + TypeScript check
make test-unit      # Backend unit tests
make test-integration # Backend integration tests (requires TEST_DATABASE_URL)
make test-frontend  # Frontend Vitest suite
make coverage       # Backend unit test coverage report
```

## Docker

```bash
# Validate compose configuration
docker compose config -q

# Build and start backend + frontend (uses .env for managed PostgreSQL/Redis)
make docker-build
make docker-up

# Start isolated test PostgreSQL & Redis for integration tests
docker compose --profile test up -d test-postgres test-redis
```

## Troubleshooting

- **Readiness returns `503` with `postgresql: "unconfigured"`**: `DATABASE_URL` is empty in `.env`. The process is alive (`/health/live` returns `200`), but commerce readiness requires PostgreSQL.
- **`Invalid Redis URL scheme`**: Ensure `REDIS_URL` uses `redis://` or `rediss://`, not `https://`.
- **Frontend cannot reach backend**: Verify `VITE_API_BASE_URL` in `.env` and `CORS_ORIGINS` includes `http://localhost:5173`.

## MCP Smoke Test & Evaluation Runner

- **MCP Streamable HTTP Smoke (`evals/mcp_smoke.py`)**:
  Verifies `POST /api/eval/token`, Streamable HTTP `/mcp` tool discovery (`11` tools), and authenticated `view_cart` against a running backend:
  ```bash
  uv run --project apps/backend python evals/mcp_smoke.py --base-url http://127.0.0.1:8000
  ```
- **Agent Evaluation Runner (`evals/run_agent.py`)**:
  Reads validated scenarios from the locally supplied, Git-ignored `evals/scenarios/intents_v1.json` with bounded concurrency and resume support, authoritative `GET /api/orders/{order_id}` per-item safety verification (`dietary_category`, `is_jain_friendly`, `allergens`, `estimated_eta_minutes`, `approval_required` above ₹2,000), and writes `<output>.summary.json`:
  ```bash
  uv run --project apps/backend python evals/run_agent.py --base-url http://127.0.0.1:8000 --count 25 --delay-seconds 15 --allow-simulated-approval --output evals/reports/formal_25.jsonl
  ```
  **Phase 12 / 12.1 Measured 25-Intent Results (`evals/reports/formal_25.summary.json`, Groq `qwen/qwen3.8-27b`):**
  - Attempted / Evaluated: `25` / `25` (`0` infra/provider failures, `0.0` constraint violation rate)
  - Offline Reviewed Assessment ([FORMAL_25_REVIEW.md](docs/evals/FORMAL_25_REVIEW.md), [formal_25_reviewed.json](evals/reports/formal_25_reviewed.json)): `22` confirmed passed, `2` confirmed failed (`#13, #20` ungrounded dessert prices when no match found), `1` unresolved (`#5` single-turn stopped before `> ₹2,000` checkout; multi-turn high-value flow verified separately); `88.0%` overall (`22/25`), `91.7%` decidable (`22/24`).
  - Targeted Post-Fix Recheck ([targeted_postfix.json](evals/reports/targeted_postfix.json)): `#13` passed post-fix with grounded dishes (`D0169` at `Dosa Junction 7` ₹148, `D1375` at `Desi Cafe 55` ₹100); `#20` and `#5` hit Groq's `100` RPD free-tier quota (`429`) during rerun.
  - Stage 5 representative live record ([stage5_representative.json](evals/reports/stage5_representative.json), Groq `openai/gpt-oss-20b`) contains six cases with no recorded turn failures. It is not a validated task-success benchmark: the case labelled clarification returned recommendations rather than a clarifying question.
  - Avg Tool Calls: `1.24` | Latency: `30297.44 ms` avg (`p50: 28097 ms`, `p95: 68520 ms`; raw Groq inference `1200.6 ms` avg across `82` calls; tool + `eu-west-1` DB round-trips account for remainder)
  - Token Usage: `159,999` input / `6,529` output (Groq free tier)
  - Deployment Guide: [docs/deployment/FREE_TIER_DEPLOYMENT.md](docs/deployment/FREE_TIER_DEPLOYMENT.md)

## Known Limitations & Demo Checklist

- Simulated payment & simulated order lifecycle (`OrderSimulatorWorker` / `OutboxWorker`) — no real payment gateway or live rider GPS.
- External MCP clients (Claude, ChatGPT, MCP Inspector) require a valid bearer token from `POST /api/eval/token` or an authenticated customer MCP token when connecting to `/mcp`.
- Clean-checkout demo sequence once `.env` credentials are populated:
  1. Provision authorized dataset (if not already present): `uv run --project apps/backend python scripts/provision_dataset.py --archive-path /path/to/twiggy_genie_v1.zip`
  2. Apply migrations & seed: `cd apps/backend && uv run alembic upgrade head && cd ../.. && make dataset-seed`
  3. Start backend (`env -u GEMINI_API_KEY make dev-backend` for local Gemini 2.5 Flash `.env` isolation) and frontend (`make dev-frontend`).
  4. Follow [docs/demo/DEMO_SCRIPT.md](docs/demo/DEMO_SCRIPT.md) for the 8-step walkthrough, and [docs/deployment/HOSTED_ACCEPTANCE_CHECKLIST.md](docs/deployment/HOSTED_ACCEPTANCE_CHECKLIST.md) after deploying.

### Fresh GPT-OSS & Gemini 2.5 Flash Acceptance Checkpoints

- **GPT-OSS (`groq/openai/gpt-oss-20b`, historical local run):** `25` attempted (`evals/reports/formal_gpt_oss_current.summary.json`), partial manual review found `4` task failures (`#1`, `#4`, `#13`, `#20`) and `1` unresolved (`#5`) before the semantic retrieval and constraint-parsing fixes.
- **Gemini 2.5 Flash (`gemini/gemini-2.5-flash`, post-fix local run):** `25` attempted / `25` evaluated (`evals/reports/formal_25_gemini_current.jsonl` & `.summary.json`), `0` infra/provider failures, `0.0` constraint violation rate, `2.56` avg tool calls, `5581.48 ms` avg latency (`p50: 4757 ms`, `p95: 10801 ms`), with `21/25` confirmed passed (`84.0%` overall, `87.5%` decidable), `3` failed (`#5`, `#15`, `#18`), and `1` unresolved (`#20`). The historical Qwen `88%` benchmark remains unchanged.
- **Gemini 2.5 Flash RC Evaluation (`evals/reports/formal_gemini_rc_20261227.jsonl` & `formal_gemini_rc_reviewed.json`):** `25` attempted / `24` evaluated (`1` `LLM_PROVIDER_ERROR` on `#16`, `0` constraint violations, `2.44` avg tool calls, `5,561.8 ms` mean latency, `p50: 4,974 ms`, `p95: 10,600 ms`, `163,980` input / `2,995` output tokens), with `19/25` confirmed passed (`76.0%` overall, `82.6%` decidable), `4` failed (`#5, #13, #14, #15`), and `1` unresolved (`#20`). **Recommended default deployment provider:** `gemini` (`gemini-2.5-flash`).
- **NVIDIA 25-Intent Formal Review (`evals/reports/formal_nvidia_rc_reviewed.json`, [NVIDIA_FINAL_REVIEW.md](docs/evals/NVIDIA_FINAL_REVIEW.md)):** `25` attempted / `25` evaluated (`0` provider failures, `0` constraint violations, `1.64` avg tool calls, `8,589.32 ms` mean latency, `p50: 7,304 ms`, `p95: 20,009 ms`, `189,231` input / `14,670` output tokens), with `15/25` confirmed passed (`60.0%` overall, `62.5%` decidable), `9` failed, and `1` unresolved (`#20`).
- **Consolidated Release-Candidate Verification:** `make check` (`139` backend unit tests, `23` frontend Vitest tests across 6 files, Ruff, ESLint, Prettier, `mypy`, `tsc`), `pnpm build` (`597ms`), and the complete isolated PostgreSQL + Redis backend suite (**180 passed, 0 failed, 0 skipped** in `33.93s`) all passed on the final working tree.
- **Demonstration Script:** See [docs/demo/DEMO_SCRIPT.md](docs/demo/DEMO_SCRIPT.md) for the 8-step end-to-end walkthrough.
- **Authenticated Browser Acceptance:** Completed locally against Supabase Auth & PostgreSQL (confirmed Supabase test account) across desktop (`1280x800`) and mobile (`390x844`), Liquid Glass `#login`/`#signup`, onboarding, profile/address management, live Gemini recommendations, `View menu`, cart mutations, full delivery-address checkout, standard & high-value (`> ₹2,000`) orders, SSE order tracking, cancellation, notifications, MCP token lifecycle, and logout. Hosted deployment acceptance awaits push/deploy authorization.
