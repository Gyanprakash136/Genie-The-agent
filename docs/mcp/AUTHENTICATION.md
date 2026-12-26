# MCP Authentication & Authorization

## Bearer Token Flow
- Every request to `/mcp` is gated by `MCPBearerAuthMiddleware` (`app/mcp/authentication.py`).
- Accepted tokens: `twg_mcp_...` (`TokenType.MCP_BEARER`) and `twg_eval_...` (`TokenType.EVAL_BEARER`).
- Evaluation tokens are issued via `POST /api/eval/token` with `diet`, `allergens`, `city`, and `budget`.
- Validation checks SHA-256 `token_digest`, token type, `expires_at`, `revoked_at`, and `AccountStatus.ACTIVE`, resolving an immutable `AuthPrincipal` bound to a request-scoped `ContextVar`.
- Missing, invalid, expired, or revoked tokens are rejected with `401 Unauthorized` (`WWW-Authenticate: Bearer`).
- No fictional OAuth discovery endpoints are advertised; full OAuth account linking for external clients requiring OAuth remains a separate future extension.
