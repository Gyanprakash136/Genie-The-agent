# Genie Agent Architecture

Genie (`app/agent/`) is a bounded, hybrid LLM + deterministic state-machine orchestrator that communicates with Twiggy's commerce backend exclusively through the Streamable HTTP `/mcp` server (`GenieMCPClient`).

- **LLM Adapter (`app/infrastructure/llm/`):** Provider-independent `LLMProvider` protocol with `GroqProvider` (`openai/gpt-oss-20b` default).
- **MCP Integration (`app/infrastructure/mcp/client.py`, `app/agent/tool_registry.py`):** Discovers the 11 approved tools from `/mcp`, caches schemas with bounded TTL, and enforces state-aware tool selection.
- **Deterministic Confirmation Gate (`app/agent/confirmation_gate.py`):** Blocks premature `place_order` calls, keeps raw confirmation credentials out of LLM context and DB messages, and handles explicit approvals/declines deterministically without unnecessary LLM calls.
- **Durable Persistence (`app/agent/service.py`):** Stores `Conversation`, `ConversationMessage`, `ToolExecutionLog`, and `InferenceUsage` in PostgreSQL without holding DB transactions open during LLM inference or MCP calls.
