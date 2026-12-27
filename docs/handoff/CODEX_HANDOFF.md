# Codex handoff — critical engineering closure

## Status

Phase 11 remains **in progress**. Do not claim production readiness or completed live evaluation. No deployment or push was performed.

## Changes in this closure

- `apps/backend/app/agent/orchestrator.py`: native Genie second-stage placement is allowed only after a separate authenticated challenge approval has been verified by the service; it still uses the server-held second credential. Missing credentials require cart/order review and a fresh preview. Stale approvals for a reconciled order produce an already-placed response.
- `apps/backend/app/agent/service.py`: checks the authenticated customer's actual challenge, its expiry, and its match to the server-held confirmation; reconciles pending conversations by their recorded cart and owner; invalidates a pending state if its in-memory credential has been lost. No latest-order heuristic or migration was added. A legacy conversation lacking both cart reference and secret cannot be associated with an order; it is reset for explicit recovery.
- `apps/frontend/src/features/Checkout.tsx`, `src/App.tsx`, `src/services/commerce.ts`: reuse the checkout challenge review for Genie; approve/decline through existing authenticated routes, then resume the conversation. No confirmation credential is sent to the browser in this Genie flow. `src/features/Checkout.test.tsx` contains a mocked Genie challenge test.
- `apps/backend/tests/unit/test_phase11_reconciliation.py`, `test_evaluation_runner.py`: focused mock-based regression tests for reconciliation, loss, approval gating, and evaluation reporting.
- `evals/run_agent.py`: real Genie SSE evaluator using the supplied validated intents and a fresh evaluation identity per scenario. Default 25, `--all` 40, bounded concurrency, append-only JSONL, safe resume, stops scheduling on detected quota/rate limit, and supports explicitly enabled simulated approvals only for scenarios expecting confirmation and not refusal. Outcomes that cannot be established deterministically remain `null`; no semantic success score or cost is invented. The dataset currently supplies one text per scenario, but a future `turns` array is supported. The runner has only been verified with a mocked HTTP service, not live infrastructure. Reports include partial state checks, not comprehensive food-safety verification of historical order snapshots; add authoritative per-item checks and a validated semantic oracle before using results as a benchmark.
- `evals/mcp_smoke.py`: official MCP SDK read-only discovery and authenticated `view_cart` smoke test. It has not been run against a live service.

## Approval protocol

Standard: obtain a preview, present it, receive explicit approval, then place. For totals strictly above 200000 paise, first placement returns `SECOND_APPROVAL_REQUIRED` plus a challenge and second credential. For native Genie, review the challenge using authenticated `GET /api/checkout/approvals/{id}`, explicitly POST approve or decline, then send a second explicit confirmation to Genie. Genie verifies the approved, unexpired challenge belongs to the user and corresponds to its in-memory challenge before using its second credential. For external MCP clients, the second `place_order` invocation uses the second credential after explicit user confirmation; an invocation alone is not independent proof of human consent. Never put credentials into logs, model prompts, or public traces.

Confirmation loss or an interrupted request is not automatically retried: inspect authoritative order history and cart first. If no order exists, request a fresh preview and approval. Challenge credentials live in process memory; process restart or a different worker can require recovery. The native UI decline calls the authenticated decline route before telling Genie. A bare conversational decline clears the agent state and secret but does not itself mark the database challenge rejected; the challenge expires, and this distinction needs further review.

## Verification actually run

- Frontend `pnpm lint`, `pnpm typecheck`, `pnpm test`, `pnpm build`, `pnpm format:check`: passed; **14 tests** (mocked component/service tests). Build JS 544.00 kB, 154.99 kB gzip; Vite reports a >500 kB chunk.
- Backend focused unit tests: **24 passed**. These include mocked database/agent tests and existing unit guardrail tests, not live Postgres integration.
- Backend auth/checkout/MCP/agent integration selection: **12 skipped** because `TEST_DATABASE_URL` and `TEST_REDIS_URL` were not configured. No live evaluator scores were generated.
- No browser desktop/mobile verification or live Supabase, Groq, MCP, or managed database verification in this closure.

## Reproduction commands

From repository root:

```sh
cd apps/frontend
pnpm lint && pnpm typecheck && pnpm test && pnpm build && pnpm format:check
cd ../backend
UV_CACHE_DIR=/tmp/twiggy-uv-cache uv run pytest -q tests/unit/test_evaluation_runner.py tests/unit/test_phase11_reconciliation.py tests/unit/test_phase10_agent_unit.py tests/unit/test_phase07_checkout_unit.py tests/unit/test_phase06_cart_and_policy_unit.py tests/unit/test_policy_distance_eta_ranking.py tests/unit/test_phase09_mcp_unit.py
# Supply dedicated isolated, non-production TEST_DATABASE_URL and TEST_REDIS_URL first:
UV_CACHE_DIR=/tmp/twiggy-uv-cache uv run pytest -q tests/integration/test_phase03_auth_integration.py tests/integration/test_phase07_checkout_integration.py tests/integration/test_phase09_mcp_integration.py tests/integration/test_phase10_agent_integration.py
# Against a running configured backend:
UV_CACHE_DIR=/tmp/twiggy-uv-cache uv run python ../../evals/mcp_smoke.py --base-url http://localhost:8000
UV_CACHE_DIR=/tmp/twiggy-uv-cache uv run python ../../evals/run_agent.py --base-url http://localhost:8000 --count 25 --output ../../evals/results/run-25.jsonl
UV_CACHE_DIR=/tmp/twiggy-uv-cache uv run python ../../evals/run_agent.py --base-url http://localhost:8000 --all --output ../../evals/results/run-40.jsonl
```

Use `--resume` on an existing output. Only an identity-issuance rate-limit record is automatically eligible to retry on resume; ambiguous attempts are never replayed. `--allow-simulated-approval` opts into simulated order placement and should only be used with isolated test data. Follow the backend test database safety checks; never point test fixtures at production.

## Remaining work and prerequisites

1. Provision isolated PostgreSQL and Redis and run the integration selection above. Add and run end-to-end cases for native second approval, decline/expiry, cross-user access, REST/MCP reconciliation, duplicate/concurrent placement, and process restart. Test against real MCP transport and verify no confirmation secrets appear in SSE or model contexts.
2. Configure Supabase Auth, database, Redis and an approved LLM provider including `GROQ_API_KEY` if Groq is selected. Verify the provider's quota/tool-calling support and environment variables without logging secrets. Run the official MCP smoke and the 25/40 intent runner; retain machine-readable reports without claiming unverified semantic success.
3. Antigravity: complete frontend review, desktop/mobile browser tests, address/notification/token workflows, keyboard and reduced-motion accessibility, detailed checkout delivery address, challenge error/reload UX, and design-reference fidelity. Review bundle splitting. Confirm the conversation UI handles declined or expired challenges and stream interruption.
4. Extend the evaluator with authoritative order-item dietary/allergen verification, semantic task and clarification scoring with a validated oracle, scenario-specific multi-turn plans where provided, and a clear cost model only if provider pricing/usage is known. Review handling of provider rate-limit events and resume reports before production-scale usage.
5. Configure safe hosting, CORS, `/mcp` public reachability, workers, migrations, dataset seeding, observability, cleanup and free-tier resource limits. Keep app credentials in environment-managed secrets. Deployment requires explicit user authorization.

## Current focused handoff — 2026-12-26

**Status: P1 safety gap remains open; do not deploy or describe the unsupported-allergen requirement as complete.** This section supersedes older phase-status claims above.

The latest change in `apps/backend/app/agent/service.py` locks the authenticated user and transactionally invalidates all their unconsumed standard/high-value checkout confirmations when Genie recognizes an explicit sesame/til exclusion. The same transaction persists the existing conversation marker. `apps/backend/tests/integration/test_phase10_agent_integration.py` verifies an existing REST confirmation is rejected after the Genie message and that another user's confirmation remains usable. Backend lint, formatting, mypy and 97 unit tests passed; the focused Genie/cart/checkout PostgreSQL/Redis selection passed 12 tests. No full integration suite, frontend suite, live model, or browser test was rerun in this handoff. The working tree contained existing developer changes; preserve them.

The critical remaining defect: the marker is not authoritative policy state. A new REST/MCP preview or a different conversation can bypass it. The dataset does not declare sesame/til, so never infer its absence. `order_constraints.additional_allergens` has a canonical-only PostgreSQL check and belongs to a cart; reusing it as a user-wide unknown-allergen block would be incorrect. Design a durable user-scoped block with a justified Alembic migration or an equivalent correct representation. Persist supported and unsupported labels distinctly, update the shared policy and search/menu/cart/preview/placement paths, serialize updates with checkout under the user lock, invalidate approvals atomically, and return a stable structured reason. Provide an explicit authenticated recovery flow for genuinely clarified restrictions; do not let model-generated tool calls silently remove a safety block. Test migrations on disposable PostgreSQL and cover before/after preview, existing confirmation replay, user isolation, REST/MCP, known allergens, and deliberate resolution. The backend can enforce only constraints actually transmitted by a client.

Other blockers: Gemini's previous process-environment key returned `API_KEY_INVALID`; correct it locally and verify account free-tier eligibility before inference. Numes accepts `LUME_API_KEY`/`LUME_LLM_MODEL`; its free endpoint was rate limited during multi-turn tool verification. Historical 25-intent Groq results remain unchanged. The local comparison runner accepts explicit provider/model labels but checks the actual provider only after a usage event; use a separately configured disposable backend and free-tier account:

```sh
PYTHONPATH=apps/backend uv run --project apps/backend python evals/provider_capability.py --only-tool --delay 12 --output evals/reports/numes_capability_next.json
PYTHONPATH=apps/backend uv run --project apps/backend python evals/compare_providers.py --provider numes --model deepseek/deepseek-v4.1-flash:free --base-url http://127.0.0.1:8000 --confirm-isolated-backend --confirm-free-tier --output evals/reports/numes_genie_next.json
```

Run the comparison only after the provider capability gate passes; neither command proves account billing or backend isolation by itself. Do not pass credentials in command arguments or output. The last desktop preview reached the sign-in screen but the build lacked Supabase Auth configuration; signup, email confirmation, authenticated workflows, mobile layout and cross-account browser acceptance remain outstanding. Hosted acceptance requires verified hosting limits, secrets, CORS, Supabase redirects, durable workers, MCP/SSE, dataset redistribution permission, and explicit user authorization before any deployment or push. Simulated orders and delivery are not real payments or live GPS.

## Evaluation reporting correction — 2026-12-26
The working tree has advanced since the earlier handoff: it contains a durable unsupported-allergen policy implementation and a persisted conversational challenge-decline path. Verify their current integration evidence in `DEVELOPMENT_STATUS.md` rather than treating the older sesame and decline warnings above as current facts. The evaluator previously inferred task success from passing guardrail checks alone, even when the requested task had not been completed. That inference is removed: absent a validated completion oracle, non-failing scenarios now require review and report `task_success: null`. Existing saved reports were not rerun or recalculated and are not directly comparable under this corrected logic. Mocked evaluator tests: 3 passed. A focused backend unit run before the correction passed 55 tests; the agent integration selection skipped 4 tests because isolated service URLs were not configured in this session.
# Release-candidate interruption checkpoint

The developer requested an immediate report and handoff. See `DEVELOPMENT_STATUS.md` under “Release candidate work in progress — handoff to Antigravity” and “Final Release Candidate Closure (2026-12-27)” for current results and blockers. The confirmation-bound delivery review has been hardened server-side so saved-address previews missing `address_id` fail closed, the full isolated PostgreSQL/Redis backend suite passed (`179 passed`, `0 failed`, `0 skipped`), all 25 NVIDIA evaluation scenarios have been reviewed in `evals/reports/formal_nvidia_rc_reviewed.json` and `docs/evals/NVIDIA_FINAL_REVIEW.md`, and `make check` (`139` backend unit tests, `22` frontend tests, `pnpm build`) passed. Live browser re-run of the Liquid Glass `#login` screen and hosted deployment remain pending authorization.

## Release coordination · Gemini evaluation

Antigravity should use the root `.env` key for Gemini. A stale exported `GEMINI_API_KEY` shadows the valid file key. Launch with `env -u GEMINI_API_KEY make dev-backend` when relying on the root file. For hosted use, configure the valid key directly in the host secret store. Gemini 2.5 Flash is selected locally after the partial review in DEVELOPMENT_STATUS.md. Check quota before use because intent 24 hit a rate limit. Restart existing backend processes to pick up changes. The free-tier confirmation applies only to the previously confirmed account.

## Final CI, Dataset & Deployment Readiness · 27 December 2026

- **CI fixed:** `.github/workflows/ci.yml` separates `backend` (lint, format, mypy, 142 unit tests, 3 non-dataset migration/synthetic integration files) from `backend-dataset-integration` using `GITHUB_OUTPUT` (zero direct `secrets.*` references in `if:`), reporting `Not Executed` in `$GITHUB_STEP_SUMMARY` when `TWIGGY_DATASET_ARCHIVE_URL` is absent.
- **Dataset publication risk mitigated for future commits:** Removed `apps/backend/app/modules/search/city_centroids.json`, added `TWIGGY_CITY_CENTROIDS_PATH` runtime override in `eta.py`, and updated `.gitignore` and `.dockerignore` to exclude derived `data/` JSON exports and `evals/reports/*.jsonl` without rewriting Git history.
- **Local verification:** `REQUIRE_DATASET_TESTS=1` isolated integration suite passed **46 passed, 0 failed, 0 skipped** (`39.40s`); `make check` (**142** backend unit, **25** frontend Vitest) and `pnpm build` passed.
- **Pending developer authorizations:** Push to `origin/main` (for hosted CI verification), dataset redistribution/hosted-use confirmation with organizers, and cloud deployment (Oracle Always Free ARM64 preferred, Render + Vercel fallback).

