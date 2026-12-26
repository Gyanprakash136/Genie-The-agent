"""Provider-independent asynchronous LLM adapter protocol."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from app.infrastructure.llm.schemas import (
    LLMMessage,
    LLMOptions,
    LLMResponse,
    LLMStreamDelta,
    LLMToolDefinition,
)


class LLMProvider(Protocol):
    """Abstract async interface for tool-calling LLM inference providers."""

    provider_name: str

    async def generate(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        options: LLMOptions,
    ) -> LLMResponse: ...

    def stream(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        options: LLMOptions,
    ) -> AsyncIterator[LLMStreamDelta]: ...
