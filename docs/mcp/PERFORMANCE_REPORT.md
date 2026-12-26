# MCP Performance Report

Measured locally against isolated PostgreSQL and Redis over real local HTTP Uvicorn (`127.0.0.1`) using `mcp==2.4.1` `streamable_http_client` (excluding LLM inference latency):

- `view_cart` via `/mcp` (5 requests): `p50 = 6.26ms`
- `search_restaurants` via `/mcp` (5 requests): `p50 = 7.08ms`

Comparison with direct REST endpoints measured in earlier phases (`GET /api/cart`: `p50 = 2.42ms`; `GET /api/orders/{id}`: `p50 = 2.25ms`): Streamable HTTP JSON-RPC framing + auth middleware adds ~3–4ms overhead per tool call locally.
