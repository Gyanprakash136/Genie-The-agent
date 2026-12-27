"""Factory for creating the configured LLMProvider instance."""

from __future__ import annotations

import httpx
import structlog

from app.core.config import Settings
from app.infrastructure.llm.base import LLMProvider
from app.infrastructure.llm.compatible_provider import CompatibleProvider
from app.infrastructure.llm.failover_provider import (
    FailoverLLMProvider,
    get_shared_breaker_state,
)
from app.infrastructure.llm.groq_provider import GroqProvider
from app.infrastructure.llm.schemas import LLMConfigurationError

logger = structlog.get_logger(__name__)


def _create_single_provider(
    provider_name: str,
    settings: Settings,
    *,
    http_client: httpx.AsyncClient,
) -> LLMProvider:
    provider = provider_name.strip().lower()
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


def create_llm_provider(
    settings: Settings,
    *,
    http_client: httpx.AsyncClient,
) -> LLMProvider:
    """Instantiate the configured LLM provider (with optional failover) without exposing secrets."""
    primary_name = (settings.llm_provider or "groq").strip().lower()
    primary = _create_single_provider(primary_name, settings, http_client=http_client)

    if not settings.llm_failover_enabled or not settings.llm_fallback_provider:
        return primary

    fallback_name = settings.llm_fallback_provider.strip().lower()
    if fallback_name == primary_name:
        return primary

    try:
        fallback = _create_single_provider(fallback_name, settings, http_client=http_client)
    except LLMConfigurationError as exc:
        logger.warning(
            "llm_fallback_not_configured",
            primary_provider=primary_name,
            fallback_provider=fallback_name,
            reason=str(exc),
        )
        return primary

    breaker = get_shared_breaker_state(primary_name, fallback_name)
    return FailoverLLMProvider(
        primary=primary,
        fallback=fallback,
        fallback_model=settings.llm_fallback_model,
        failure_threshold=settings.llm_circuit_breaker_failure_threshold,
        cooldown_seconds=settings.llm_circuit_breaker_cooldown_seconds,
        breaker_state=breaker,
    )
