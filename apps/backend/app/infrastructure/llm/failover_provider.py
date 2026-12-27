"""Optional, bounded LLM provider failover with circuit breaker and message normalization."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, replace

import structlog

from app.infrastructure.llm.base import LLMProvider
from app.infrastructure.llm.schemas import (
    LLMClientRequestError,
    LLMConfigurationError,
    LLMMessage,
    LLMOptions,
    LLMProviderError,
    LLMRateLimitError,
    LLMResponse,
    LLMStreamDelta,
    LLMTimeoutError,
    LLMToolDefinition,
)

logger = structlog.get_logger(__name__)


@dataclass
class CircuitBreakerState:
    """Tracks consecutive eligible primary failures and cooldown state."""

    consecutive_failures: int = 0
    cooldown_until: float | None = None
    last_failure_reason: str | None = None


_SHARED_BREAKER_STATES: dict[tuple[str, str], CircuitBreakerState] = {}


def get_shared_breaker_state(primary: str, fallback: str) -> CircuitBreakerState:
    """Return process-local circuit breaker state for a primary/fallback pair."""
    key = (primary, fallback)
    if key not in _SHARED_BREAKER_STATES:
        _SHARED_BREAKER_STATES[key] = CircuitBreakerState()
    return _SHARED_BREAKER_STATES[key]


def reset_shared_breaker_states() -> None:
    """Clear all shared circuit breaker states (intended for tests)."""
    _SHARED_BREAKER_STATES.clear()


def classify_failover_reason(exc: Exception) -> str | None:
    """Classify whether an exception is eligible for provider failover.

    Never fails over on HTTP 400/422, configuration errors, or commerce/policy rejections.
    """
    if isinstance(exc, (LLMClientRequestError, LLMConfigurationError)):
        return None
    if isinstance(exc, LLMRateLimitError):
        return "rate_limit"
    if isinstance(exc, LLMTimeoutError):
        return "timeout"
    if isinstance(exc, LLMProviderError):
        if not exc.retryable or exc.http_status in (400, 401, 403, 404, 422):
            return None
        return "provider_outage"
    return None


def normalize_messages_for_provider(messages: list[LLMMessage]) -> list[LLMMessage]:
    """Strip provider-specific metadata (e.g. thought signatures) for cross-provider safety."""
    normalized: list[LLMMessage] = []
    for msg in messages:
        if msg.tool_calls:
            clean_calls = [replace(tc, provider_metadata=None) for tc in msg.tool_calls]
            normalized.append(replace(msg, tool_calls=clean_calls))
        else:
            normalized.append(msg)
    return normalized


class FailoverLLMProvider:
    """Wraps a primary LLMProvider with single-shot fallback and bounded cooldown."""

    def __init__(
        self,
        *,
        primary: LLMProvider,
        fallback: LLMProvider | None,
        fallback_model: str | None = None,
        failure_threshold: int = 2,
        cooldown_seconds: float = 60.0,
        breaker_state: CircuitBreakerState | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._fallback_model = fallback_model
        self._failure_threshold = max(1, failure_threshold)
        self._cooldown_seconds = max(1.0, cooldown_seconds)
        self._breaker = breaker_state or CircuitBreakerState()
        self._clock = clock
        self.provider_name = primary.provider_name

    def _is_circuit_open(self) -> bool:
        if self._breaker.cooldown_until is None:
            return False
        if self._clock() < self._breaker.cooldown_until:
            return True
        # Cooldown elapsed: allow a half-open probe on primary.
        self._breaker.cooldown_until = None
        return False

    def _record_primary_success(self) -> None:
        self._breaker.consecutive_failures = 0
        self._breaker.cooldown_until = None
        self._breaker.last_failure_reason = None

    def _record_primary_failure(self, reason: str, exc: Exception) -> bool:
        self._breaker.consecutive_failures += 1
        self._breaker.last_failure_reason = reason
        tripped = self._breaker.consecutive_failures >= self._failure_threshold
        if tripped:
            retry_after = getattr(exc, "retry_after_seconds", None)
            cooldown = min(
                max(self._cooldown_seconds, float(retry_after or 0.0)),
                600.0,
            )
            self._breaker.cooldown_until = self._clock() + cooldown
        return tripped

    def _fallback_options(self, options: LLMOptions) -> LLMOptions:
        if self._fallback_model:
            return replace(options, model=self._fallback_model)
        return options

    async def generate(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        options: LLMOptions,
    ) -> LLMResponse:
        if self._is_circuit_open() and self._fallback is not None:
            reason = self._breaker.last_failure_reason or "circuit_open"
            logger.info(
                "llm_failover_circuit_open",
                primary_provider=self._primary.provider_name,
                fallback_provider=self._fallback.provider_name,
                failure_reason=reason,
            )
            resp = await self._invoke_fallback_once(
                messages=messages, tools=tools, options=options, reason=reason
            )
            return resp

        try:
            resp = await self._primary.generate(
                messages=messages,
                tools=tools,
                options=options,
            )
        except Exception as exc:
            classified = classify_failover_reason(exc)
            if classified is None or self._fallback is None:
                raise
            tripped = self._record_primary_failure(classified, exc)
            logger.warning(
                "llm_primary_failed_falling_back",
                primary_provider=self._primary.provider_name,
                fallback_provider=self._fallback.provider_name,
                failure_reason=classified,
                consecutive_failures=self._breaker.consecutive_failures,
                circuit_open=tripped,
            )
            return await self._invoke_fallback_once(
                messages=messages,
                tools=tools,
                options=options,
                reason=classified,
                primary_exc=exc,
            )

        self._record_primary_success()
        return resp

    async def _invoke_fallback_once(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        options: LLMOptions,
        reason: str,
        primary_exc: Exception | None = None,
    ) -> LLMResponse:
        if self._fallback is None:
            raise LLMProviderError("No fallback inference provider is configured.")
        clean_messages = normalize_messages_for_provider(messages)
        fb_options = self._fallback_options(options)
        try:
            resp = await self._fallback.generate(
                messages=clean_messages,
                tools=tools,
                options=fb_options,
            )
        except Exception as fb_exc:
            logger.error(
                "llm_fallback_failed",
                primary_provider=self._primary.provider_name,
                fallback_provider=self._fallback.provider_name,
                failure_reason=reason,
                fallback_error=type(fb_exc).__name__,
            )
            raise LLMProviderError(
                f"Both primary ({self._primary.provider_name}) and fallback "
                f"({self._fallback.provider_name}) inference providers are currently unavailable."
            ) from (fb_exc or primary_exc)

        return replace(resp, failover_used=True, failover_reason=reason)

    async def stream(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        options: LLMOptions,
    ) -> AsyncIterator[LLMStreamDelta]:
        if self._is_circuit_open() and self._fallback is not None:
            clean_messages = normalize_messages_for_provider(messages)
            async for chunk in self._fallback.stream(
                messages=clean_messages, tools=tools, options=self._fallback_options(options)
            ):
                yield chunk
            return

        emitted_partial = False
        try:
            async for chunk in self._primary.stream(
                messages=messages,
                tools=tools,
                options=options,
            ):
                if chunk.text_delta or chunk.tool_calls:
                    emitted_partial = True
                yield chunk
            self._record_primary_success()
            return
        except Exception as exc:
            reason = classify_failover_reason(exc)
            if emitted_partial or reason is None or self._fallback is None:
                raise
            self._record_primary_failure(reason, exc)
            logger.warning(
                "llm_stream_primary_failed_falling_back",
                primary_provider=self._primary.provider_name,
                fallback_provider=self._fallback.provider_name,
                failure_reason=reason,
            )

        clean_messages = normalize_messages_for_provider(messages)
        try:
            async for chunk in self._fallback.stream(
                messages=clean_messages,
                tools=tools,
                options=self._fallback_options(options),
            ):
                yield chunk
        except Exception as fb_exc:
            raise LLMProviderError(
                f"Both primary ({self._primary.provider_name}) and fallback "
                f"({self._fallback.provider_name}) streaming providers are currently unavailable."
            ) from fb_exc
