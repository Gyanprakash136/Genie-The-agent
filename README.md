<div align="center">

# Twiggy Genie

**An MCP-native food commerce platform that turns natural language into safe, authenticated ordering workflows.**

[Try Genie](https://frontend-six-topaz-ecgyp5vgkz.vercel.app/) · [Developer Portal](https://frontend-six-topaz-ecgyp5vgkz.vercel.app/#dev) · [MCP endpoint](https://68.233.110.141.sslip.io/mcp) · [API readiness](https://68.233.110.141.sslip.io/health/ready)

[![CI on main](https://github.com/Gyanprakash136/Genie-The-agent/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Gyanprakash136/Genie-The-agent/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688)
![React 19](https://img.shields.io/badge/React-19-087EA4)
![MCP](https://img.shields.io/badge/MCP-Streamable_HTTP-E87532)

[Quickstart](#quickstart) · [Architecture](#architecture) · [MCP tools](#mcp-tools) · [Evaluation](#evaluation) · [Limitations](#limitations)

</div>

## What Genie does

Ordering dinner means comparing menus, checking dietary restrictions, calculating a total and deciding whether delivery is feasible. Genie lets a customer describe those requirements in one message and refine the order in conversation.

**The LLM interprets intent. The backend decides what is eligible and executes transactions.** A recommendation must come from the catalogue. A purchase requires a current checkout preview and explicit approval.

| Component | Responsibility |
| --- | --- |
| **Twiggy Commerce Backend** | Owns the catalogue, eligibility rules, prices, cart, checkout, orders and delivery status. |
| **Twiggy MCP Server** | Exposes 11 typed tools over authenticated Streamable HTTP. REST and MCP call the same services. |
| **Genie AI Agent** | Interprets requests, asks for missing details, calls MCP tools and presents grounded results in a responsive React interface. |

## Quickstart

### A. Try the hosted application

1. Open [Genie](https://frontend-six-topaz-ecgyp5vgkz.vercel.app/), sign in and set your delivery address and dietary preferences.
2. Ask **“Find three portions of vegetarian food under ₹500, without peanuts.”**
3. Compare the returned dishes, explore a menu or say **“Add the first one.”** Check the quantity and total in the cart.
4. Request **“Review my order.”** Verify the delivery location, items and total before approving. A total above ₹2,000 requires a separate second approval.
5. Ask **“Where is my order?”** or follow the status timeline. Payments and delivery are simulated.

The [demo script](docs/demo/DEMO_SCRIPT.md) covers both approval paths, tracking and safety checks.

### B. Connect an MCP client

The hosted endpoint is **`https://68.233.110.141.sslip.io/mcp`**. Use **Streamable HTTP** with an `Authorization: Bearer` header. An ordinary browser request without a token returns HTTP 401.

Check readiness first. The official Python SDK smoke script creates a fresh evaluation identity, initializes the session, verifies the exact tool set and calls `view_cart`. The cart call is read-only. Token issuance creates an isolated customer account.

From a checkout with [backend dependencies installed](#c-run-the-project-locally), run:

```bash
API_BASE_URL=https://68.233.110.141.sslip.io
curl -fsS "$API_BASE_URL/health/ready"
uv run --project apps/backend python evals/mcp_smoke.py --base-url "$API_BASE_URL"
```

The [smoke script](evals/mcp_smoke.py) keeps the token in memory. It requires neither a local dataset nor an inference key. A successful run prints `MCP discovery and authenticated view_cart passed (11 tools).`

For a registered account, create a scoped MCP token in Genie settings. Store it in your client’s secret store. Tokens expire and can be revoked. Keep credentials out of URLs, shell traces and repositories.

**Verified clients** include the official Python MCP SDK (locked to 2.4.1) and the local Inspector CLI. The hosted SDK smoke passed in the deployment record. Cursor configuration is illustrative. Direct ChatGPT and Claude integrations remain unverified.

[Client setup and ordering tutorial](docs/mcp/CLIENT_INTEGRATION.md) · [Authentication](docs/mcp/AUTHENTICATION.md) · [Tool contracts](docs/mcp/TOOL_CONTRACTS.md)

### C. Run the project locally

Use Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js 22, pnpm 10, PostgreSQL and Redis. The setup below uses a dedicated local database. Docker Compose can start the development Redis service.

**1. Clone and install locked dependencies**

```bash
git clone https://github.com/Gyanprakash136/Genie-The-agent.git
cd Genie-The-agent
uv sync --project apps/backend --frozen
pnpm --dir apps/frontend install --frozen-lockfile
cp .env.example .env
```

**2. Configure the root `.env`**

| Setting | Local configuration |
| --- | --- |
| `DATABASE_URL`, `MIGRATION_DATABASE_URL` | Dedicated PostgreSQL connection strings using `postgresql+asyncpg://`. Use a direct migration connection. |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` for the local service below. |
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` | Your Supabase Auth project and publishable key. Configure the corresponding `VITE_SUPABASE_*` values for the browser. |
| `VITE_API_BASE_URL`, `GENIE_MCP_URL`, `CORS_ORIGINS` | Use the local API on port 8000, its `/mcp` route and the frontend origin on port 5173. |
| `LLM_PROVIDER`, `LLM_MODEL`, `GEMINI_API_KEY` | For the release configuration, use `gemini` and `gemini-2.5-flash`. Confirm your account’s free access before setting `GEMINI_FREE_TIER_CONFIRMED=true`. |

The example file has generic provider defaults. Shell variables override file values. Only public configuration belongs in `VITE_*` variables. See [environment settings](.env.example) and [authentication setup](docs/auth/AUTHENTICATION.md).

**3. Provision the authorized catalogue**

The original challenge archive and evaluation fixture are excluded from Git. Obtain the archive through an authorized private channel. The provisioner extracts the files and prepares the evaluation fixture. The repository includes [independently authored test fixtures](apps/backend/tests/unit/test_dataset_ingestion_unit.py) for isolated checks.

```bash
uv run --project apps/backend python scripts/provision_dataset.py --archive-path /private/path/to/authorized.zip
make dataset-validate
```

**4. Initialize services, migrate and seed**

```bash
docker compose --profile local-redis up -d redis
(cd apps/backend && uv run alembic upgrade head)
make dataset-seed
make dev-backend
```

**5. Start the frontend in a second terminal**

```bash
make dev-frontend
```

Open [localhost:5173](http://localhost:5173/). Check [local readiness](http://localhost:8000/health/ready) and run the SDK smoke against your local service:

```bash
uv run --project apps/backend python evals/mcp_smoke.py --base-url http://localhost:8000
```

## Developer Portal

The [public portal](https://frontend-six-topaz-ecgyp5vgkz.vercel.app/#dev) includes searchable guides, environment switching, copyable commands and an expandable schema reference. The screenshots below show the deployed, signed-out interface.

<table>
<tr>
<td width="74%"><img src="docs/assets/readme/portal.webp" alt="Desktop Developer Portal with the hosted MCP endpoint, searchable navigation and connection commands"></td>
<td width="26%"><img src="docs/assets/readme/mobile.webp" alt="Mobile documentation drawer with environment selector and section links"></td>
</tr>
</table>

[View the expanded tool reference screenshot](docs/assets/readme/tools.webp) · [Open the live schemas](https://frontend-six-topaz-ecgyp5vgkz.vercel.app/#dev/doc-tools)

## Architecture

FastAPI hosts the agent, REST routes, MCP transport and workers in one modular application. The agent reaches commerce through MCP. The model receives bounded context and structured tool definitions.

```mermaid
flowchart TB
    Customer["Customer · React UI"] -->|Sign in| Auth["Supabase Auth"]
    Customer -->|Authenticated chat| Agent
    Client["External MCP client"] -->|Bearer token| MCP
    subgraph API["FastAPI application"]
        Agent["Genie orchestrator"] --> Adapter["LLM provider interface"]
        Agent --> MCP["MCP · Streamable HTTP"]
        MCP --> Services["Shared commerce services"]
        REST["Authenticated REST"] --> Services
        Services --> Policy["Deterministic policy"]
        Services --> Checkout["Checkout and confirmation"]
        Workers["Order simulator and outbox"] --> SSE["SSE tracking"]
    end
    Customer --> REST
    Auth -.->|JWT verification| REST
    Auth -.-> Agent
    Adapter <-->|Intent and tool calls| Gemini["Gemini 2.5 Flash"]
    Services --> DB[("Supabase PostgreSQL")]
    Services -.-> Redis
    Checkout --> DB
    Workers <--> DB
    Workers --> Redis[("Redis · events and cache")]
    Redis --> SSE
    SSE --> Customer
```

| Model responsibility | Backend responsibility |
| --- | --- |
| Interpret food requests and preferences | Merge profile and order restrictions, then filter eligible candidates |
| Select a tool and propose arguments | Validate inputs, authenticate the principal and enforce scopes |
| Explain verified choices | Supply actual dishes, prices, allergens and estimated delivery times |
| Interpret a customer response | Require explicit approval, enforce confirmation state and commit the order |

[System architecture](ARCHITECTURE.md) · [Agent design](docs/agent/AGENT_ARCHITECTURE.md) · [Confirmation gate](docs/agent/CONFIRMATION_GATE.md)

### Safe ordering workflow

```mermaid
flowchart TD
    A["Natural-language request"] --> B["Structured intent and constraints"]
    B --> C["Authoritative search"]
    C --> D["Up to three grounded results"]
    D --> E["Customer selects a dish"]
    E --> F["Validate and update cart"]
    F --> G["Checkout preview"]
    G --> H{"Explicit approval?"}
    H -->|No| Stop["Stop or revise cart"]
    H -->|Yes| I{"Total above ₹2,000?"}
    I -->|Yes| J{"Second approval?"}
    J -->|No| Stop
    J -->|Yes| K["Atomic placement"]
    I -->|No| K
    K --> L["Simulated tracking via SSE"]
```

### Engineering highlights

- **Structured retrieval.** SQLAlchemy queries narrow the catalogue. Dish taxonomy and lexical relevance help rank eligible candidates alongside price, ratings and ETA. An empty search stays empty.
- **Quantity-aware budgets.** Integer paise preserve the difference between “under” and “up to.” Search accounts for portions and remaining budget. Cart changes recheck the combined total.
- **Conversation continuity.** Short-lived references let customers select a numbered option, open its menu or edit quantities. A group headcount alone does not set portions.
- **Food safety.** Dietary restrictions and known allergen exclusions apply across channels. An unsupported allergen creates a durable block when the catalogue cannot establish eligibility. Missing data never establishes safety.
- **Delivery checks.** The backend checks restaurant availability, delivery location, serviceability and ETA. The cart belongs to one restaurant.
- **Checkout integrity.** Confirmations expire and bind the customer, cart version, restrictions, location and amount. Changes or declines invalidate approvals. Placement rechecks eligibility and consumes the confirmation in the same transaction as order creation.
- **Recovery.** Idempotency and database invariants prevent duplicate placement. A lost response can be reconciled against the exact confirmation. Durable status events support tracking after refresh.

## MCP tools

| Tool | Purpose |
| --- | --- |
| `search_restaurants` | Find ranked dishes and restaurants using dietary, location, quantity, price and ETA filters. |
| `get_menu` | Inspect a restaurant’s eligible menu. |
| `set_order_constraints` | Persist order restrictions and preferences. |
| `add_to_cart` | Add an eligible dish and quantity. |
| `view_cart` | Read items, totals, restrictions and the cart version. |
| `update_cart_item` | Set an absolute quantity. |
| `remove_from_cart` | Remove a selected item. |
| `preview_order` | Recalculate checkout and issue an expiring confirmation. |
| `place_order` | Validate approval and place a simulated order or request a second approval. |
| `track_order` | Retrieve the current status and event timeline. |
| `cancel_order` | Cancel an owned order while cancellation is eligible. |

External assistants must transmit newly expressed restrictions and obtain human consent. A confirmation credential alone cannot prove consent. See the [generated schemas](apps/frontend/src/features/developer-portal/toolSchemas.ts) and [client guide](docs/mcp/CLIENT_INTEGRATION.md).

## Evaluation

The latest reviewed Gemini run used isolated PostgreSQL and Redis with fresh evaluation identities. The runner stopped on a provider rate limit. The review considers task completion and observable state.

| Model | Planned / attempted | Passed | Failed | Unresolved | Provider errors | Observed violations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemini 2.5 Flash | 25 / 24 | 19 | 3 | 2 | 1 | 0 |

**76% of planned intents passed** (19/25). Among decidable cases, **86.4% passed** (19/22). One intent was unattempted. The provider error is included in the unresolved count. No constraint violations were observed in this evaluation.

| Mean latency | p50 | p95 | Mean tool calls | Input / output tokens |
| ---: | ---: | ---: | ---: | ---: |
| 5.42 s | 5.61 s | 12.03 s | 2.42 | 158,701 / 3,357 |

These are local evaluation measurements, including the interrupted attempt. The run did not establish successful order placement. Earlier provider results are separate historical records.

[Evaluation runner](evals/run_agent.py) · [Review methodology](docs/evals/FORMAL_25_REVIEW.md) · [Provider comparison](docs/evals/FINAL_PROVIDER_COMPARISON.md)

### Verification by scope

| Check | Evidence |
| --- | --- |
| Local hotfix | 143 backend unit tests and 27 frontend tests passed. The developer reported 13 focused integration tests. The repository records a separate nine-test cart and checkout selection. |
| Earlier full integration run | 46 isolated PostgreSQL and Redis tests passed before the hotfix. |
| Hosted API | Single HTTPS observations returned 200 for `/health/live` in 296 ms and `/health/ready` in 1,393 ms. These are individual client timings. |
| MCP | Hosted SDK discovery and authenticated `view_cart` were recorded. A fresh unauthenticated request returned 401. |
| Browser | Local authenticated acceptance covered desktop and mobile ordering. The hosted public portal was inspected separately. |
| CI | The latest checked run failed at frontend tests. See the [workflow history](https://github.com/Gyanprakash136/Genie-The-agent/actions/workflows/ci.yml). |

Run `make check` for local quality checks and `pnpm --dir apps/frontend build` for the production bundle. Use separate disposable test services for integration tests. Set `REQUIRE_DATASET_TESTS=1` to require catalogue-backed coverage.

## Stack and deployment

| Responsibility | Implementation |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, TanStack Query |
| Backend | Python 3.12, FastAPI, Pydantic, SQLAlchemy, Alembic |
| AI inference | Provider-independent adapter with Gemini 2.5 Flash selected for release |
| MCP | Official Python SDK, Streamable HTTP, scoped bearer tokens |
| Identity and data | Supabase Auth and PostgreSQL |
| Cache and events | Redis, transactional outbox and Server-Sent Events |
| Hosting | Vercel frontend, Oracle Cloud E2 Micro on Ubuntu x86-64, Docker and Caddy |
| Verification | Pytest, Vitest, Ruff, mypy, ESLint, Prettier and GitHub Actions |

[Oracle configuration](infra/oracle/docker-compose.e2micro.yml) · [Deployment guide](docs/deployment/FREE_TIER_DEPLOYMENT.md) · [Hosted acceptance checklist](docs/deployment/HOSTED_ACCEPTANCE_CHECKLIST.md)

## Repository map

```text
apps/backend/       FastAPI, agent, MCP, commerce, migrations and tests
apps/frontend/      Genie workspace and Developer Portal
docs/               Architecture, security, integration and demo guides
evals/              Agent evaluation and MCP smoke runners
scripts/            Dataset provisioning, seeding and schema generation
infra/              Hosting configuration
.github/workflows/  CI jobs
```

## Limitations

- Payment and delivery are simulated. ETA uses preparation time and estimated travel time. There is no live rider GPS.
- Provider quotas and cross-region database calls can interrupt or slow requests. Hosting eligibility and free allowances can change.
- Genie can misread ambiguous quantities or fail to find a useful alternative. A customer should review the cart before approval.
- Dish replacement uses two operations. If removal fails after addition, both items may remain. Review the cart before continuing.
- The original dataset requires authorized access. The screenshots here show public documentation only.

[Security model](docs/auth/AUTHORIZATION.md) · [Data handling](docs/data/SECURITY_DATA_HANDLING.md) · [Engineering history](DEVELOPMENT_STATUS.md)
