# Twiggy MCP Client Integration

The public developer portal is linked from the application’s Developers navigation (#dev). This file contains reproducible client commands.

## Endpoint and transport

- Local: **http://localhost:8000/mcp**
- Transport: MCP Streamable HTTP
- Authentication: **Authorization: Bearer <evaluation or customer MCP token>**
- Hosted endpoint: **https://68.233.110.141.sslip.io/mcp**. See the [hosted acceptance checklist](../deployment/HOSTED_ACCEPTANCE_CHECKLIST.md).
- Typed tool calls use an outer **params** object. **view_cart** uses **{}**; **preview_order** permits omitted params.

## Five-minute check with a running backend

Requires curl, jq, a running PostgreSQL-backed server with migrations and authorized dataset, and supported Node.js. The current official Inspector docs list Node **22.23.4+**, **24.22.1+**, or **26.12.1+**. Check the [official Inspector README](https://github.com/modelcontextprotocol/inspector) for current requirements.

~~~bash
export API_BASE_URL="http://localhost:8000"
curl -fsS "$API_BASE_URL/health/ready"

# Fresh isolated customer identity; raw token stays in this shell.
TOKEN="$(curl -fsS -X POST "$API_BASE_URL/api/eval/token" \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}' \
  | jq -er '.token')"
test -n "$TOKEN" && echo "Evaluation token captured"

npx @modelcontextprotocol/inspector --cli "$API_BASE_URL/mcp" \
  --transport http --header "Authorization: Bearer $TOKEN" --method tools/list
npx @modelcontextprotocol/inspector --cli "$API_BASE_URL/mcp" \
  --transport http --header "Authorization: Bearer $TOKEN" \
  --method tools/call --tool-name view_cart --format json
unset TOKEN
~~~

POST /api/eval/token returns 201, { "token": "..." }, and Cache-Control no-store. It creates an isolated customer-only identity and is rate limited. Never enable shell tracing or paste bearer values into screenshots/chat/source control.

## Local installation

Configured Git remote: **https://github.com/Gyanprakash136/Genie-The-agent.git**. Repository access and challenge publication eligibility have not been independently verified.

~~~bash
git clone https://github.com/Gyanprakash136/Genie-The-agent.git
cd Genie-The-agent
cp .env.example .env
# Configure .env locally; do not commit it.
make setup
~~~

The authorized dataset twiggy_genie_v1/ is excluded pending redistribution permission. Obtain it through an authorized private channel. Never seed an unintended database.

The repository Compose file provides disposable test services:

~~~bash
docker compose --profile test up -d test-postgres test-redis
export DATABASE_URL='postgresql+asyncpg://twiggy_test:twiggy_test_password@127.0.0.1:5433/twiggy_test'
export MIGRATION_DATABASE_URL='postgresql+asyncpg://twiggy_test:twiggy_test_password@127.0.0.1:5433/twiggy_test'
export REDIS_URL='redis://127.0.0.1:6380/0'
cd apps/backend && uv run alembic upgrade head
cd ../..
uv run --project apps/backend python scripts/seed_dataset.py
make dev-backend
~~~

Run make dev-frontend from another repository-root terminal. Example DB credentials above belong only to Compose test services. Do not point tests or seed commands at managed production data. Windows PowerShell equivalents are unverified; WSL2 can run these macOS/Linux commands.

## Official MCP Inspector

In the Inspector UI, choose Streamable HTTP, use the /mcp URL, and add the custom header:

~~~text
Authorization: Bearer <locally-issued-token>
~~~

Official [Inspector CLI docs](https://github.com/modelcontextprotocol/inspector/blob/main/clients/cli/README.md) document custom headers and tool calls. The project’s official SDK HTTP smoke script passed in an earlier checkpoint; the Inspector UI itself was not exercised in this portal task. Do not put tokens in URLs.

## Official Python MCP SDK

The project lock resolves mcp==2.4.1. This example uses the same API shape as the project smoke test.

~~~bash
python -m pip install 'mcp==2.4.1' 'httpx>=0.28,<1'
export TWIGGY_MCP_TOKEN="$TOKEN"
~~~

Save as mcp_check.py and run python mcp_check.py:

~~~python
import asyncio
import os
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def main():
    token = os.environ["TWIGGY_MCP_TOKEN"]
    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {token}"}, timeout=30
    ) as http:
        async with streamable_http_client(
            "http://localhost:8000/mcp", http_client=http
        ) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                print([tool.name for tool in tools.tools])
                result = await session.call_tool("view_cart", {})
                if result.is_error:
                    raise RuntimeError("MCP view_cart returned an error")
                print(result.structured_content)

asyncio.run(main())
~~~

Async context managers close HTTP client, transport and MCP session. Tool failures have is_error=true. Project HTTP smoke command:

~~~bash
uv run --project apps/backend python evals/mcp_smoke.py \
  --base-url http://127.0.0.1:8000
~~~

The script creates an evaluator user, checks exact discovery of all 11 tools, then calls authenticated view_cart.

## Local verification

The portal quickstart ran against disposable PostgreSQL and Redis with the authorized dataset. Alembic upgrade, seeding, readiness, evaluation token issuance, Inspector CLI discovery and view_cart, and Python SDK discovery and view_cart succeeded. The Python tutorial completed standard and high-value simulated checkouts using separate identities. The high-value run requested a second approval before returning the order for tracking. The interactive Inspector UI and Cursor configuration remain unverified. The [deployment record](../../DEVELOPMENT_STATUS.md) separately reports a successful hosted SDK smoke check.

## Other compatible clients

- Cursor documents remote header authentication. The example below is illustrative and untested. See [current Cursor MCP docs](https://cursor.com/guides/coding-agent-mcp).
- Inspector CLI supports custom bearer headers per official docs; the interactive UI is untested here.
- Claude, ChatGPT and other clients are not claimed verified. OAuth-dependent account linking/dynamic registration is not implemented.

Keep any real token out of committed config:

~~~json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://localhost:8000/mcp",
      "headers": { "Authorization": "Bearer <locally-issued-token>" }
    }
  }
}
~~~

## Authentication and scopes

POST /api/eval/token accepts diet, allergens, city, and optional INR budget. Evaluation tokens are customer-only. The server checks token digest, type, expiration, revocation and account status; invalid tokens return 401. They have no profile or token-management scopes.

Registered customers issue an MCP token through POST /api/auth/mcp-tokens using an authenticated Supabase token. Raw secret is returned once; GET /api/auth/mcp-tokens returns metadata; DELETE /api/auth/mcp-tokens/{token_id} revokes an owned token. Routes require registered-customer authorization and token:manage.

Tool scopes: catalogue:read, cart:read, cart:write, order:preview, order:place, order:read, order:cancel. Scope selection is validated.

## End-to-end ordering sequence

Human selection and explicit approvals are required. Never assume hard-coded dataset IDs remain eligible. Each typed call uses { "params": ... }.

1. Persist restrictions before affected operations, for example:

~~~json
{"params":{"additional_allergens":["peanut"],"diet":"veg","max_budget_inr":500,"price_comparison":"lte"}}
~~~

2. Search actual catalogue records; total budget applies to requested quantity:

~~~json
{"params":{"city":"Bengaluru","dish_name":"rasmalai","quantity":1,"max_price_inr":500,"price_comparison":"lte","sort_by":"recommended","limit":3}}
~~~

3. Let the human choose a returned result. Fetch get_menu using its restaurant_id and recheck the chosen dish, then call add_to_cart with that returned dish_id:

~~~json
{"params":{"dish_id":"<dish_id_from_search_or_menu>","quantity":1}}
~~~

4. Call view_cart. For an absolute quantity update, use the returned item/dish ID and current cart version:

~~~json
{"params":{"item_or_dish_id":"<item_uuid_or_dish_id>","quantity":2,"expected_cart_version":<current_cart_version>}}
~~~

5. Call preview_order with {} for the saved default location. Display authoritative items, total, ETA and warnings. Preview issues an expiring confirmation but does not place an order.
6. Collect explicit human approval for that exact preview. Only then call:

~~~json
{"params":{"confirmation_id":"<confirmation_id_from_preview>"}}
~~~

7. On successful placement use returned order UUID with track_order:

~~~json
{"params":{"order_id":"<order_uuid_from_placement>"}}
~~~

8. Call cancel_order only when requested by the human and the returned order is in an eligible state:

~~~json
{"params":{"order_id":"<order_uuid_from_placement>","reason":"Customer requested cancellation"}}
~~~

Angle-bracket fields are placeholders, not live IDs. Replace only from prior structured output. Inputs ending _inr are INR; outputs ending _paise are integer paise. Do not invent response values.

## High-value approval

Use a fresh evaluation token with budget 5000 instead of 500. Choose a quantity within that limit. For total strictly above ₹2,000 (total_paise > 200000), show preview and collect first explicit approval. Call place_order with its confirmation. SECOND_APPROVAL_REQUIRED means no order was created; response contains second-stage challenge/confirmation fields. Show amount again, collect a distinct approval, then call place_order with second_confirmation_id as the confirmation_id. Verify success before tracking. Exactly ₹2,000 does not trigger this stage.

An external MCP call is not proof of human consent; clients must collect both decisions. Payment is simulated and no real charge occurs.

## Errors and evaluation

Tool errors return isError=true with JSON content fields error.code, error.message, error.retryable, error.details and request_id. Unexpected failures are sanitized as INTERNAL_ERROR. Internal stack traces are not returned. Reconcile conflicts with view_cart; expired confirmations need a new preview and approval. Never auto-retry uncertain placement.

Historical reviewed Groq evaluation: 22 confirmed passes, 2 failures, 1 unresolved / 25 (88% overall; 91.7% decidable). Later providers are separate. Recent NVIDIA RC intents were not reviewed as passed and are not a formal success benchmark.
