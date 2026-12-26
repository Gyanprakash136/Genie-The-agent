# Twiggy Genie — Architecture

> **Status:** Modular Monolith (Phases 01–11 implemented). Commerce Backend, Streamable HTTP `/mcp` (11 tools), Genie AI Agent, Workers, and React Frontend are implemented and verified against isolated PostgreSQL and Redis.

## 1. Modular Monolith Overview

> **Phase 10–11 Update:** Streamable HTTP `/mcp` server (`app/mcp/`), Genie AI Agent orchestration (`app/agent/`), provider-independent LLM adapter (`app/infrastructure/llm/`), official `GenieMCPClient` (`app/infrastructure/mcp/client.py`), deterministic confirmation & high-value challenge gate, streaming chat endpoints (`/api/chat/conversations`), and React Genie UI (`apps/frontend/`) are implemented. See [docs/agent/AGENT_ARCHITECTURE.md](docs/agent/AGENT_ARCHITECTURE.md) and [docs/agent/CONFIRMATION_GATE.md](docs/agent/CONFIRMATION_GATE.md).

```
+-------------------------------------------------------------------+
|                     Customer & AI Interfaces                      |
|  [Implemented] Genie React UI & Dev   |  [Implemented] MCP Clients |
+-------------------------------------------------------------------+
                                 |
                                 v
+-------------------------------------------------------------------+
|                   FastAPI Application (app/main.py)               |
|  - RequestContextMiddleware (ASGI, streaming-safe, X-Request-ID)  |
|  - CORSMiddleware (explicit origins)                              |
|  - Global Exception Handlers (structured REST JSON errors)        |
+-------------------------------------------------------------------+
          |                                          |
          v (Implemented)                            v (Planned)
+------------------------+             +----------------------------+
|  [Implemented] API Routes             |  [Implemented] MCP Server (/mcp)   |
|  - /health/*, /api/eval/token, /api/* |  - Streamable HTTP                 |
|  - /api/chat/conversations (SSE)      |  - 11 Typed Commerce Tools         |
+------------------------+             +----------------------------+
          |                                          |
          +--------------------+---------------------+
                               |
                               v
+-------------------------------------------------------------------+
|                  Shared Application Services                      |
|  [Implemented] Identity, Catalogue, Search, Policy, Cart,         |
|                Checkout, Orders, Tracking, Agent, Workers         |
+-------------------------------------------------------------------+
          |                                          |
          v                                          v
+------------------------+             +----------------------------+
|  PostgreSQL (Supabase) |             |  Redis (Optional Cache)    |
|  - SQLAlchemy 2 Async  |             |  - redis.asyncio Pool      |
|  - Alembic (twiggy)    |             |  - Graceful Degradation    |
+------------------------+             +----------------------------+
```

## 2. Layer Responsibilities

| Layer | Location | Responsibility |
| --- | --- | --- |
| **Core** | `apps/backend/app/core/` | Typed Pydantic `Settings`, `structlog` with secret redaction, pure-ASGI `RequestContextMiddleware`, exception hierarchy, lifespan resource management. |
| **API** | `apps/backend/app/api/` | HTTP transport, dependency injection (`app/api/dependencies.py`), and health/readiness routes (`app/api/routes/health.py`). |
| **Infrastructure** | `apps/backend/app/infrastructure/` | Shared async SQLAlchemy engine/session (`database/`), shared async Redis pool (`redis/`), and reserved `events/` and `llm/` packages. |
| **Migrations** | `apps/backend/migrations/` | Async Alembic environment scoped exclusively to the `twiggy` schema via `include_name`. |
| **Frontend** | `apps/frontend/src/` | React + TypeScript + Vite SPA using TanStack Query for server state and typed `fetch` API client. |

## 3. Application Lifecycle & Dependency Injection

`create_app(settings)` constructs an isolated FastAPI instance without opening network connections at import time. During ASGI startup, `create_lifespan(settings)` initializes:
1. One shared `AsyncEngine` (`create_db_engine`) and `async_sessionmaker` if `DATABASE_URL` is configured.
2. One shared `RedisClientManager` (`redis.asyncio`) with lazy pool initialization.

On shutdown, Redis connections are closed via `aclose()` and the SQLAlchemy engine is disposed via `engine.dispose()`.

Per-request dependencies (`get_app_settings`, `get_db_engine`, `get_redis_manager`, `get_db_session`) read from `app.state`. `session_scope` guarantees rollback on unhandled exceptions and session closure in `finally`.

## 4. Database Connection Management & Supabase Compatibility

- **Conservative Pooling:** Default `DB_POOL_SIZE=5` + `DB_MAX_OVERFLOW=2` (max 7 connections per worker) for free-tier limits.
- **Pooler Support:** For Supabase Session Pooler (port 5432) or Direct connections, SQLAlchemy's async queue pool is used. For Supabase Transaction Pooler (port 6543), `DB_USE_NULL_POOL=true` and `DB_STATEMENT_CACHE_SIZE=0` disable client-side pooling and prepared statements.
- **Schema Isolation:** `Base.metadata` sets `schema="twiggy"`, and Alembic's `include_name` restricts schema inspection to `twiggy` so Supabase-managed schemas (`auth`, `storage`, `realtime`) are never altered.

## 5. Redis Responsibilities & Graceful Degradation

Redis is strictly an optimization/ephemeral layer. `RedisClientManager.ping()` enforces bounded timeouts (`HEALTH_CHECK_TIMEOUT`). If PostgreSQL is healthy and Redis is unavailable or unconfigured, `/health/ready` returns HTTP `200` with `"status": "degraded"`.

## 6. Observability & Error Handling

- **Tracing:** `RequestContextMiddleware` is a pure ASGI middleware (never buffers streaming bodies, preserving future SSE and MCP Streamable HTTP compatibility). It validates incoming `X-Request-ID` / `X-Correlation-ID` headers, generates a UUIDv4 hex ID when absent/invalid, binds them to `contextvars`, and returns `X-Request-ID` on every response.
- **Logging:** `structlog` outputs console logs in development and JSON logs in production, scrubbing sensitive keys (`password`, `token`, `secret`, `authorization`, `database_url`, `redis_url`) and URL credentials.
- **Errors:** `AppError` subclasses, validation errors, HTTP exceptions, and unexpected exceptions map to a consistent REST JSON envelope (`success`, `error.code`, `error.message`, `error.retryable`, `request_id`) without leaking internals.
