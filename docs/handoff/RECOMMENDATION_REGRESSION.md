# Antigravity handoff — interactive recommendation regression

**Checkpoint** · 27 December 2026. Work paused at the developer's request. Base commit b8e2a73 on main. Nine backend files modified locally. No frontend changes in this pass. No commit, push, deployment, production mutations or provider changes. **Do not deploy the backend alone.** Its new short replies rely on the frontend displaying the cards.

## What was verified

- The production URL https://genie-the-agnet-twiggy.vercel.app returned HTTP 200. Its public bundle /assets/index-CYz_2qT4.js (SHA-256 prefix d524b1ae557b) contains recommendations_updated, Add to cart, View menu and the expected Oracle backend URL. This identifies the artifact, without proving the source SHA. Backend /health/live returned 200. /openapi.json returned 404. Record the actual Vercel deployment commit and Oracle image revision from the deployment consoles.
- Both deterministic and model-driven discovery already emitted structured recommendations_updated. The service serializes SSE as JSON in data frames. Frontend streamTurn parses the frames. App.tsx stores results in local React state and final text does not explicitly clear that state.
- **Reproduced reload defect** — the conversation response held messages and reference metadata only. Selecting a thread cleared cards, and history restored only text. The new integration test initially failed with KeyError: recommendations. It now passes. Menu exploration previously emitted a text list and saved IDs without card records.
- The precise cause of the reported production screenshot remains unconfirmed. Check a fresh authenticated POST stream and the matching history request in DevTools. Determine whether the event was emitted, parsed, mounted and scrolled into view. Avoid recording credentials or private addresses. Masala Cafe 68 is in Mumbai. Check the actual customer delivery city and turn timestamp before classifying it. Earlier history can contain pre-hotfix results. The current search service rejects conflicting saved-address cities. No evidence yet of a new cross-city regression.

## Local implementation

- apps/backend/app/agent/schemas.py and routes.py — optional GET /api/chat/conversations/{id}?include_recommendations=true returns recommendations alongside messages. The new RecommendationSet contains the normal search response plus quantity and reference_id. POST /messages accepts optional reference_id.
- apps/backend/app/agent/references.py — stores up to three references with IDs, price, city, validated search parameters, quantity and creation time. Reference ID is the creation timestamp. Existing ten-minute expiry applies. Rehydration preserves original order and rejects changed identity, price, city, availability or missing results. Older references without search parameters require a fresh search.
- apps/backend/app/agent/service.py — checks ownership before opt-in refresh and repeats the search through authenticated MCP outside the DB transaction. Only RECOMMENDING conversations with live references qualify. A stale supplied reference_id returns HTTP 409 before recording a message. This check is opt-in. The current frontend still bypasses it via direct REST cart addition.
- apps/backend/app/agent/orchestrator.py — both search paths emit the same structured set. Menu exploration now intersects get_menu with a restaurant-scoped search for current eligibility and ETA. Both paths return at most three cards. Successful cart mutations clear the recommendation set. The menu branch currently does an additional MCP read. Verify its failure behavior and event logging.
- apps/backend/app/agent/responses.py — brief recommendation introduction and allergen caveat replace repeated dish details. Historical prose remains in history.
- apps/backend/tests/integration/test_phase10_agent_integration.py — new test_recommendations_reload_and_reject_superseded_card at line 852 checks three portions, reload, supersession rejection, menu eligibility and two-portion cart state. Updated existing menu test to compare the structured event with the database. Updated assertions in tests/unit/test_audit_closure.py and tests/unit/test_phase15_concierge.py for the shorter text.

## Verification at pause

**11 passed** in tests/integration/test_phase10_agent_integration.py against disposable loopback PostgreSQL and Redis, with the authorized dataset and scripted model. The whole module ran once after the fix. git diff --check passed. The two modified unit modules, backend lint, formatting, mypy, frontend checks, browser acceptance and live inference remain outstanding. Do not count earlier checkpoints as verification of these changes.

## Next steps for Antigravity

1. **Finish frontend hydration first.** In apps/frontend/src/App.tsx around lines 292–308, type the optional recommendations field and request include_recommendations=true when opening an existing thread or recovering an interrupted stream. Use only fresh server-validated results. Never parse assistant text or render raw state_metadata. Do not hydrate cached records during a new turn. Preserve live cards when final text arrives. Avoid overwriting user quantity edits on a refetch of the same reference_id. Replace the full set and reset quantities when the ID changes. Keep group quantities unset until explicitly chosen. Offer a fresh search for expired or legacy references.
2. **Bind card operations.** App.tsx around lines 528–590 currently sends Add to cart directly to REST with dish_id and quantity. Route card selection through the existing chat ordinal flow with the displayed reference_id and explicit portion count. Extend streamTurn in apps/frontend/src/services/commerce.ts with an optional reference_id in the JSON body. Use the first, second or third dish in displayed order. For View menu use the ordinal of the unique restaurant in first-seen order, matching resolve_restaurant_reference. Handle HTTP 409 by clearing the set and requesting fresh options. Preserve direct REST cart editing elsewhere. Disable duplicate actions while pending.
3. **Close safety gaps before release.** Revalidate the selected record and quoted price against current search eligibility before a bound mutation. Existing ordinal flow checks menu availability and CartService rechecks the combined budget and delivery rules, but price drift and a concurrent supersession during an in-flight turn still need explicit coverage. Confirm that model-proposed adds cannot bypass stale evidence. Check that changed restrictions clear evidence and that menu exploration retains applicable quantity and group constraints. Avoid storing additional credentials during repeated detail reads. Keep approval and revocation gates intact.
4. **Fix stream lifecycle.** App.tsx clears cards on each send and thread switch. Abort or ignore late events from an old thread. Prevent concurrent sends. Test fragmented CRLF boundaries in commerce.ts because normalization currently happens per chunk. On interruption, refetch authoritative state instead of replaying mutations. Check .messages overflow in production.css and scroll the newly mounted set into view without moving the customer away from an active selection.
5. **Complete follow-ups.** Verify Add the first one, Make it two, Show me the menu, location, cheaper, closer and replacement. Unqualified menu lookup currently resolves only a unique restaurant. Ask for clarification when ambiguous. Use verified city information, never invented street addresses. Cheaper should compare against the selected price. Closer requires actual distance evidence, since ETA is not distance. Preserve the existing guarded, non-atomic replacement flow and explain partial failures.
6. **Test the full chain.** Add frontend tests for both live and refreshed cards, final text, empty sets, quantities, actions, thread isolation and interrupted streams. Extend backend coverage for expired references, changed profile/address/price, unsupported allergens, cross-city filtering, model-driven menu and concurrent supersession. Use the adopted test fixtures. Run the commands below.
7. **Hosted acceptance only after explicit authorization.** Deploy compatible backend and frontend revisions together. Use a dedicated account with a verified delivery city. Start fresh, search for biryani, compare the event with visible cards, choose two portions, add, inspect the authoritative cart, view the menu, preview, explicitly approve a standard simulated order and track it. Verify desktop and mobile, refresh, thread switching and forbidden cross-city selection. Record sanitized evidence and both revisions. No new formal benchmark is required.

## Commands

Run from the repository root. Use the authorized private dataset and isolated test services. Never target a managed database with integration fixtures.

```bash
cd apps/backend
uv run ruff format app/agent tests/integration/test_phase10_agent_integration.py tests/unit/test_audit_closure.py tests/unit/test_phase15_concierge.py
uv run ruff check app tests
uv run mypy app
uv run pytest tests/unit -q
REQUIRE_DATASET_TESTS=1 uv run pytest tests/integration/test_phase10_agent_integration.py tests/integration/test_phase05_search_and_catalogue_integration.py tests/integration/test_phase06_cart_integration.py tests/integration/test_phase07_checkout_integration.py -q
cd ../frontend
pnpm lint
pnpm format:check
pnpm typecheck
pnpm test
pnpm build
```

Set TEST_DATABASE_URL and TEST_REDIS_URL to separate disposable services before integration testing. The temporary local harness /private/tmp/rec_tests.py was used from apps/backend with `.venv/bin/python /private/tmp/rec_tests.py test 8045 rec tests/integration/test_phase10_agent_integration.py --tb=short --show-capture=no`. It creates and stops isolated instances. It is outside Git.
