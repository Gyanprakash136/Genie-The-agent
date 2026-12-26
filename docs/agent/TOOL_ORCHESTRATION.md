# Tool Orchestration & Loop Bounds

- **Bounds (`Settings`):** `LLM_MAX_REQUESTS_PER_TURN=6`, `AGENT_MAX_TOOL_CALLS_PER_TURN=10`, `AGENT_MAX_TURN_DURATION_SECONDS=90`, `LLM_MAX_OUTPUT_TOKENS=512`.
- **State-Aware Allowlist (`app/agent/tool_registry.py`):** Only the 11 approved MCP tools are registered; `place_order` is never exposed to the LLM during unconfirmed turns.
- **Loop Prevention (`app/agent/tool_executor.py`):** Repeated identical failing tool calls in the same turn are blocked with `REPEATED_TOOL_FAILURE`.
- **Credential Propagation:** Registered web users (`supabase_jwt`) receive a short-lived user-scoped `MCP_BEARER` token (`1h` TTL) per turn; evaluation/MCP users reuse their existing bearer token without creating extra accounts.
