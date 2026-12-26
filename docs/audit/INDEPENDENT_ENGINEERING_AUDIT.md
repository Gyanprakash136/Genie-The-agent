# Independent engineering audit — 2026-12-26

## Executive summary and scope

This is a **partial audit**, not a complete production-readiness assessment. The repository is a modular monolith with shared commerce services behind REST and MCP. This review examined the checkout decline path, selected agent orchestration, transaction locking, project documentation, evaluation limitations and local quality checks. It did not independently review every model, migration, endpoint, frontend flow or worker. No deployment or hosted acceptance was performed. All repository files were untracked at the start of this review; existing content was preserved.

## Findings

### P1 — Approved high-value challenge could survive a conversational decline (corrected locally)

- Evidence: `apps/backend/app/agent/service.py:260` previously suppressed every `AppError` from challenge rejection and continued to the response at `apps/backend/app/agent/orchestrator.py:133`, which states that checkout was cancelled. `apps/backend/app/modules/checkout/approval.py` previously prohibited rejection after approval. Thus a previously approved, unconsumed credential could remain valid despite the decline.
- Root cause: the challenge state machine treated approval as irrevocable before placement, and the agent treated unrelated rejection failures as successful cancellation.
- Correction: permit approved-to-rejected before consumption; `CheckoutService.decline_challenge` refuses a consumed confirmation and invalidates an unconsumed one under the existing user and row locks. Only an already-rejected error is treated as an idempotent conversational decline. Other errors propagate instead of reporting success.
- Regression: `apps/backend/tests/unit/test_phase07_checkout_unit.py` covers the approved-to-rejected transition and a mocked service rejection including confirmation invalidation. This does not demonstrate concurrent behavior against PostgreSQL; integration verification is still required.

### P1 — Model recommendations are not deterministically grounded (open)

- Evidence: `apps/backend/app/agent/orchestrator.py:493` passes the model's final text through without checking dish, restaurant or price claims against tool results. The preserved offline review documents unsupported dessert recommendations in scenarios 13 and 20. Recommendation cards come from search results, but this does not validate free text.
- Root cause: grounding is primarily instructed in the prompt rather than enforced on generated text. A safe general validator needs a carefully specified response contract and coverage for conversational context and no-results cases; no untested heuristic was introduced in this partial review.
- Required work: implement and test a deterministic grounded response contract, then rerun both historical failure scenarios separately when provider quota permits. Historical results must remain unchanged.

### P1 — Standard conversational decline does not revoke the backend confirmation (open)

- Evidence: the decline branch in `apps/backend/app/agent/orchestrator.py:133` clears the in-memory secret and reports cancellation, but the service's backend challenge rejection applies only to `AWAITING_SECOND_APPROVAL` (`apps/backend/app/agent/service.py:260`). The database confirmation can remain valid until expiry if its credential is held elsewhere.
- Required work: add a transactional, user-scoped revocation path for standard confirmations and tests covering REST/MCP reconciliation and races. Do not assume clearing process memory revokes a credential.

### P2 — Conflicting project status documents (open)

`README.md` says Phase 14, `DEVELOPMENT_STATUS.md` says Phase 13, and `docs/handoff/CODEX_HANDOFF.md` describes an older Phase 11 state. Their historical assertions should not be interpreted as independent current verification.

### P2 — Checkout and infrastructure verification gaps (open)

Cart mutations, preview, placement and challenge decisions acquire a user-row lock in their service methods, which is useful serialization evidence, but this review did not establish full lock ordering across every path or demonstrate duplicate-placement safety under actual concurrent PostgreSQL transactions. The database-backed test suite was skipped; migration compatibility, Redis outage behavior, official MCP HTTP interoperability, worker recovery and hosted acceptance remain unverified in this audit. The `mcp` dependency in `apps/backend/pyproject.toml` has no upper bound, although the lockfile resolves a version; upgrades require compatibility testing.

## Verification in this audit

- Backend: Ruff lint and formatting checks passed; mypy passed for 130 source files; consolidated pytest: **65 passed, 35 skipped**. The added checkout service test uses mocks. Integration fixtures require isolated test PostgreSQL and Redis; Docker access failed with permission denied. No managed database was touched.
- Frontend: ESLint, Prettier check, TypeScript, Vitest (**14 passed**) and production build passed. These tests do not establish browser accessibility or end-to-end behavior.
- MCP live smoke, LLM evaluation, EXPLAIN ANALYZE, migration round trips, load testing, and browser tests were not run. No before/after performance measurements were collected; no performance improvement is claimed.
- The historical 25-scenario review reports 22 passed, two failed, and one unresolved. Its zero recorded constraint violations are not proof that all recommendations were safe: the runner's checks are not a comprehensive semantic oracle. This audit did not reproduce the formal benchmark.

## Deployment blockers and limitations

Resolve the open P1 findings, run isolated database-backed concurrency and security tests, verify migrations and MCP over real HTTP, test frontend checkout and session isolation in a browser, validate deployment configuration and hosted acceptance, and independently review remaining authentication, policy, workers and models. External MCP clients must independently obtain human approval: possession or invocation of a confirmation credential is not independent proof of consent. Process-local confirmation secrets require explicit recovery after restart or routing to another worker. Production or submission readiness cannot be established from this partial audit.

## Closure work — 2026-12-26

The sections above describe the first audit pass. This section supersedes their earlier test availability and the status of the standard revocation finding.

### P1 — Standard conversational confirmation revocation: corrected, with scope below

`CheckoutService.revoke_confirmation` locks the authenticated user's row and then the confirmation, verifies its digest, owner and recorded cart, and marks an unconsumed confirmation invalidated in the caller's transaction. The conversation service commits that change and the `CART_EDITING` state together; only after commit does it clear the in-memory credential. Missing credentials or invalid cart metadata fail without reporting success. Consumed confirmations are rejected, preserving placed orders. Repeated invalidation is harmless. The existing placement path rejects invalidated confirmations. The prior high-value revocation correction remains in place.

`tests/unit/test_audit_closure.py` checks user/cart scoping, consumed credentials and repeated revocation with mocks. `tests/integration/test_phase07_checkout_integration.py::test_revocation_replay_and_placement_race` uses isolated PostgreSQL to verify cross-user rejection, replay rejection, and a concurrent revocation versus placement. Existing integration tests cover concurrent duplicate placements. These tests exercise the checkout service and HTTP placement; they do not cover every failure window in the complete conversational streaming flow.

### P1 — Recommendation grounding: mitigated; closure remains open

The agent no longer emits model-written prose as final assistant text. It suppresses intermediate search/menu result events, re-runs the authenticated search immediately before display, validates the bounded result with `SearchRestaurantsOutput`, and emits cards from that typed result. Search evidence is per turn and discarded after an in-turn constraint update. The frontend clears existing cards when a new turn starts. Mocked tests cover the historical fabricated dessert/price examples, a fabricated identifier and restaurant, empty results, stale search data, changed allergen/budget arguments, and a description field injected into the structured result.

This is a conservative interim guard, not the requested complete recommendation architecture: it does not implement an ID-selection protocol or display validated menu results, and replacing all free-form model replies with generic text degrades clarifications, menu responses and order explanations. A model can still fail to transmit a newly expressed restriction to the backend; fresh search only enforces constraints the backend actually received. Nor has this been exercised with live LLM scenarios or a database-backed grounding test. Therefore the P1 remains open until those functional and constraint-transmission gaps are addressed and tested. Existing cards may also become stale if another client changes constraints after the last refresh; final commerce operations still revalidate server-side.

### Actual verification

- Disposable Homebrew PostgreSQL and Redis were started in `/private/tmp` on local-only ports; no managed database was used. Existing checkout and MCP integration selection: 7 passed, including the new race test. The full isolated integration suite: 36 passed. An SSE library shutdown watcher logged a pending-task warning after the focused selection; the tests themselves passed.
- Official SDK HTTP smoke against the temporary backend: discovery of 11 tools and authenticated `view_cart` passed. This is not a hosted or full LLM-driven acceptance test.
- Backend Ruff, formatting and mypy passed; consolidated unit and integration results are recorded in the development status update.
- Frontend ESLint, Prettier, TypeScript, production build and 14 Vitest tests passed. Browser end-to-end testing was not performed.
- Historical evaluation artifacts were preserved. No live Groq rerun or new benchmark claim was made.

### Performance investigation

`GenieMCPClient.call_tool` constructs a fresh HTTP client, Streamable HTTP transport and MCP session and calls `initialize` for each operation. `MCPToolRegistry` caches discovery schemas but not those per-call connections. The grounding guard currently adds one fresh authenticated search for displayed results and thus can increase latency. Provider retry logic and the historical 30.3-second result were not measured under comparable live conditions in this pass. No before/after performance improvement is claimed; safe session reuse, query counts and provider retry attribution remain unmeasured work.

### Modified files in closure work

- `apps/backend/app/modules/checkout/service.py`, `apps/backend/app/agent/service.py` and `apps/backend/app/agent/orchestrator.py` — revocation and guarded responses.
- `apps/backend/tests/unit/test_audit_closure.py` and `apps/backend/tests/integration/test_phase07_checkout_integration.py` — regression tests.
- `apps/frontend/src/App.tsx` — clear recommendation cards at the start of a new turn.
- `docs/audit/INDEPENDENT_ENGINEERING_AUDIT.md` and `DEVELOPMENT_STATUS.md` — audit evidence and status.

### Release status

Audit closure is **not achieved**: the recommendation P1 described above remains open, and the broader independent security and architecture review was not completed. Hosted acceptance, real-client compatibility beyond the local smoke, deployment configuration, frontend browser flows, and full grounding/constraint tests remain release blockers. No deployment or Git push was performed.

## Conversational recovery — 2026-12-26

**The agent correctness P1 remains open.** This pass restores limited behavior but does not meet the complete closure criteria for grounded multi-turn conversation and reliable interpretation of every safety-critical constraint.

Two failing mocked regressions were reproduced before implementation: a specific clarification was replaced with a generic search question, and an empty cart was described only as a processed request. The agent now permits a small allowlist of non-factual clarification questions and renders cart, menu, and order-status responses using typed backend data. Menu output is bounded to eight records; it does not make model-generated price or restaurant claims. The existing per-turn search refresh and card grounding remain in place, and checkout gates were not changed.

A conservative `constraint_guard` recognizes some literal allergy, vegetarian/Jain/eggetarian, price-limit and delivery-time expressions. Recognized restrictions are sent through the existing `set_order_constraints` MCP tool before model-directed commerce tools; unrecognized targets in several allergy expressions and ambiguous generic nut restrictions trigger clarification. Strict `under` is sent as `lt`. Conflicting model-directed updates to a recognized restriction are blocked. These are partial safeguards, not a complete natural-language parser. For example, unrecognized phrasing such as “sesame-free” can still fail to reach the backend, and unsupported ingredient exclusions cannot be enforced as canonical allergens. Corrections, disjunctions, multi-turn references and all implicit safety statements need further work and adversarial tests. Do not assume the new parser guarantees constraint capture.

The interim system still replaces most unconstrained model prose with a generic response, does not implement the requested model-selected ID protocol or conversation-scoped evidence store, and may repeat searches. The newly added response renderers are unit-tested; conversational menu selection, replacement, less-spicy changes, cross-conversation evidence isolation and live LLM behavior have not been comprehensively verified. Recommendation evidence can become stale after another client changes restrictions. These remain release blockers for P1 closure.

**SSE test cleanup:** the observed pending task was `sse_starlette.sse._shutdown_watcher`, an SDK-created per-event-loop polling coroutine. A test-only autouse fixture now cancels and awaits that specific watcher before the pytest loop closes. The final consolidated suite exited without the previous pending-task warning. An earlier attempt at this fixture caused three teardown errors; it was corrected before the final run.

**Final verification:** backend Ruff lint and format, mypy (132 source files), and consolidated pytest passed: **116 passed**, including isolated PostgreSQL/Redis integration tests. Focused recovery tests use mocked LLM/tool results; they are not live model verification. Frontend ESLint, formatting, TypeScript, Vitest (**14 passed**) and production build passed. Official MCP SDK HTTP discovery and authenticated `view_cart` passed against a temporary local backend and isolated database (11 tools). No live Groq scenario, hosted acceptance, browser end-to-end test, or new performance comparison was run. Historical evaluation artifacts were preserved.

**Files changed in this pass:** `apps/backend/app/agent/constraint_guard.py`, `apps/backend/app/agent/responses.py`, `apps/backend/app/agent/orchestrator.py`, `apps/backend/tests/unit/test_agent_recovery.py`, `apps/backend/tests/conftest.py`, this report, and `DEVELOPMENT_STATUS.md`. No deployment or push was performed.

## Provider comparison update — 2026-12-26

Gemini and Numes adapters were added using the existing OpenAI-compatible async transport, with manual selection, Gemini free-tier confirmation gating, and Numes zero-price routing and the requested free-model allowlist. Gemini-compatible tool-call metadata is retained for subsequent model requests. Provider transport tests are mocked and do not establish live interoperability or account-level cost. The Gemini read-only model catalogue returned HTTP 400 `INVALID_ARGUMENT`, and the Numes key was not available. No comparable live evaluation was run; no comparative accuracy, safety, latency or cost claims can be made. The semantic constraint and conversational grounding P1 remains open. See [provider comparison](../evals/PROVIDER_COMPARISON.md) and its machine-readable status. Historical evaluation files were not modified.

Provider-pass verification: backend Ruff lint and formatting, mypy, and **121 consolidated tests passed** with isolated PostgreSQL and Redis. New provider tests use mocked HTTP, and no live comparison or frontend rerun was performed in this pass.

## Engineering checkpoint — 2026-12-26

**Production and agent P1 closure remain blocked.** This pass reproduced and corrected:

1. Explicit sesame-free and til-free requests were not reliably recognized. Since dataset allergen metadata does not include sesame, Genie now states it cannot verify safety and retains a conversation-scoped marker that prevents subsequent Genie tool use/approval in that conversation. Tests cover `sesame-free`, `no sesame`, `without til`, allergy language, a later confirmation and conflicting confirmation/decline flags. This is not durable backend-wide enforcement: the marker is conversation state, may not survive interrupted persistence or a new conversation, does not revoke a previously issued backend confirmation, and cannot protect an external client that omits the restriction. These are open P1 limitations.
2. An explicit approval flag could override accompanying modification language and attempt placement. Genie now refuses such mixed requests and requires recovery before another confirmation. Mocked regression coverage verifies no MCP placement call is made. Existing backend confirmation and revocation mechanisms were not changed.
3. Changing an existing `lt` budget to `lte` at the same amount silently loosened the strict spending limit. The shared cart service now requires the existing explicit loosening flag; an isolated PostgreSQL regression verifies rejection and permits a genuinely tighter amount with `lte`. REST and MCP share this service.

The full agent semantic-understanding and recommendation protocol are not complete. Free-form conversational responses remain restricted, not every allergy expression is recognized, and no representative live multi-turn evaluation was completed. No P0 was identified in this focused pass; no comprehensive review was undertaken. Do not claim that no P0 exists elsewhere.

A local read-only MCP experiment used ten `view_cart` calls per method against loopback and disposable PostgreSQL/Redis: fresh client mean 21.21 ms, reused session mean 7.39 ms, and one session initialization 2.14 ms. This compares two approaches, not a before/after code change; it does not measure remote network latency, concurrency, user isolation under session reuse, or explain the historical 30.3-second agent latency. No optimization or production-scale claim is made. The official local MCP discovery and authenticated cart smoke passed.

Frontend ESLint, formatting, TypeScript, Vitest (14 passed) and production build passed. A desktop Chrome preview rendered the landing and sign-in route, but the preview build reported Supabase Auth was not configured; signup, sign-in, mobile and authenticated end-to-end acceptance were not performed. No production database was changed.

Changed code: `apps/backend/app/agent/confirmation_gate.py`, `constraint_guard.py`, `orchestrator.py`, `service.py`, and `apps/backend/app/modules/cart/service.py`; associated regression tests are in `tests/unit/test_agent_recovery.py`, `tests/unit/test_phase11_reconciliation.py`, and `tests/integration/test_phase06_cart_integration.py`. A local Numes capability checkpoint report was added. Historical evaluation reports were preserved.

Verification addendum: backend Ruff, formatting, mypy and consolidated tests passed (**134 passed**). A subsequently added isolated HTTP/database integration test independently passed and confirms that the sesame marker survives a completed conversation turn and blocks the next Genie confirmation. This does not remove the backend-wide sesame and existing-confirmation limitations above.

## Focused unsupported-allergen handoff — 2026-12-26

**P1 remains open: backend-wide unsupported-allergen enforcement is not implemented.** When Genie receives one of the explicitly recognized sesame/til exclusion phrases, `AgentConversationService.stream_turn` now acquires the existing per-user lock, invalidates that user's unconsumed checkout confirmations, and records the conversation marker in the same transaction. This supersedes the earlier statement that an existing confirmation is not revoked for this Genie path. The existing repository update includes standard and high-value confirmation stages and does not touch another customer's confirmations or consumed orders.

An isolated HTTP/PostgreSQL integration test creates a REST checkout preview, sends a sesame-free Genie message, verifies that the original confirmation is rejected, and verifies a second customer's confirmation still places successfully. The focused integration selection for Genie, checkout and cart passed **12 tests**. Backend Ruff lint, formatting, mypy and **97 unit tests** passed. The full integration suite was not rerun in this pass. Tests use isolated database and Redis; no live provider or browser verification was performed.

The marker is still scoped to a single conversation. A customer can request a fresh REST/MCP preview, start another conversation, or otherwise use another channel after the initial invalidation, because neither the user profile nor the cart policy stores an unsupported-allergen block. Existing `order_constraints.additional_allergens` is restricted by a database check to canonical dataset allergens and is bound to a cart; simply inserting `sesame` into it would both conflate unverified and recorded allergen metadata and fail to provide user-wide persistence. A schema change or another carefully justified authoritative user-scoped representation is required for complete closure. It must be enforced in search, menu, cart mutation, preview and placement under the existing user lock; its explicit authenticated resolution must not be automatically triggered by the LLM. No such migration or resolution endpoint was added here. External assistants must transmit restrictions to the backend; the server cannot enforce information it never receives.

Files changed for this focused handoff: `apps/backend/app/agent/service.py`, `apps/backend/tests/integration/test_phase10_agent_integration.py`, `DEVELOPMENT_STATUS.md`, `docs/audit/INDEPENDENT_ENGINEERING_AUDIT.md`, and `docs/handoff/CODEX_HANDOFF.md`. Other pre-existing uncommitted changes were preserved.

## Acceptance checkpoint — 2026-12-26

Migration `0016_user_unverified_allergens` and the associated uncommitted profile/policy changes supersede this report's earlier statement that there is no durable unsupported-allergen state. The local unfiltered suite passed all **137 collected and executed tests**, with zero failures, skips or deselections, against disposable PostgreSQL/Redis. The previously reported marker selections missed 42 unmarked tests in `tests/unit`; CI and Makefile now select directories. This result does not establish production readiness or validate all unstructured language.

In an isolated live HTTP/MCP check, a transmitted unsupported sesame constraint caused both a fresh MCP/REST preview and an existing MCP confirmation to be rejected; the evaluation bearer was forbidden from the profile resolution endpoint. An authenticated human resolution flow was not tested in a browser. Separate direct simulated MCP checks placed standard and high-value orders after the two tool invocations required for the latter, verified order details against the REST authority and exercised tracking. Quantity modification and same-restaurant replacement were also checked directly. These are not LLM-driven ordering or independent proof of human consent.

Backend Ruff, formatting and mypy passed. Frontend lint, formatting, TypeScript, Vitest (14 passed), and production build passed. A local frontend Docker build passed after fixing omitted public assets/configuration and pinning the package manager; the Dockerfile's publishable key must never be replaced by a secret. Hosted acceptance, authenticated desktop/mobile workflows, and a new 25-intent live evaluation remain outstanding. No paid inference, deployment or push was performed.
