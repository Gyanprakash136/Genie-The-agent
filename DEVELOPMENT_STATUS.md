# Twiggy Genie — Development Status

## Current Phase
**Phase 13 — Final Regression and Cloud Deployment Preparation** (Pre-deployment complete; awaiting explicit developer authorization to push/deploy and run hosted acceptance)

## Completed Functionality
- **Phase 01–09:** Monorepo, FastAPI foundation, 38 ORM models, 15 Alembic migrations (`0001`–`0015`), Supabase Auth JWT + `/api/eval/token` + MCP bearer tokens, dataset ingestion (`120` restaurants, `3,000` dishes), policy engine, cache-aside catalogue, Haversine/ETA/ranking search, persistent `order_constraints`, transactional cart management, checkout preview, hybrid high-value approval, atomic order placement, order FSM, tracking, cancellation, durable `OrderSimulatorWorker` & `OutboxWorker`, SSE order updates, and Streamable HTTP `/mcp` server with 11 typed tools.
- **Phase 10–11:**
  - Provider-independent `LLMProvider` + `GroqProvider`, `GenieMCPClient`, state-aware `MCPToolRegistry`, `ConfirmationSecretStore` & sanitizer, bounded `AgentOrchestrator`, `AgentConversationService`, and streaming chat endpoints.
  - React + TypeScript + Vite frontend (`apps/frontend`) with Liquid Glass dark UI, `#home` landing view, `#dev` developer portal, authenticated Genie workspace, recommendation cards, versioned cart controls, REST checkout + high-value approval challenge, and order tracking SSE.
- **Phase 12 — Live Infrastructure & Formal Evaluation:**
  - **Managed Database & Dataset:** Applied all 15 Alembic migrations (`0001`–`0015`) to Supabase PostgreSQL `17.12` and verified idempotent dataset seeding (`120` restaurants, `3,000` dishes, original IDs `R001`–`R120`, `D0001`–`D3000`). `/health/ready` verified `ready` (`postgresql: healthy`, `redis: healthy`).
  - **Live Fixes:**
    - Wrapped SSE `_emit()` in `AgentConversationService.stream_turn` to emit `turn_failed` cleanly on mid-stream transport errors.
    - Updated `GroqProvider` (`max_retries=2`, `retry-after` cap `30.0s`) to recover cleanly from Groq free-tier `8,000` TPM `429` limits on multi-tool turns.
    - Updated `evals/run_agent.py` to classify `passed`, `completed_requires_review`, `constraint_violation`, `quota_or_rate_limited`, `infra_or_provider_error`, and `failed`, compute `p50_latency_ms` / `p95_latency_ms`, and verify observable second-approval placement (`_after_second_approval`).
  - **Live Smoke & MCP Verification:** Verified multi-turn Groq ordering with high-value (`₹3,430` > `₹2,000`) second approval, `OrderSimulatorWorker` transition (`PLACED` → `ACCEPTED`), order SSE streaming, and full 7-step MCP Streamable HTTP commerce (`get_menu("R001")` → `add_to_cart` → `view_cart` → `preview_order` → `place_order` → `track_order`).
  - **Formal 25-Intent LLM Evaluation (`evals/reports/formal_25.summary.json`):** `25` attempted, `25` evaluated (`3 passed`, `22 completed_requires_review` / unknown semantic outcome), `0.0` constraint violation rate, `0` infra/provider failures, `1.24` avg tool calls, `30297.44 ms` avg latency (`p50: 28097 ms`, `p95: 68520 ms`), `159999` input tokens, `6529` output tokens.

## Known Environment Notes
- Local ISP DNS blocked `*.supabase.co` (`fladtbeukxycussqoaqp.supabase.co`), which resolved via `1.1.1.1`; live Supabase Auth signup/login in browser or backend requires DNS that resolves `*.supabase.co` (e.g., `1.1.1.1` / `8.8.8.8`).
- `REDIS_URL` is configured against local Redis (`redis://127.0.0.1:6379/0`) for zero-cost verification.

## Independent audit update (2026-12-26)

A partial independent review corrected high-value challenge revocation after approval and stopped suppressing unrelated decline errors. Local consolidated backend checks passed (65 tests passed, 35 integration tests skipped); frontend lint, formatting, TypeScript, 14 Vitest tests and build passed. Isolated PostgreSQL/Redis and real MCP HTTP tests were not available in this audit. Deterministic grounding of model text and backend revocation of standard conversational declines remain open P1 issues. See [independent audit](docs/audit/INDEPENDENT_ENGINEERING_AUDIT.md) for scope, evidence and deployment blockers. This is not a production-readiness sign-off.

## Audit closure attempt (2026-12-26)

Standard conversational decline now revokes its user/cart-bound unconsumed confirmation transactionally; a disposable PostgreSQL regression covered replay, cross-user rejection and a concurrent decline/placement race. High-value decline hardening remains in place. Recommendation output now uses refreshed typed search results and withholds model prose, but this is an interim safety guard with significant conversational and menu functionality limitations; transmitting all newly expressed constraints and a complete grounded selection protocol remain open P1 work. Audit closure and production readiness are not established.

Final local checks: backend Ruff and formatting, mypy and consolidated pytest **109 passed** (including 36 isolated PostgreSQL/Redis integration tests); frontend lint, formatting, TypeScript, Vitest **14 passed**, and production build passed. The official MCP SDK local HTTP discovery and authenticated `view_cart` smoke passed (11 tools). A pending SSE shutdown-watcher warning appeared at pytest shutdown. No hosted acceptance, browser end-to-end test, live LLM rerun or comparable before/after performance measurement was performed. See [the audit](docs/audit/INDEPENDENT_ENGINEERING_AUDIT.md#closure-work--2026-12-26).

## Agent conversational recovery (2026-12-26)

Limited clarification, cart, menu and order-status responses were restored with constrained or typed backend-derived output. A conservative preflight sends some explicitly recognized restrictions to `set_order_constraints` before model-directed commerce calls, and the test harness cleans up the SSE SDK's per-loop shutdown watcher. The agent correctness P1 **remains open**: the parser does not cover every natural-language constraint (for example, `sesame-free`), most free-form responses remain suppressed, and conversation-scoped ID selection, full multi-turn behavior and live LLM verification are incomplete. See [audit details](docs/audit/INDEPENDENT_ENGINEERING_AUDIT.md#conversational-recovery--2026-12-26).

Final backend checks: Ruff, formatting, mypy and **116 tests passed** against isolated PostgreSQL/Redis without the prior watcher warning. Frontend lint, formatting, TypeScript, **14 Vitest tests**, and production build passed. The official local MCP HTTP discovery and authenticated `view_cart` smoke passed. No live LLM rerun or hosted acceptance was performed.

## Provider integration and comparison (2026-12-26)

Added manually selected Gemini and Numes OpenAI-compatible adapters behind the existing LLM protocol; Groq remains the provisional default. Numes is limited to the requested `:free` model with zero-price routing ceilings, and Gemini requires an operator-confirmed free-tier setting. Neither setting independently proves the account cannot incur charges; verify actual provider billing and quotas before inference. A read-only Gemini model-list request returned HTTP 400 `INVALID_ARGUMENT`, and `NUMES_API_KEY` was unavailable. No live model comparison was run, no best provider was established, and the agent correctness P1 remains open. See [provider comparison](docs/evals/PROVIDER_COMPARISON.md) and its machine-readable status.

Provider-pass verification: backend Ruff, formatting, mypy and consolidated pytest **121 passed**, including isolated PostgreSQL/Redis integration tests. Provider adapter tests use mocked HTTP; no live provider inference or comparative scenario scoring was performed in this pass. Frontend was not changed or rerun in this pass.

## Live provider verification (2026-12-26)

Numes credentials were present under `LUME_API_KEY` and `LUME_LLM_MODEL`; aliases are now supported without changing `.env`. Numes authenticated model discovery listed the requested free model and advertised tools. A direct text completion and an adapter streaming response succeeded; one structured tool call was returned, but HTTP 429 prevented verification of function-result submission and multi-turn tool use. Gemini's configured process key returned `API_KEY_INVALID` on independent model discovery. No Genie scenario or comparative benchmark was run because the capability gate was not met. The correctness P1 remains open. See [provider comparison](docs/evals/PROVIDER_COMPARISON.md#live-verification-update--2026-12-26).

Alias-pass verification: backend Ruff, formatting, mypy, and **126 tests passed**, including isolated PostgreSQL/Redis integration tests. Live Numes results remain limited to completion, streaming and one parsed tool call; tool-result and multi-turn capability remain blocked by rate limits. The comparison runner requires a separately configured isolated backend and checks provider identity only after a usage event. Frontend was unchanged and not rerun.
