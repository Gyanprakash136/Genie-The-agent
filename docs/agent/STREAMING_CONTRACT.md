# Streaming Chat API Contract

## Endpoints
- `POST /api/chat/conversations` (`201 Created`)
- `GET /api/chat/conversations`
- `GET /api/chat/conversations/{conversation_id}`
- `POST /api/chat/conversations/{conversation_id}/messages` (`text/event-stream`)

## SSE Event Types
`turn_started`, `usage_updated`, `tool_call_started`, `tool_call_completed`, `tool_call_failed`, `recommendations_updated`, `cart_updated`, `checkout_preview`, `approval_required`, `order_placed`, `assistant_text_delta`, `turn_completed`, `turn_failed`.

All payloads pass through `sanitize_for_llm_and_logs` so raw `confirmation_id`, `second_confirmation_id`, and bearer tokens are never streamed.

`approval_required` includes the non-secret challenge identifier and total for authenticated review. A successful authenticated approval is followed by a new explicit chat confirmation; `order_placed` is emitted only after the backend returns a successful placement. Declining through the authenticated challenge endpoint followed by a decline turn resets conversation state. No raw confirmation credential is streamed.
