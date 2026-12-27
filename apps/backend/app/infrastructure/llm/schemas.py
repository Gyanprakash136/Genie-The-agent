"""Normalized typed schemas and exceptions for the provider-independent LLM layer."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal

from fastapi import status

from app.core.exceptions import AppError


class LLMProviderError(AppError):
    status_code = status.HTTP_502_BAD_GATEWAY
    error_code = "LLM_PROVIDER_ERROR"
    default_message = "The AI inference provider encountered an error."
    retryable = True

    def __init__(
        self,
        message: str | None = None,
        *,
        http_status: int | None = None,
        retry_after_seconds: float | None = None,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.http_status = http_status
        self.retry_after_seconds = retry_after_seconds
        if retryable is not None:
            self.retryable = retryable


class LLMClientRequestError(LLMProviderError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "LLM_CLIENT_ERROR"
    default_message = "The AI inference request was rejected by the provider."
    retryable = False


class LLMRateLimitError(LLMProviderError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    error_code = "LLM_RATE_LIMITED"
    default_message = "The AI inference provider rate limit was reached; please retry shortly."
    retryable = True


class LLMTimeoutError(LLMProviderError):
    status_code = status.HTTP_504_GATEWAY_TIMEOUT
    error_code = "LLM_TIMEOUT"
    default_message = "The AI inference request timed out."
    retryable = True


class LLMConfigurationError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "LLM_NOT_CONFIGURED"
    default_message = "No LLM provider credentials are configured."
    retryable = False


@dataclass(frozen=True, slots=True)
class LLMToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True, slots=True)
class LLMToolCall:
    id: str
    name: str
    arguments_json: str
    parsed_arguments: dict[str, Any] | None = None
    provider_metadata: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class LLMMessage:
    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = None
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    name: str | None = None


@dataclass(frozen=True, slots=True)
class LLMOptions:
    model: str
    max_output_tokens: int = 512
    temperature: float = 0.1
    timeout_seconds: float = 30.0


@dataclass(frozen=True, slots=True)
class LLMUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cost_paise_exact: Decimal | None = None
    cost_type: Literal["free_tier", "estimated", "unknown"] = "unknown"


@dataclass(frozen=True, slots=True)
class LLMResponse:
    text: str
    tool_calls: list[LLMToolCall]
    finish_reason: str
    usage: LLMUsage
    provider: str
    model: str
    duration_ms: int
    failover_used: bool = False
    failover_reason: str | None = None


@dataclass(frozen=True, slots=True)
class LLMStreamDelta:
    text_delta: str = ""
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    finish_reason: str | None = None
    usage: LLMUsage | None = None
