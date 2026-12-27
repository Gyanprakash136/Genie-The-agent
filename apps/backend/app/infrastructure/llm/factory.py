"""Factory for creating the configured LLMProvider instance."""

from __future__ import annotations

import httpx

from app.core.config import Settings
from app.infrastructure.llm.base import LLMProvider
from app.infrastructure.llm.compatible_provider import CompatibleProvider
from app.infrastructure.llm.groq_provider import GroqProvider
from app.infrastructure.llm.schemas import LLMConfigurationError


def create_llm_provider(
    settings: Settings,
    *,
    http_client: httpx.AsyncClient,
) -> LLMProvider:
    """Instantiate the configured LLM provider without exposing raw credentials."""
    provider = (settings.llm_provider or "groq").strip().lower()
    if provider == "groq":
        if settings.groq_api_key is None:
            raise LLMConfigurationError("GROQ_API_KEY is not configured.")
        return GroqProvider(
            api_key=settings.groq_api_key.get_secret_value(),
            http_client=http_client,
        )
    if provider in ("gemini", "numes", "nvidia"):
        if provider == "gemini" and not settings.gemini_free_tier_confirmed:
            raise LLMConfigurationError(
                "Verify the Gemini project and model are free tier before enabling Gemini."
            )
        if provider == "nvidia" and not settings.nvidia_free_tier_confirmed:
            raise LLMConfigurationError(
                "Verify NVIDIA account inference is free before enabling NVIDIA."
            )
        key = {
            "gemini": settings.gemini_api_key,
            "numes": settings.numes_api_key or settings.lume_api_key,
            "nvidia": settings.nvidia_api_key,
        }[provider]
        if key is None:
            raise LLMConfigurationError(f"{provider.upper()}_API_KEY is not configured.")
        return CompatibleProvider(
            provider=provider, api_key=key.get_secret_value(), http_client=http_client
        )
    raise LLMConfigurationError(f"Unsupported LLM provider: {provider}")
