# LLM Provider Integration

- **Configured Provider:** `LLM_PROVIDER=groq`, `LLM_MODEL=openai/gpt-oss-20b` (`app/core/config.py`, `.env.example`).
- **Adapter:** `GroqProvider` (`app/infrastructure/llm/groq_provider.py`) implements `generate()` and `stream()` over Groq's OpenAI-compatible Chat Completions endpoint using `httpx.AsyncClient` with bounded timeouts, bounded transient retries (`429` / `5xx`), and streamed tool-call fragment assembly.
- **Live Provider Status:** `GROQ_API_KEY` is currently **NOT CONFIGURED** in this environment; provider serialization, streaming tool-call assembly, and rate-limit handling were verified with `httpx.MockTransport` unit tests, and end-to-end orchestration was verified with `ScriptedLLMProvider` against real `/mcp` and PostgreSQL. Live GroqCloud smoke testing will run once `GROQ_API_KEY` is supplied.

## Numes environment aliases

`LUME_API_KEY` is accepted as an alias for `NUMES_API_KEY`; if both are set to different values the application rejects the configuration without exposing either key. When `LLM_PROVIDER=numes`, `LUME_LLM_MODEL` takes precedence over generic `LLM_MODEL`. The Numes adapter continues to allow only `deepseek/deepseek-v4.1-flash:free` with zero-price routing ceilings. See [live verification](../evals/PROVIDER_COMPARISON.md#live-verification-update--2026-12-26) for capability and quota results.
