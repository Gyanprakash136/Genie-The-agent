# Conversation State Machine & Persistence

- **States (`AgentState`):** `IDLE`, `UNDERSTANDING`, `AWAITING_CLARIFICATION`, `SEARCHING`, `RECOMMENDING`, `CART_EDITING`, `AWAITING_CONFIRMATION`, `AWAITING_SECOND_APPROVAL`, `ORDER_PLACED`, `TRACKING`, `ERROR`.
- **Schema (`0015_conversation_agent_state`):** `twiggy.conversations` stores `agent_state`, `state_metadata` (non-secret JSONB), and `turn_version` for optimistic concurrency.
- **Transaction Separation:** `AgentConversationService.stream_turn` commits the user message in a short DB session, closes it before calling the LLM or `/mcp`, and persists the assistant reply, updated state, and `InferenceUsage` in a second short session in `finally`.

## Unverifiable sesame requests — checkpoint 2026-12-26

The current catalogue has no authoritative sesame/til allergen data. Genie now declines to verify explicit sesame-free or til-free requests and retains a conversation-scoped `unverifiable_sesame` marker to block later Genie tool execution and approval in that conversation. This is a conservative interim safeguard, not a server-wide food-safety guarantee: it is not a canonical backend order constraint, can be lost across a new conversation or interrupted persistence, does not revoke an already issued backend confirmation, and cannot prevent an external client that does not transmit the restriction from ordering. Do not treat it as complete sesame support.
