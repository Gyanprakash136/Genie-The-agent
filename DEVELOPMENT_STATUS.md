# Twiggy Genie — Development Status

> **Current status:** Final acceptance in progress, not production-ready. See the latest acceptance checkpoint at the end of this file; earlier phase entries are historical.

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

## Engineering checkpoint (2026-12-26)

Focused fixes prevent a mixed approval-and-change message from triggering Genie placement, prevent silent `lt` to `lte` budget loosening at the same amount, and pause Genie on explicit sesame/til exclusions that the dataset cannot verify. The sesame marker is conversation-scoped, does not revoke an already issued backend credential, and is not backend-wide policy enforcement. Full semantic constraint capture, grounded multi-turn behavior, and representative live provider verification remain open P1 blockers; production readiness is not established.

The latest Numes free-model tool check returned a rate-limit error. Gemini's prior process key was invalid and a corrected local key was requested. No 25-intent rerun or paid inference was performed. Local MCP discovery/cart smoke passed. A limited local timing comparison measured fresh versus reused `view_cart` sessions; no optimization was deployed or remote latency claim made. Frontend quality checks and 14 tests passed; desktop preview reached the sign-in screen but Supabase Auth was unconfigured in that build, so authenticated and mobile browser acceptance remain outstanding. See [audit checkpoint](docs/audit/INDEPENDENT_ENGINEERING_AUDIT.md#engineering-checkpoint--2026-12-26).

Checkpoint verification: backend Ruff, formatting, mypy and **134 consolidated tests passed** with isolated PostgreSQL/Redis; a subsequently added isolated Genie HTTP/database test also passed for the same-conversation sesame marker. The marker remains an interim safeguard, not authoritative cross-channel allergen enforcement.

## Final Engineering Completion & Live Integration (2026-12-26)

- **Durable Unsupported-Allergen Enforcement (Migration `0016_user_unverified_allergens`):**
  - Added `UserProfile.unverified_allergens` (`TEXT[]`, bounded `<= 32`) in `twiggy.user_profiles` and applied migration `0016` to Supabase PostgreSQL.
  - Integrated `unverified_allergens` into `EffectiveConstraints`, `resolve_effective_constraints`, `evaluate_dish_eligibility`, `CartService`, `CheckoutService`, `SetOrderConstraintsInput`, and `AgentOrchestrator` so unsupported allergen exclusions (e.g., `sesame`) persist across conversations, cart resets, and REST/MCP channels, transactionally invalidate unconsumed confirmations, and can only be resolved via authenticated REST `POST /api/me/profile/unverified-allergens/resolve` (`profile:write`, blocked for eval/MCP bearer tokens).
- **Response-Type-Aware Conversational Grounding:**
  - Updated `apps/backend/app/agent/responses.py` and `orchestrator.py` with `sanitize_ungrounded_prose` (permits natural clarifications/refusals while blocking ungrounded currency/ID/order claims) and `render_recommendations_response` (renders factual dish names, `dish_id`, restaurant names, `₹` prices, and ETAs from verified `SearchRestaurantsOutput`).
- **Live Provider Verification:**
  - **Groq (`openai/gpt-oss-20b`):** The six-case live record (`evals/reports/stage5_representative.json`) has no recorded turn failures, but is not a validated 6/6 task-success result: the case labelled clarification returned recommendations instead of asking a question. Text, structured function calling, and function-result submission were previously exercised.
  - **Numes (`deepseek/deepseek-v4.1-flash:free`):** `evals/reports/numes_capability_next.json` hit `LLMRateLimitError` (`429`) on structured function calling.
  - **Gemini:** Process key returned `400 API key not valid`.
- **Consolidated Verification (After Final Edits):**
  - Backend: `ruff check` & `ruff format --check` (`171` files), `mypy app` (`119` files, `0` issues), `pytest -m unit` (**55 passed**, `82` deselected), `pytest -m integration` (**40 passed**, `97` deselected against isolated PostgreSQL + Redis).
  - Frontend: `eslint`, `prettier --check`, `tsc -b --noEmit`, `vitest run` (**14 passed**), `pnpm build` (`610ms`, split vendor chunks).
  - Remaining: Live email-confirmed Supabase browser login awaits an email-confirmed test account; cloud deployment on Vercel/Render awaits user push/deploy of the latest commit.

Genie now transactionally invalidates the authenticated customer's outstanding checkout confirmations and records its conversation marker when an explicit sesame/til exclusion is recognized. Isolated tests verified replay rejection and that another customer's confirmation remains valid. Backend Ruff, formatting, mypy and **97 unit tests** passed; **12 focused PostgreSQL/Redis integration tests** passed. This is partial mitigation only: a fresh REST/MCP preview or new conversation can still bypass the conversation-scoped marker. A durable user-scoped unsupported-allergen block, policy enforcement across channels and explicit safe resolution remain P1 work. See [audit handoff](docs/audit/INDEPENDENT_ENGINEERING_AUDIT.md#focused-unsupported-allergen-handoff--2026-12-26) and [Codex handoff](docs/handoff/CODEX_HANDOFF.md).

### Evaluation reporting correction (2026-12-26)
The evaluator no longer marks an intent successful solely because its observable guardrail checks passed. Completed scenarios without a validated task-completion oracle remain `completed_requires_review` with `task_success: null`; explicit violations and failures remain failures. Prior reports were generated under earlier scoring logic and have not been recalculated. The focused evaluator tests pass; the backend unit selection passed 55 tests before this correction, and the focused agent integration selection was skipped because isolated PostgreSQL and Redis URLs were not configured in this session.

## Acceptance checkpoint (2026-12-26)

The unfiltered backend suite collected and executed **137 tests: 137 passed, 0 failed, 0 skipped, 0 deselected** using disposable PostgreSQL and Redis. The earlier marker runs selected 55 `unit` and 40 `integration` tests; 42 unmarked tests, all in `tests/unit`, were excluded by both. CI and Makefile test commands now select directories so these tests are included. Backend Ruff, formatting and mypy passed; frontend lint, formatting, TypeScript, Vitest (**14 passed**) and production build passed.

Direct isolated MCP/REST checks passed simulated standard and high-value placement, second tool approval, authoritative item/total verification, tracking, quantity change, same-restaurant replacement, and rejection of an existing confirmation and fresh preview after a transmitted unsupported-allergen restriction. An evaluation bearer could not resolve the restriction. These are direct tool/API checks, not live natural-language acceptance or independent proof of human consent. The official MCP discovery/cart smoke passed. Migration `0016_user_unverified_allergens` was confirmed at head in the disposable database; its file remains untracked and must be included in any release commit.

No new live LLM evaluation was run: the configured Groq billing tier has not been confirmed, and the user requested no paid inference. The prior six-case record does not justify a 6/6 task-success claim; its clarification-labelled case returned recommendations. The historical 25-intent review remains unchanged. Authenticated desktop/mobile browser acceptance, Supabase email confirmation, the user-decision resolution flow, a fresh formal benchmark, and hosted acceptance remain outstanding. The public GitHub repository was created 2026-12-25 07:23:31 UTC; challenge unlock time and dataset redistribution permission remain unconfirmed. No release commit, push or deployment was performed.

The frontend Docker build now copies `public/`, accepts the Supabase URL and **publishable** key at build time, and pins pnpm 10.34.10 after `pnpm@latest` failed the build. A local image built with dummy public configuration; Docker emitted generic warnings about the publishable-key argument. Never pass a service-role key or secret to a Vite build.

The local ignored `.env` model setting was updated to `openai/gpt-oss-20b` with `LLM_PROVIDER=groq`; other entries were preserved. This selects the requested provisional default but does not confirm free-tier billing or authorize paid inference.

Publication blocker: the official dataset and `evals/scenarios/intents_v1.json` are Git-ignored pending redistribution permission. A clean CI checkout will not have those files; dataset-dependent integration/evaluation jobs need an authorized private provisioning mechanism before release. The repository is already public. The local scan was limited to current tracked worktree files and is not a complete Git-history secret or personal-information audit.

## Live acceptance checkpoint — user-requested stop

After the developer confirmed Groq Free-plan status, a fresh 25-intent run used `groq/openai/gpt-oss-20b` with disposable local PostgreSQL/Redis. All 25 were attempted and marked `completed_requires_review`; no provider failures or violations in the runner's limited checks were recorded. Overall and decidable task success, recommendation-level violation rate and actual cost remain unknown. Mean end-to-end latency was 1,778.2 ms, p50 1,549 ms, p95 2,391 ms; mean tool calls 1.28; 51,529 input and 8,202 output tokens. These local timings are not comparable to the earlier managed-database run. Artifacts: `evals/reports/formal_gpt_oss_current.jsonl` and `.summary.json`.

Partial manual review of five cases found four task failures: #1 asked which allergen despite an explicit peanut exclusion; #4 gave recommendations rather than the required clarification; #13 and #20 returned savory dishes for dessert requests (the displayed IDs/names/prices were checked against the local catalogue). #5 never reached high-value checkout and remains unresolved. The other 20 cases are not fully reviewed; no overall success percentage is claimed. See `evals/reports/formal_gpt_oss_targeted_review.json`. The historical Qwen evaluation remains unchanged.

Separate scripted live GPT-OSS acceptance in the isolated database verified a standard ₹184 simulated order with quantity two, vegetarian/peanut checks and authoritative order snapshot; a second independent standard order exercised the `track_order` tool. A ₹2,176 high-value simulated order was placed only after a separate second scripted approval. These scripted approvals are not independent proof of human consent. A replacement attempt failed: the model made no cart calls and the cart was not changed. Two independent live decline attempts failed to reach preview, so live decline/replay was not verified; previous isolated integration tests cover backend confirmation behavior. Evidence is in `evals/reports/live_*_current.json`.

The user requested a stop. Temporary backend, PostgreSQL and Redis services were stopped. Authenticated browser acceptance, email confirmation, dataset redistribution permission, challenge-unlock timestamp verification, full semantic review, and hosted acceptance remain outstanding. No release commit, push or deployment was performed.

## Targeted Semantic Retrieval & Agent Correctness Closure (2026-12-26)

- **Constraint Parsing & Clarification Gate (`apps/backend/app/agent/constraint_guard.py`, `orchestrator.py`):**
  - Scoped allergen conjunction ambiguity check to immediately following `"and|or"` within an allergy phrase (fixing scenario `#1` `"no peanuts, I am vegetarian"` false positive) and added `"in"` to ETA extraction (`"arrives in 30 minutes"`).
  - Verified `needs_initial_food_clarification` in `orchestrator.py` catches vague initial prompts (`#4` `"something nice"`) without over-triggering on specific food, menu, or cart-edit requests.
- **Dish-Level Category Retrieval & Lexical Relevance (`apps/backend/app/modules/search/taxonomy.py`, `service.py`, `ranking.py`, `orchestrator.py`):**
  - Implemented `extract_requested_category`, `extract_requested_category_from_text`, `classify_dish_category` (`"dessert"`, `"savory"`, `"uncertain"`), and `compute_lexical_relevance`.
  - Enforced dish-level category eligibility in `SearchService.search_dishes` before ranking so non-dessert items cannot pass a dessert-only query, added `lexical: float = 0.25` to `RankingWeights`, and added deterministic dessert category propagation in `AgentOrchestrator` when the LLM omits `dish_name` on dessert queries.
- **State-Aware Multi-Turn Cart Execution (`apps/backend/app/agent/service.py`, `orchestrator.py`, `context_builder.py`, `tool_registry.py`):**
  - Loaded a compact sanitized active-cart summary (`cart_id`, `cart_version`, `restaurant_id`, `items` with `item_id`, `dish_id`, `dish_name`, `quantity`) in `AgentConversationService.stream_turn` Phase A and injected it into `build_llm_messages`.
  - Permitted `update_cart_item` and `remove_from_cart` in `IDLE`, `UNDERSTANDING`, and `RECOMMENDING` states and instructed the agent to validate a replacement candidate before removing an existing cart item.
- **Evaluation Runner Evidence Capture (`evals/run_agent.py`):**
  - Updated `scenario_run` to persist `run_id`, per-turn `user_text`, `assistant_reply`, `recommendations`, `tools`, `state_transitions`, `model`, `cart`, and `orders`, recursively redacting tokens, secrets, and confirmation IDs while preserving all historical reports unchanged.
- **Consolidated Verification (After Final Edits):**
  - `make check`: `ruff check` & `ruff format --check` (`172` files), `eslint`, `prettier --check`, `mypy app` (`120` files, `0` issues), `tsc -b --noEmit`, backend `pytest tests/unit` (**113 passed**), frontend `vitest run` (**15 passed** across 5 files).
  - Frontend `pnpm build`: passed (`1.04s`).
  - Isolated PostgreSQL + Redis `pytest -m integration`: **40 passed** (`113` deselected, `52.85s`).
  - Live targeted Groq (`openai/gpt-oss-20b`) verification (`evals/reports/targeted_gpt_oss_postfix.json` prior to `orchestrator.py` dessert-propagation addition): `#1` and `#4` passed cleanly; `#13`/`#20` revealed the LLM omitting `dish_name` on `search_restaurants`, which was then fixed deterministically in `orchestrator.py` and verified by unit test `test_orchestrator_propagates_dessert_category_when_llm_omits_dish_name`; subsequent live rerun hit Groq daily/TPM `quota_or_rate_limited` (`429`).
  - No GitHub push or cloud deployment was performed.

## Live Acceptance & Gemini 2.5 Flash Formal Evaluation (2026-12-26)

- **Provider Readiness & Native Gemini Support (`apps/backend/app/infrastructure/llm/compatible_provider.py`):**
  - `GROQ_API_KEY` returned `401 Invalid API Key`; `LUME_API_KEY` (`deepseek/deepseek-v4.1-flash:free`) returned `429 provider capacity is exhausted`.
  - Developer confirmed `GEMINI_API_KEY` is on the Gemini free tier. Added native Gemini v1beta `:generateContent` routing (using `x-goog-api-key` header, `$defs`/`$ref` schema inlining via `_sanitize_gemini_schema`, and `thoughtSignature` preservation) in `CompatibleProvider`.
- **Checkout Default-Address Fix (`apps/backend/app/modules/checkout/service.py`):**
  - Fixed `place_order` passing `address_id` back into `resolve_delivery_location` when `preview_order` used `default_address` (which had changed `location.source` to `explicit_address` and raised `409 CONFIRMATION_INVALIDATED`).
- **Authenticated Frontend Browser Acceptance (`http://127.0.0.1:5173/` -> local `:8012` + Supabase PostgreSQL/Auth):**
  - Verified email-confirmed sign-in (confirmed Supabase test account), hard-reload session restoration, profile onboarding & editing (`v1` -> `v2`), saved default address (`Home · Default`), live Gemini recommendations, cart add & `+`/`-` mutations, standard order placement (`TWG-20261226-1CA28F76`), SSE tracking (`Live · PLACED`) & order cancellation (`CANCELLED`), high-value (`> ₹2,000`) second approval & placement (`TWG-20261226-869E7D33`), notifications, MCP token creation & revocation, and global logout (`204`).
  - Fixed mobile `390x844` bottom-pill overlap on `#home` (`apps/frontend/src/reference.css`), `envDir: '../..'` (`apps/frontend/vite.config.ts`), and `#login` input `id`/`name` attributes (`apps/frontend/src/components/AuthPanel.tsx`).
- **Targeted Live Agent Acceptance (`evals/reports/targeted_gemini_acceptance.json`, Gemini `gemini-2.5-flash`):**
  - Added `preview_order` to `IDLE`, `UNDERSTANDING`, and `RECOMMENDING` in `apps/backend/app/agent/tool_registry.py`.
  - Verified `#1`, `#4`, `#13`, `#20`, `jain_dessert`, `empty_dessert_under_10`, `cart_add_qty_replace` (replaced `D2718` with `D2721`, `qty=2`), `standard_checkout_and_track` (`TWG-20261226-3BA215D8`), `high_value_second_approval` (`TWG-20261226-C03C08AB`), and `checkout_decline`.
- **Fresh 25-Intent Formal Evaluation (`evals/reports/formal_25_gemini_current.jsonl` & `.summary.json`, Gemini `gemini-2.5-flash`):**
  - Attempted / Evaluated: `25` / `25` (`0` infra/provider failures, `0` quota failures, `0.0` constraint violation rate), `2.56` avg tool calls, `5581.48 ms` avg latency (`p50: 4757 ms`, `p95: 10801 ms`).
  - Semantic review from recorded per-turn evidence: `21/25` confirmed passed (`84.0%` overall, `87.5%` decidable), `3` confirmed failed (`#5`, `#15`, `#18`), `1` unresolved (`#20`). Dataset inspection confirmed `#5` (Pune veg paneer biryani), `#15` (Delhi chicken biryani), and `#20` (Mumbai veg tree_nut-free dessert <= ₹150) have `0` matching dishes in `twiggy_genie_v1` (honest grounded no-match responses without hallucination or savory substitution), and `#18` returned a clarifying question. (Historical `88%` Qwen benchmark preserved unchanged.)
- **Mobile & Accessibility Closure (`apps/frontend/src/App.tsx`, `Account.tsx`, `AuthPanel.tsx`):**
  - Applied `body.in-app` on `#app/...` routes so the mobile bottom navigation pill is hidden inside the authenticated workspace (zero overlap on `#app/chat` and `#app/settings` at `390x844`, verified in Chrome) and added `id`/`name` attributes across `#app/settings` inputs.
- **Security, Publication & Deployment Readiness (`render.yaml`, `apps/frontend/vercel.json`):**
  - Audited `332` release-candidate files (`0` leaked API keys, bearer tokens, DB passwords, or personal emails) and added `render.yaml` (free Docker blueprint, `LLM_PROVIDER=gemini`, `gemini-2.5-flash`) + `apps/frontend/vercel.json`.
- **Final Automated Verification:**
  - `make check`: `ruff check` & `ruff format --check` (`172` files), `eslint`, `prettier --check`, `mypy app` (`120` files, `0` issues), `tsc -b --noEmit`, backend `pytest tests/unit` (**114 passed**), frontend `vitest run` (**15 passed** across 5 files).
  - `pnpm build`: passed (`1.04s`).
  - Isolated PostgreSQL + Redis `pytest -m integration`: **40 passed** (`114` deselected, `54.37s`).
  - Managed Supabase PostgreSQL confirmed at `0016_user_unverified_allergens (head)`.
  - Remaining: GitHub push (`origin`) and hosted Vercel/Render deployment await explicit developer authorization.
