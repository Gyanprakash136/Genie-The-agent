# Phase 11 frontend: implementation and verification

Status: **in progress; not production complete**. The React application now uses the supplied prototype CSS and photography for the landing, developer view and a responsive workspace. The photos are illustrative and are not linked to catalogue dishes.

## Routes

The frontend uses hash routes: `#home` (public overview), `#dev` (public developer overview), `#login` (Supabase sign-in and registration), `#app/chat`, `#app/orders`, and `#app/settings`. App routes require a restored Supabase session and a completed backend profile. A landing request is kept in session storage as a draft until sent. The draft is not sent automatically.

## API integration

Supabase access tokens are sent as bearer credentials to the existing REST APIs. `GET /api/me` checks onboarding; profile editing uses `PATCH /api/me/profile`. Conversation list, creation, detail and streaming use `/api/chat/conversations` and its child routes. The cart uses `GET /api/cart`; the agent updates it through its MCP tools and the UI refetches authoritative state. Order list and cancellation use `/api/orders` and `/api/orders/{id}/cancel`. Order history currently refreshes by polling every 15 seconds, not SSE. The chat sends `explicit_confirm` only after a user action; confirmation credentials are never displayed or persisted by the UI. Interrupted chat turns are not retried automatically.

## Known gaps and limitations

- High-value registered-user approval is blocked: the challenge review/approval screen and subsequent final placement are not implemented. The current agent code directs Supabase users to approve a challenge, but does not itself complete placement after that action. No high-value order should be considered placed from this UI.
- The checkout preview is incomplete: item snapshots, warnings, expiry and restored preview details need a dedicated review screen. Recommendation cards, direct cart item editing, address management, notifications, detailed order timelines and SSE reconnection, MCP token management, and an integration settings view are not implemented.
- Developer documentation is introductory; typed tool examples, execution inspector, verified client installation instructions, and complete protocol documentation remain to be added.
- The supplied AuthPanel needs additional accessibility and error-state work. No error boundary or route-level splitting has been added. The layout and animations are a partial adaptation, not full prototype parity.
- Live authentication, account isolation, LLM streaming, ordering, and browser-based desktop/mobile interaction have not been verified against a running configured backend. The backend reports live LLM smoke testing pending provider credentials. Payment and delivery remain simulated.

## Verification

Frontend lint, Prettier check, TypeScript check, Vitest, and production build were run locally. Tests include the existing health/auth scaffold tests and streaming parser tests; they do not establish end-to-end commerce correctness. Vite warns that the JavaScript bundle exceeds 500 kB. No backend contracts or migrations were changed.

## Phase 11.1 progress

The workspace now renders recommendation cards from `recommendations_updated` MCP results, submits add/update/remove operations to `/api/cart`, includes the expected cart version for quantity changes, displays backend policy errors, and refreshes the cart after mutations. Checkout uses the REST preview and placement contracts, keeping both confirmation credentials only in component state. A high-value first placement consumes the `SECOND_APPROVAL_REQUIRED` response, fetches the authenticated challenge, requires an explicit approve or decline action, and requires a separate placement action after approval. The interface reports success only after the placement response. A network interruption during a mutation blocks further submission and directs the customer to check order history. Closing or refreshing the page loses the in-memory confirmation; a fresh preview is required.

Order history now provides status details and an authenticated SSE connection with `Last-Event-ID` reconnection and a REST refresh. The earlier statement that high-value approval is entirely absent is superseded by this implementation; the separate agent-driven approval path remains distinct from this REST checkout flow.

**Completion gate remains unmet.** This implementation has not been demonstrated against a live backend. Address CRUD, notifications, MCP token management, full developer documentation, rich checkout recovery, accessibility and mobile review, and the remaining requested integration tests are still outstanding. In particular, there is no tested recovery path after losing a high-value second confirmation credential. The checkout review can select an existing address, but does not create or edit one. The conversation's own confirmation state is not reconciled after REST checkout. Do not treat this as a completed production frontend.

Verification in this session: lint, formatting, typecheck, nine Vitest tests and production build passed. Three checkout tests use mocked API responses (standard placement, high-value approval, expired confirmation); they are not live integration tests. The build emits a 531.23 kB JavaScript bundle (151.86 kB gzip) and still warns about bundle size. Browser access was unavailable; desktop/mobile browser testing was not performed. Docker daemon socket access was denied in the sandbox, so isolated container-backed integration testing was not performed. Live Supabase and LLM credentials and backend availability were not verified.

## Phase 11.2 progress and verification

The backend records the preview's cart ID in conversation state and, when a pending conversation is read or a turn begins, checks for an order owned by that customer and cart. If found, it changes the conversation to `ORDER_PLACED`, clears its in-memory confirmation, and answers a stale approval without invoking the order tool. Older conversations without a cart ID can be resolved only while their server-side confirmation remains available; no order is guessed from order history. The frontend invalidates conversation, cart, and order queries after placement; the MCP `order_placed` event also clears checkout UI and refreshes cart and orders. This correction adds no endpoint or migration.

REST checkout keeps confirmation credentials in memory. After an interrupted placement it disables resubmission and links to order history. Expired, invalidated, or declined approvals require a fresh preview. A challenge whose initial review fetch fails can be reloaded during the same page session. A reload discards credentials; the customer should check order history before starting a fresh preview and approval. Ambiguous outcomes are never retried automatically.

Saved address create/edit/default/delete, notifications/read status, and MCP token creation/listing/revocation are wired to existing APIs. Creating an address requires user-entered latitude and longitude. Issued MCP tokens are displayed once in component memory; they are not stored in browser storage. Dietary preferences, allergens and budget remain in the existing profile form. The developer page now provides summaries of all eleven tool contracts and an explicitly illustrative trace; MCP discovery remains the source for full typed schemas. Specific external client integrations remain unverified.

**Implementation status:** Phase 11 remains in progress. The mandatory workflow has not been demonstrated end to end. Notable gaps include completing a high-value challenge initiated by the conversational agent, complete recovery for old conversations whose cart ID and in-memory confirmation were both lost, exhaustive typed public documentation and client-specific verified setup, full checkout address display, and requested test coverage for session restoration, cross-account isolation, cart consistency and SSE reconnection. The approved design has not been verified in a browser; fidelity remains partial.

**Automated verification:** frontend `pnpm lint`, `pnpm format:check`, `pnpm typecheck`, `pnpm test` and `pnpm build` pass; 13 Vitest tests include mocked checkout, account and stream tests. Backend `UV_CACHE_DIR=/tmp/twiggy-uv-cache uv run pytest -q tests/unit/test_phase11_reconciliation.py tests/unit/test_phase10_agent_unit.py` passes 6 tests, including mocked database reconciliation and stale approval handling. These tests do not establish transactional behavior against PostgreSQL. Frontend build: 542.61 kB JS, 154.65 kB gzip; Vite warns it exceeds 500 kB.

**Isolated integration:** `UV_CACHE_DIR=/tmp/twiggy-uv-cache uv run pytest -q tests/integration/test_phase10_agent_integration.py` skipped its one test because `TEST_DATABASE_URL` and `TEST_REDIS_URL` are absent. No PostgreSQL listener was detected on localhost:5432; the sandbox denied the local Redis connection. To reproduce with isolated non-production services, provide dedicated `TEST_DATABASE_URL` and `TEST_REDIS_URL`, then run that command from `apps/backend` (see backend test safeguards). Do not point tests at a production database.

**Live and visual verification:** Pending. Supabase/LLM/live ordering were not exercised. Browser access host returned unavailable, so neither desktop nor mobile browser verification was performed. Start the frontend locally with `cd apps/frontend && pnpm dev`; configure the documented Vite and backend environment first.
