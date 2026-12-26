# Twiggy Genie — Token Lifecycle

## 1. Generation & Storage
- Opaque tokens use `secrets.token_urlsafe(32)` (256 bits of CSPRNG entropy) with prefixes `twg_mcp_` or `twg_eval_`.
- Only `hashlib.sha256(token).hexdigest()` is stored in `twiggy.access_tokens.token_digest`.
- Raw tokens are returned **once** at issuance with `Cache-Control: no-store` and are never logged or stored.

## 2. Lifetimes & Validation
- **Evaluation tokens:** 24 hours (`EVAL_TOKEN_TTL_HOURS=24`).
- **Registered MCP tokens:** 7 days (`MCP_TOKEN_TTL_DAYS=7`).
- Every authenticated request checks PostgreSQL directly for: digest match, `token_type` eligibility, `revoked_at IS NULL`, `expires_at > now()`, `users.account_status == 'active'`, and required scope.

## 3. Revocation
- `DELETE /api/auth/mcp-tokens/{token_id}` sets `revoked_at = now()` and records an `mcp_token_revoked` audit log atomically.
- Because token verification queries PostgreSQL directly without caching positive decisions, revocation takes effect immediately on the next request.
