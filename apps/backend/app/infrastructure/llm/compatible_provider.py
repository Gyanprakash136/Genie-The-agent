"""Provider-specific OpenAI-compatible endpoints using the shared async transport."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any

import httpx

from app.infrastructure.llm.groq_provider import GroqProvider
from app.infrastructure.llm.schemas import (
    LLMConfigurationError,
    LLMMessage,
    LLMOptions,
    LLMResponse,
    LLMStreamDelta,
    LLMToolDefinition,
)

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
NUMES_URL = "https://api.numes.ai/api/v1/chat/completions"
NUMES_FREE_MODEL = "deepseek/deepseek-v4.1-flash:free"


class CompatibleProvider(GroqProvider):
    """Reuse bounded OpenAI-compatible transport; cost is unknown without billing evidence."""

    def __init__(self, *, provider: str, api_key: str, http_client: httpx.AsyncClient) -> None:
        if provider not in ("gemini", "numes") or not api_key:
            raise LLMConfigurationError("A valid provider and API key are required.")
        self.provider_name = provider
        super().__init__(
            api_key=api_key,
            http_client=http_client,
            base_url=GEMINI_URL if provider == "gemini" else NUMES_URL,
        )

    def _validate_model(self, model: str) -> None:
        if self.provider_name == "numes" and model != NUMES_FREE_MODEL:
            raise LLMConfigurationError("Numes is restricted to the configured free model.")
        if self.provider_name == "gemini" and not model.startswith("gemini-"):
            raise LLMConfigurationError("Configure an eligible Gemini model explicitly.")

    def _build_body(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        options: LLMOptions,
        stream: bool,
    ) -> dict[str, Any]:
        body = super()._build_body(messages=messages, tools=tools, options=options, stream=stream)
        if self.provider_name == "numes":
            body["provider"] = {
                "max_price": {"prompt": 0, "completion": 0},
                "require_parameters": bool(tools),
            }
        return body

    async def generate(
        self, *, messages: list[LLMMessage], tools: list[LLMToolDefinition], options: LLMOptions
    ) -> LLMResponse:
        self._validate_model(options.model)
        result = await super().generate(messages=messages, tools=tools, options=options)
        return replace(result, usage=replace(result.usage, cost_type="unknown"))

    async def stream(
        self, *, messages: list[LLMMessage], tools: list[LLMToolDefinition], options: LLMOptions
    ) -> AsyncIterator[LLMStreamDelta]:
        self._validate_model(options.model)
        async for chunk in super().stream(messages=messages, tools=tools, options=options):
            yield replace(
                chunk, usage=replace(chunk.usage, cost_type="unknown") if chunk.usage else None
            )
