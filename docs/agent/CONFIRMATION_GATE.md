# Deterministic Checkout Confirmation Gate

- When `preview_order` succeeds, `AgentToolExecutor` extracts `confirmation_id` into `ConfirmationSecretStore` (server-side TTL memory, never persisted in `conversation_messages`, `state_metadata`, or SSE streams) and transitions the conversation to `AWAITING_CONFIRMATION`, ending the turn immediately.
- Any `place_order` proposed by the LLM is blocked (`TOOL_NOT_PERMITTED` / `CONFIRMATION_GATE_BLOCKED`).
- Explicit confirmation (`explicit_confirm=True` or `is_unambiguous_approval(text)`) deterministically injects the stored `confirmation_id` into `place_order` over `/mcp`.
- Mixed responses (e.g., `"Yes, but add one more item"`) are rejected by `is_unambiguous_approval` and routed back to cart editing + fresh preview.
- For high-value orders (`> INR 2000`), `SECOND_APPROVAL_REQUIRED` transitions to `AWAITING_SECOND_APPROVAL`; registered web customers are directed to `/checkout/approvals/{challenge_id}` (`supabase_jwt` required), while MCP/eval sessions require a second explicit confirmation.
- Native Genie high-value approvals use the existing authenticated challenge review/approve/decline endpoints. On a subsequent explicit confirmation, the agent service verifies the challenge is approved, unexpired, owned by the caller, and matches its server-held second confirmation before allowing MCP placement. The browser never receives that confirmation credential from Genie.
- If the server-held confirmation is lost or expires, the pending conversation is reset to cart editing with recovery guidance. Check order history and cart before requesting a fresh preview; do not automatically retry placement. This in-memory design requires a new preview after a process restart or a request reaches another worker without the secret.
