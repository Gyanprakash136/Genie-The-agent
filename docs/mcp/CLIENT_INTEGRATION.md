# MCP Client Integration

## Evaluation & Local Testing
1. Start the backend (`uvicorn app.main:app --host 0.0.0.0 --port 8000`).
2. Obtain a bearer token:
   ```bash
   curl -s -X POST http://localhost:8000/api/eval/token \
     -H "Content-Type: application/json" \
     -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
   ```
3. Connect any Streamable HTTP MCP client to `http://localhost:8000/mcp` with header `Authorization: Bearer <token>`.

## MCP Inspector
- Transport: **Streamable HTTP**
- URL: `http://localhost:8000/mcp`
- Custom Header: `Authorization: Bearer <token>`
- Note: Interactive MCP Inspector UI was not launched in this automated headless session; protocol compatibility was verified end-to-end over real HTTP using the official `mcp==2.4.1` Python SDK `streamable_http_client` + `ClientSession`.

## External Clients (Claude, ChatGPT, Cursor)
- Clients that support Streamable HTTP with static `Authorization: Bearer <token>` headers (such as Cursor / MCP Inspector) can connect directly to `/mcp` using a Twiggy MCP bearer token (`POST /api/auth/mcp-tokens` or `POST /api/eval/token`).
- Clients that mandate full OAuth 2.1 dynamic registration / authorization code flow require a future OAuth linking extension.
