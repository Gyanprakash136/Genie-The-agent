# Twiggy Genie — Authentication Architecture

## 1. Credential Flows
1. **Registered Customer Web Auth (`supabase_jwt`):**
   - Frontend uses `@supabase/supabase-js` (`VITE_SUPABASE_URL` + `VITE_SUPABASE_PUBLISHABLE_KEY`).
   - Backend verifies JWTs via `SupabaseJWTVerifier` against `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` (`ES256`/`RS256`, bounded JWKS cache + rotation refresh, optional legacy `HS256` if `SUPABASE_JWT_SECRET` is configured).
   - Claims validated: `exp`, `nbf`, `iss`, `aud="authenticated"`, UUID `sub`, and rejection of `anon`/`service_role` API keys.
   - Verified `sub` is synchronized atomically via `INSERT ... ON CONFLICT (supabase_user_id) DO NOTHING` into `twiggy.users` with `role='CUSTOMER'`.
2. **Registered Customer MCP Auth (`mcp_bearer`):**
   - Registered web customers issue scoped, revocable opaque tokens (`twg_mcp_...`, 256-bit CSPRNG) via `POST /api/auth/mcp-tokens`.
   - Only SHA-256 digests (`token_digest`) are persisted in `twiggy.access_tokens`.
3. **Evaluation Auth (`eval_bearer`):**
   - `POST /api/eval/token` atomically provisions an isolated evaluation user, dietary profile, and `twg_eval_...` bearer token.

## 2. Principal Resolution
All flows resolve into an immutable `AuthPrincipal` (`user_id`, `supabase_user_id`, `account_type`, `account_status`, `role`, `credential_type`, `scopes`, `token_id`) derived strictly from verified database state—never from client-supplied IDs or LLM arguments.

## 3. Rate Limiting
`POST /api/eval/token` and `POST /api/auth/mcp-tokens` are protected by an atomic Redis Lua token bucket (`RateLimiter`), with a bounded per-process in-memory fallback when Redis is unavailable. Client IP extraction ignores `X-Forwarded-For` unless `request.client.host` is in `TRUSTED_PROXY_IPS`.

## 4. Future OAuth Account-Linking Extension (Phase 04+)
External MCP clients (e.g., ChatGPT/Claude) requiring OAuth 2.1 Authorization Code + PKCE will exchange consent codes for scoped `mcp_bearer` tokens bound to `AuthPrincipal`, preserving the direct bearer-token evaluator contract.
