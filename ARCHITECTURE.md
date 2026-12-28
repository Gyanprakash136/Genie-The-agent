# Twiggy Genie — System Architecture

> **Architecture Model:** Modular Monolith (`FastAPI` + `SQLAlchemy 2` Async + `Official MCP Python SDK` + `React 19`). All REST endpoints, Streamable HTTP `/mcp` tools, Genie AI orchestration, and background lifecycle workers share one authoritative commerce and policy core backed by PostgreSQL and Redis.

---

## 1. Architectural Principles

1. **Separation of Reasoning and Authority:** The LLM interprets natural-language intent, asks focused clarifying questions, and invokes typed tools. It never computes authoritative totals, overrides dietary/allergen policies, generates valid confirmation secrets, or mutates database state directly.
2. **Single Source of Truth:** REST routes (`/api/*`) and Streamable HTTP MCP tools (`/mcp`) delegate to the exact same application services (`Identity`, `Catalogue`, `Search`, `Policy`, `Cart`, `Checkout`, `Orders`, `Tracking`). Business logic is never duplicated in MCP adapters or frontend code.
3. **Fail-Closed Food Safety:** Dietary categories (`veg`, `jain`, `eggetarian`, `nonveg`), canonical allergens, durable `unverified_allergens` (e.g., `sesame`), cross-city delivery serviceability, and integer-paise budgets are enforced deterministically at search, menu retrieval, cart mutation, checkout preview, and order placement.
4. **Provider Independence:** Inference uses an abstract `LLMProvider` protocol with canonical JSON conversation memory (`CanonicalContext` v1) reconstructed from PostgreSQL on every turn, allowing seamless failover between Gemini 2.5 Flash and NVIDIA Nemotron 3.5 Super VL without model-specific lock-in.

---

## 2. High-Level System Topology

```mermaid
flowchart TB
    subgraph Clients["Client Layer"]
        UI["React 19 + TypeScript SPA<br/>(Vercel)"]
        EXT["External MCP Clients<br/>(MCP Inspector / Python SDK)"]
    end

    subgraph Edge["Oracle Cloud (ap-hyderabad-1 · E2 Micro)"]
        CADDY["Caddy Reverse Proxy<br/>HTTPS TLS + Unbuffered SSE"]
        FASTAPI["FastAPI Application (app/main.py)<br/>ASGI Middleware + Global Error Envelope"]
        REST["REST API (/api/*)"]
        MCP["MCP Server (/mcp)<br/>Streamable HTTP · 11 Typed Tools"]
        AGENT["Genie Agent Layer<br/>Orchestrator + CanonicalContext + FailoverLLMProvider"]
        SERVICES["Shared Domain Services<br/>Identity · Search · Policy · Cart · Checkout · Orders"]
        WORKERS["Async Workers<br/>OrderSimulatorWorker · OutboxWorker"]
        REDIS["Redis 7<br/>Catalogue Cache · Ephemeral Rate/State"]
    end

    subgraph ManagedData["Supabase (eu-west-1)"]
        AUTH["Supabase Auth<br/>JWT / JWKS Verification"]
        PG["PostgreSQL 17 (twiggy schema)<br/>Alembic Migrations 0001–0016"]
    end

    subgraph Inference["Hosted LLM Providers"]
        GEMINI["Primary: Gemini 2.5 Flash"]
        NVIDIA["Fallback: NVIDIA Nemotron 3.5 Super VL"]
    end

    UI -->|HTTPS + SSE| CADDY
    EXT -->|Bearer + Streamable HTTP| CADDY
    CADDY --> FASTAPI
    FASTAPI --> REST
    FASTAPI --> MCP
    REST --> AUTH
    MCP --> AUTH
    REST --> AGENT
    AGENT -->|MCP Tool Calls| MCP
    REST --> SERVICES
    MCP --> SERVICES
    AGENT -->|Primary| GEMINI
    AGENT -->|Circuit-Breaker Fallback| NVIDIA
    SERVICES --> REDIS
    SERVICES --> PG
    WORKERS --> PG
```

---

## 3. Layer Responsibilities

| Layer | Location | Responsibility |
| --- | --- | --- |
| **Core & Lifespan** | `apps/backend/app/core/` | Typed Pydantic `Settings`, `structlog` JSON/console logging with secret redaction, pure-ASGI `RequestContextMiddleware` (`X-Request-ID`), structured exception hierarchy, and lifespan management. |
| **API Transport** | `apps/backend/app/api/` | FastAPI routers, dependency injection (`app/api/dependencies.py`), health/readiness probes (`/health/live`, `/health/ready`), and `/api/eval/token`. |
| **Domain Modules** | `apps/backend/app/modules/` | Modular business domains: `identity`, `catalogue`, `search`, `cart`, `checkout`, `orders`, `tracking`, `conversations`, and `notifications`. |
| **MCP Server** | `apps/backend/app/mcp/` | Official MCP Python SDK Streamable HTTP server mounted at `/mcp`, exposing 11 typed commerce tools with bearer authentication and ownership checks. |
| **Genie Agent** | `apps/backend/app/agent/` | Bounded `AgentOrchestrator`, `AgentConversationService`, `CanonicalContext` builder, deterministic `references.py`, `constraint_guard.py`, `confirmation_gate.py`, and grounded response renderers. |
| **Infrastructure** | `apps/backend/app/infrastructure/` | Async SQLAlchemy engine/sessions (`database/`), `RedisClientManager` (`redis/`), `GenieMCPClient` (`mcp/`), and `LLMProvider` adapters + `FailoverLLMProvider` (`llm/`). |
| **Migrations** | `apps/backend/migrations/` | Async Alembic environment (`0001`–`0016`) scoped strictly to the `twiggy` schema via `include_name`. |
| **Frontend** | `apps/frontend/src/` | React 19 + TypeScript + Vite SPA using TanStack Query, SSE streaming client, confirmation-bound checkout review, and integrated Developer Portal (`#dev`). |

---

## 4. Deterministic Retrieval, Policy & Confirmation Flow

### 4.1 Four-Stage Search & Ranking Pipeline
1. **Candidate Retrieval (PostgreSQL):** Filters by city, restaurant `is_open`, dish `is_available`, dietary compatibility, `NOT (allergens && restricted_allergens)`, durable `unverified_allergens`, and budget ceiling.
2. **Delivery Feasibility:** Computes Haversine distance (`eta_route_multiplier = 1.25`, `eta_average_speed_kmh = 25.0`) + preparation time, rejecting cross-city or `> 360` minute deliveries (`DELIVERY_LOCATION_UNSERVICEABLE`, HTTP `422`).
3. **Category-Aware Hybrid Ranking:** Combines lexical/taxonomy relevance, taste/spice match, dish & restaurant ratings, price suitability, and ETA with deterministic tie-breaking.
4. **Grounded Reference Binding:** Caps recommendations to the top 3 results and binds them to a conversation-scoped `reference_id` (10-minute TTL) so ordinals (*"the first one"*) and card actions resolve deterministically without re-searching.

### 4.2 Confirmation & High-Value Approval Gate
- `preview_order` atomically evaluates cart eligibility, delivery serviceability, and integer-paise totals, issuing a single-use `CheckoutConfirmation` bound to `(user_id, cart_id, cart_version, delivery_snapshot, effective_constraints, total_paise, expires_at)`.
- Any cart mutation, address edit, or dietary/allergen change (including durable `unverified_allergens`) transactionally invalidates unconsumed confirmations.
- Orders strictly above ₹2,000 (`total_paise > 200000`) trigger an `AuthorizationChallenge` requiring an explicit second approval before `place_order` can commit.
- `place_order` uses idempotency keys and row-level locking to guarantee at-most-once order creation.

---

## 5. Genie Agent, Canonical Memory & LLM Failover

```mermaid
sequenceDiagram
    participant User as Customer / Browser
    participant API as AgentConversationService
    participant DB as PostgreSQL (twiggy)
    participant Orch as AgentOrchestrator
    participant Failover as FailoverLLMProvider
    participant MCP as Twiggy MCP (/mcp)

    User->>API: POST /api/chat/conversations/{id}/messages
    API->>DB: Phase A: Load profile, cart, OrderConstraint, history, then commit user msg
    API->>Orch: Phase B: run_turn() (no DB transaction held during LLM I/O)
    Orch->>Orch: Build CanonicalContext v1 JSON + normalized messages
    Orch->>Failover: generate(messages, state-filtered tools)
    alt Primary Gemini succeeds
        Failover-->>Orch: LLMResponse (gemini-2.5-flash)
    else Eligible 429 / Timeout / 5xx (not 400/422)
        Failover->>Failover: Strip provider_metadata & update CircuitBreakerState
        Failover-->>Orch: Single-shot fallback (nvidia/nemotron-3.5-super-vl-120b-a12b)
    end
    Orch->>MCP: Execute authorized tool call (Bearer token)
    MCP-->>Orch: Typed, sanitized result
    Orch-->>User: Stream SSE (recommendations_updated, cart_updated, assistant_text_delta)
    API->>DB: Phase C: Persist assistant message, state_metadata, InferenceUsage
```

- **No Long Transactions During Inference:** `AgentConversationService.stream_turn` separates DB reads (Phase A), streaming MCP + LLM execution (Phase B), and final persistence (Phase C) so database connections are never held idle across LLM network calls.
- **Mutation Replay Protection:** If a mutating tool (`add_to_cart`, `update_cart_item`, `remove_from_cart`, `place_order`, `cancel_order`) succeeds in a turn and a subsequent inference step fails across both providers, `AgentOrchestrator` returns the authoritative grounded result rather than failing or replaying the mutation.

---

## 6. Database, Redis & Production Resource Design

- **Conservative PostgreSQL Pooling:** Default `DB_POOL_SIZE=5` and `DB_MAX_OVERFLOW=2` (max 7 connections per Uvicorn worker). Supports Supabase Session Pooler (port `5432`) and Transaction Pooler (port `6543` with `DB_USE_NULL_POOL=true`, `DB_STATEMENT_CACHE_SIZE=0`).
- **Schema Isolation:** All application tables live in the private `twiggy` schema; Alembic's `include_name` prevents touching Supabase-managed `auth`, `storage`, or `realtime` schemas.
- **Redis Graceful Degradation:** Redis (`maxmemory 64mb` on Oracle E2 Micro) serves catalogue caching and rate-limiting state with bounded timeouts (`HEALTH_CHECK_TIMEOUT`). If PostgreSQL is healthy and Redis is unreachable, `/health/ready` returns HTTP `200` with `"status": "degraded"` rather than blocking core commerce.
- **Background Workers:** `OrderSimulatorWorker` and `OutboxWorker` advance simulated order states (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`) and emit notifications consumed by the frontend over SSE.

---

## 7. Observability, Security & Error Envelope

- **Streaming-Safe ASGI Tracing:** `RequestContextMiddleware` is a pure ASGI middleware (never buffers SSE or Streamable HTTP bodies). It validates or generates `X-Request-ID` / `X-Correlation-ID`, binds it to `structlog` contextvars, and echoes `X-Request-ID` on every response.
- **Secret Redaction:** `structlog` processors scrub `password`, `token`, `secret`, `authorization`, `database_url`, `redis_url`, and embedded URL credentials.
- **Structured Errors:** All `AppError`, validation, and unhandled exceptions serialize into `{ "success": false, "error": { "code", "message", "retryable" }, "request_id" }` with explicit CORS headers for trusted frontend origins.

---

## 8. Related Documentation

- [Agent Orchestration Details](docs/agent/AGENT_ARCHITECTURE.md)
- [Confirmation Gate & Security](docs/agent/CONFIRMATION_GATE.md)
- [MCP Client Integration](docs/mcp/CLIENT_INTEGRATION.md) & [Tool Contracts](docs/mcp/TOOL_CONTRACTS.md)
- [Free-Tier Deployment Guide](docs/deployment/FREE_TIER_DEPLOYMENT.md) & [Oracle Cloud Setup](infra/oracle/README.md)
