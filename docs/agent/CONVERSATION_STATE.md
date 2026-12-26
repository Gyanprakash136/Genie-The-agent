# Conversation State Machine & Persistence

- **States (`AgentState`):** `IDLE`, `UNDERSTANDING`, `AWAITING_CLARIFICATION`, `SEARCHING`, `RECOMMENDING`, `CART_EDITING`, `AWAITING_CONFIRMATION`, `AWAITING_SECOND_APPROVAL`, `ORDER_PLACED`, `TRACKING`, `ERROR`.
- **Schema (`0015_conversation_agent_state`):** `twiggy.conversations` stores `agent_state`, `state_metadata` (non-secret JSONB), and `turn_version` for optimistic concurrency.
- **Transaction Separation:** `AgentConversationService.stream_turn` commits the user message in a short DB session, closes it before calling the LLM or `/mcp`, and persists the assistant reply, updated state, and `InferenceUsage` in a second short session in `finally`.
