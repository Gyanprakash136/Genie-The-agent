# Twiggy Genie

**An MCP-native food commerce platform that turns natural language into safe, authenticated ordering workflows.**

[![CI on main](https://github.com/Gyanprakash136/Genie-The-agent/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Gyanprakash136/Genie-The-agent/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688)
![React 19](https://img.shields.io/badge/React-19-087EA4)
![MCP](https://img.shields.io/badge/MCP-Streamable_HTTP-E87532)

![Twiggy Genie Landing Page](docs/assets/screenshots/01-landing-hero.png)

## Live Links & Demo

| Surface | URL |
| --- | --- |
| **Hosted Web Application** | [https://genie-the-agnet-twiggy.vercel.app/](https://genie-the-agnet-twiggy.vercel.app/) |
| **Developer Documentation Portal** | [https://genie-the-agnet-twiggy.vercel.app/#dev](https://genie-the-agnet-twiggy.vercel.app/#dev) |
| **Streamable HTTP MCP Endpoint** | `https://68.233.110.141.sslip.io/mcp` |
| **Backend Readiness Probe** | [https://68.233.110.141.sslip.io/health/ready](https://68.233.110.141.sslip.io/health/ready) |
| **End-to-End Demo Video (1.5x, MP4)** | [Watch / Download Demo (`1m 10s`, `v1.0.0-demo`)](https://github.com/Gyanprakash136/Genie-The-agent/releases/download/v1.0.0-demo/twiggy-genie-demo.mp4) |

![Twiggy Genie Demo Preview](docs/assets/demo-preview.gif)

---

## Problem Statement & Motivation

Traditional food delivery interfaces force users to manually jump across restaurant listings, dietary filters, allergen checks, budget comparisons, and ETA estimates. Yet customers naturally express multi-constraint requests in a single sentence:

> *"Find vegetarian food in Bengaluru under ₹500, without peanuts, and order two portions of the first one."*

Bridging natural language and transactional food commerce requires solving two problems simultaneously:
1. **Flexible intent understanding** across multi-turn refinements, ordinals, and portion changes.
2. **Deterministic safety and transactional integrity** so an LLM can never invent prices, weaken dietary/allergen rules, or place an unapproved order.

## What Makes Twiggy Genie Different

**The LLM interprets intent. The backend owns eligibility, pricing, and transactions.**

- **Structured, deterministic retrieval:** PostgreSQL filters eligible dishes by city, restaurant availability, diet, allergens, and budget before ranking the top three results.
- **Zero hallucinated commerce state:** Recommendations, cart totals, ETAs, and checkout previews are rendered from typed backend records, not free-form model prose.
- **MCP-first architecture:** The Genie web agent and external AI clients (MCP Inspector, Python MCP SDK, compatible clients) share the exact same 11 typed tools over Streamable HTTP.
- **Fail-closed safety & approval:** Dietary/allergen policies, cross-city delivery rejection, explicit checkout confirmation, and second approval above ₹2,000 are enforced server-side.

---

## Visual Product Walkthrough

### 1. Authentication & Onboarding
Customers sign in via Supabase Auth (`#login`) and configure their persistent dietary profile, restricted allergens, default budget, and delivery addresses.

| Sign In (`#login`) | Dietary Preferences & Addresses (`#app/settings`) |
| --- | --- |
| ![Login Screen](docs/assets/screenshots/02-auth-login.png) | ![Dietary Preferences and Allergens](docs/assets/screenshots/10-preferences-allergens.png) |

### 2. Genie Workspace & Natural-Language Discovery
Authenticated users enter the Genie workspace (`#app/chat`), request food in natural language, and receive up to three grounded, interactive recommendation cards with portion selectors, **Add to cart**, and **View menu**.

| Authenticated Workspace | Top-Three Recommendation Cards |
| --- | --- |
| ![Genie Workspace](docs/assets/screenshots/03-genie-workspace.png) | ![Food Discovery Cards](docs/assets/screenshots/04-food-discovery-cards.png) |

### 3. Menu Exploration & Conversational Cart Continuity
Customers can explore a restaurant's eligible menu, select dishes conversationally (*"Add the first one"*, *"Make it two"*), and watch the authoritative cart panel synchronize immediately.

| Restaurant Menu Discovery | Conversational Selection & Live Cart |
| --- | --- |
| ![Restaurant Menu Cards](docs/assets/screenshots/05-restaurant-menu-cards.png) | ![Conversational Cart Update](docs/assets/screenshots/06-conversational-cart-update.png) |

### 4. Checkout Review, Placement & Live Tracking
Before any order is created, the backend issues a version-bound checkout confirmation displaying exact items, total in INR, delivery address, and estimated ETA. Payments and delivery transitions are simulated asynchronously via `OrderSimulatorWorker` and SSE.

| Checkout Review Ticket | Order Placed & Live SSE Tracking |
| --- | --- |
| ![Checkout Review](docs/assets/screenshots/07-checkout-review.png) | ![Order Tracking](docs/assets/screenshots/09-order-tracking.png) |

### 5. Developer Portal & Responsive Mobile Experience
The built-in Developer Portal (`#dev`) documents the Streamable HTTP endpoint, isolated evaluation token flow, and all 11 typed MCP tools. Both the customer workspace and developer portal adapt cleanly to mobile (`390×844`).

| Developer Portal (`#dev`) | MCP Tool Reference | Mobile Workspace & Portal (`390×844`) |
| --- | --- | --- |
| ![Developer Portal](docs/assets/screenshots/11-developer-portal.png) | ![MCP Tool Reference](docs/assets/screenshots/12-mcp-tool-reference.png) | ![Mobile Workspace](docs/assets/screenshots/13-mobile-workspace.png) |

---

## End-to-End Customer Journey

1. **Authenticate:** Sign in via Supabase Auth or mint an isolated evaluation token via `POST /api/eval/token`.
2. **Discover:** Ask Genie in natural language; the backend filters eligible dishes in PostgreSQL and emits `recommendations_updated` with conversation-scoped `reference_id`s.
3. **Select & Refine:** Say *"Add the first one"* or *"Make it two"*, or click **Add to cart** / **View menu** directly on a card.
4. **Review:** Request *"Review my order"* or click **Review order** to inspect the confirmation-bound delivery address, items, and INR total.
5. **Confirm:** Explicitly approve the checkout preview (orders strictly exceeding ₹2,000 require a second authorization challenge).
6. **Track:** Follow simulated order transitions (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`) via live SSE.

---

## System Architecture

```mermaid
flowchart TB
    subgraph Clients["Customer & Developer Interfaces"]
        WEB["Vercel Frontend<br/>React 19 + TypeScript + Vite"]
        MCP_CLIENT["External MCP Clients<br/>MCP Inspector / Python SDK"]
    end

    subgraph Edge["Oracle Cloud (Hyderabad · E2 Micro)"]
        CADDY["Caddy Reverse Proxy<br/>TLS + Unbuffered SSE"]
        API["FastAPI Modular Monolith<br/>REST API + /mcp Streamable HTTP"]
        ORCH["Genie Agent Orchestrator<br/>CanonicalContext + FailoverLLMProvider"]
        WORKERS["Background Workers<br/>OrderSimulator + Outbox"]
        REDIS["Redis 7<br/>Cache + Ephemeral Rate/State"]
    end

    subgraph Data["Supabase (Europe)"]
        PG["PostgreSQL<br/>Authoritative Commerce & Memory"]
        AUTH["Supabase Auth<br/>JWT / JWKS Verification"]
    end

    subgraph LLM["Hosted LLM Inference"]
        GEMINI["Primary: Gemini 2.5 Flash"]
        NVIDIA["Fallback: NVIDIA Nemotron 3.5 Super VL"]
    end

    WEB -->|HTTPS + SSE| CADDY
    MCP_CLIENT -->|Bearer + Streamable HTTP| CADDY
    CADDY --> API
    API --> AUTH
    API --> ORCH
    API --> REDIS
    ORCH -->|MCP Tools| API
    ORCH -->|Primary| GEMINI
    ORCH -->|Circuit-Breaker Fallback| NVIDIA
    API --> PG
    WORKERS --> PG
```

---

## AI Orchestration & Provider-Independent Memory

- **Canonical JSON Conversation Memory (`CanonicalContext` v1):** On every turn, `context_builder.py` reconstructs a bounded, provider-independent JSON snapshot from PostgreSQL (`schema_version`, `current_state`, deterministic `compact_summary`, `effective_constraints`, non-expired `valid_recommendation_refs`, authoritative `active_cart`, sanitized `completed_tool_results`, `pending_action`, and bounded `recent_messages`) with zero extra LLM summarization calls.
- **Conversation-Scoped References & Quantity Continuity:** `references.py` binds up to three recommendations to a timestamped `reference_id` with a 10-minute TTL and preserves explicit portion quantities across discovery and cart mutations; stale `reference_id` requests fail with HTTP `409`.
- **Safe LLM Failover (`FailoverLLMProvider`):**
  - Primary `gemini` (`gemini-2.5-flash`) with single-shot fallback to `nvidia` (`nvidia/nemotron-3.5-super-vl-120b-a12b`) on eligible `429` rate-limit/quota, timeout, or `5xx` outage errors.
  - **Circuit Breaker & Boundary Rules:** Trips after consecutive eligible failures with bounded cooldown (`60s` default); never fails over on HTTP `400`/`422` client or commerce policy rejections, never fails over after partial stream emission, strips provider-specific metadata (e.g., Gemini `thoughtSignature`), and never replays completed cart or order mutations.

---

## Safety, Authentication & Transactional Guarantees

- **Dietary & Allergen Enforcement:** Hard-filters `veg`, `jain`, `eggetarian`, and `nonveg` categories and canonical allergens (`dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`). Unsupported allergen exclusions (such as `sesame`) are persisted durably in `user_profiles.unverified_allergens` across conversations and REST/MCP channels until explicitly resolved via authenticated profile settings.
- **Serviceability Enforcement:** Cross-city or >360-minute ETA deliveries are rejected server-side (`DELIVERY_LOCATION_UNSERVICEABLE`, HTTP `422`) during cart addition and checkout evaluation.
- **Checkout Confirmation & High-Value Safeguard:** Confirmations bind customer, cart ID, cart version, effective restrictions, delivery snapshot, and integer-paise total with expiration and single-use consumption. Totals strictly above ₹2,000 (`total_paise > 200000`) require a separate second approval challenge.
- **Idempotency:** Cart and order placement endpoints use idempotency keys and database constraints to prevent duplicate mutations on retries or lost responses.

---

## MCP Server Capabilities & Quickstart

The hosted MCP server at `https://68.233.110.141.sslip.io/mcp` exposes **11 typed tools** over authenticated Streamable HTTP:

- **Discovery:** `search_restaurants`, `get_menu`
- **Constraints & Cart:** `set_order_constraints`, `add_to_cart`, `update_cart_item`, `remove_from_cart`, `view_cart`
- **Checkout & Orders:** `preview_order`, `place_order`, `track_order`, `cancel_order`

Verify readiness and run the official Python MCP SDK smoke check (mints an isolated evaluation token in memory, discovers all 11 tools, and calls read-only `view_cart`):

```bash
API_BASE_URL=https://68.233.110.141.sslip.io
curl -fsS "$API_BASE_URL/health/ready"
uv run --project apps/backend python evals/mcp_smoke.py --base-url "$API_BASE_URL"
```

See [MCP Client Integration](docs/mcp/CLIENT_INTEGRATION.md) and [Tool Contracts](docs/mcp/TOOL_CONTRACTS.md) for registered-user bearer tokens and schemas.

---

## Technology Stack

- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.x (async), Alembic (`0001`–`0016`), Official MCP Python SDK, HTTPX, Structlog, Pytest
- **Data & Cache:** Managed PostgreSQL (Supabase), Redis 7 (`redis.asyncio`)
- **Frontend:** React 19, TypeScript, Vite, TanStack Query, Server-Sent Events (SSE), Vitest
- **AI Inference:** Provider-independent `LLMProvider` adapter (Gemini 2.5 Flash primary, NVIDIA Nemotron 3.5 Super VL fallback; Groq & Numes adapters also supported)

---

## Deployment Architecture & Engineering Trade-offs

| Layer | Provider & Region | Notes |
| --- | --- | --- |
| **Frontend** | Vercel | React + Vite static bundle (`genie-the-agnet-twiggy.vercel.app`) |
| **Backend, MCP & Redis** | Oracle Cloud Infrastructure (`ap-hyderabad-1`, E2 Micro) | Ubuntu 24.04 x86_64, 952 MiB RAM + 2 GiB swap, Caddy TLS, 1 Uvicorn worker, Redis (`maxmemory 64mb`) |
| **Database & Auth** | Supabase (`eu-west-1`, Europe) | Managed PostgreSQL 17 + Supabase Auth |
| **LLM Inference** | Google Gemini & NVIDIA NIM | Hosted free-tier APIs |

- **Cross-Region Latency Trade-off:** Hosting the Oracle backend in `ap-hyderabad-1` and Supabase PostgreSQL in `eu-west-1` introduces cross-region RTT on multi-query API calls (~2–5s observed on checkout/chat DB sequences). Co-locating the backend and PostgreSQL in the same region would eliminate this cross-continent RTT in a future deployment.
- **Simulated Operations:** Payments, rider locations, and order lifecycle transitions (`OrderSimulatorWorker`) are simulated for demonstration and evaluation; no real payments or physical deliveries occur.

---

## Verified Testing & Evaluation Results

Across the latest verified release-candidate suites, **197 automated tests** passed (targeted suites, not an exhaustive run of every integration test file in the repository):

| Verification Check | Result |
| --- | --- |
| **Backend Unit Tests (`pytest tests/unit`)** | **157 passed** (`0.66s`) |
| **Frontend Tests (`vitest run`)** | **28 passed** across 7 files (`3.14s`) |
| **Isolated Agent & Failover Integration (`test_phase10_agent_integration.py`)** | **12 passed** (`16.67s`, isolated `postgres:16-alpine` + `redis:7-alpine`) |
| **Static Analysis & Production Build** | `ruff`, `eslint`, `prettier`, `mypy` (123 files), `tsc -b`, `vite build` (`636ms`) passed |
| **Hosted MCP Smoke (`evals/mcp_smoke.py`)** | **11 tools** discovered + authenticated `view_cart` passed |
| **Hosted Customer Journey (Desktop & Mobile `390×844`)** | Login, discovery, cards, `"Order the first one"`, reload, checkout, tracking, and mobile layout passed |
| **Simulated Gemini → NVIDIA Failover** | Verified `429` / timeout / `503` failover, `CanonicalContext` continuity, and zero duplicate cart/order mutations |

- **Production Failover Status:** `NVIDIA_API_KEY`, `NVIDIA_FREE_TIER_CONFIRMED=true`, and `LLM_FAILOVER_ENABLED=true` are provisioned on the Oracle backend, and `FailoverLLMProvider` (`gemini` → `nvidia`) initialized cleanly in the running container. Live NVIDIA tool-calling capability (`nvidia/nemotron-3.5-super-vl-120b-a12b`) was verified directly (`6,162 ms`), while multi-turn failover behavior was verified via unit and isolated integration suites rather than forcing live Gemini errors in production.
- **Historical 25-Intent Formal Benchmarks (Preserved Unchanged):** Gemini 2.5 Flash recorded `21/25` (`84%`) confirmed passes with `0` constraint violations (`5,581 ms` mean end-to-end latency); NVIDIA Nemotron recorded `15/25` confirmed passes on an earlier checkpoint (`docs/evals/NVIDIA_FINAL_REVIEW.md`).

---

## Known Limitations

- Cross-region `ap-hyderabad-1` ↔ `eu-west-1` database latency adds multi-second overhead on multi-query endpoints.
- On an unrefreshed browser bundle (`index-BUXIeDsq.js`), sending the first message immediately after creating a new conversation aborted once (`net::ERR_ABORTED`); this was fixed in `App.tsx` (`streamThreadRef`, deployed in `index-BxhxkMUS.js`).
- A single `GET .../conversations/{id}?include_recommendations=true` CORS error was observed when navigating back from `#app/orders` to an empty aborted thread, and 3 form fields lack `id`/`name` attributes.
- The original challenge dataset (`twiggy_genie_v1/` and `evals/scenarios/intents_v1.json`) is excluded from public Git commits pending explicit redistribution clearance; see `scripts/provision_dataset.py` for authorized provisioning.

---

## Local Development

```bash
git clone https://github.com/Gyanprakash136/Genie-The-agent.git
cd Genie-The-agent
uv sync --project apps/backend --frozen
pnpm --dir apps/frontend install --frozen-lockfile
cp .env.example .env
```

1. Configure `DATABASE_URL`, `REDIS_URL`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_JWT_SECRET`, and `GEMINI_API_KEY` in `.env` (and `NVIDIA_API_KEY` if enabling failover).
2. Run migrations and seed your authorized dataset:
   ```bash
   cd apps/backend && uv run alembic upgrade head
   uv run python -m app.modules.catalogue.ingestion.cli --dataset ../../twiggy_genie_v1
   ```
3. Start backend & frontend:
   ```bash
   make check
   cd apps/backend && uv run uvicorn app.main:app --reload --port 8000
   cd apps/frontend && pnpm dev
   ```

---

## Repository Structure

```text
apps/
  backend/      FastAPI commerce backend, MCP server (/mcp), Genie orchestrator, Alembic migrations
  frontend/     React 19 + TypeScript + Vite Liquid Glass UI & Developer Portal
docs/           Architecture, security audits, demo script, MCP contracts, and release screenshots
evals/          MCP smoke check, evaluation runner, and historical benchmark summaries
infra/          Oracle Cloud (E2 Micro & ARM64) Docker Compose + Caddy deployment configs
scripts/        Authorized dataset provisioning helper
```

Further documentation: [Architecture](ARCHITECTURE.md) · [Development Status](DEVELOPMENT_STATUS.md) · [Demo Script](docs/demo/DEMO_SCRIPT.md) · [MCP Integration](docs/mcp/CLIENT_INTEGRATION.md)
