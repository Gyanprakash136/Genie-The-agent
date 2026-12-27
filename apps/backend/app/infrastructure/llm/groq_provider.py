"""GroqCloud OpenAI-compatible tool-calling and streaming provider."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx
import structlog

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
    LLMToolCall,
    LLMToolDefinition,
    LLMUsage,
)

logger = structlog.get_logger(__name__)

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"


def _serialize_messages(messages: list[LLMMessage]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for msg in messages:
        entry: dict[str, Any] = {"role": msg.role}
        if msg.content is not None:
            entry["content"] = msg.content
        if msg.tool_calls:
            entry["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": tc.arguments_json},
                    **({"extra_content": tc.provider_metadata} if tc.provider_metadata else {}),
                }
                for tc in msg.tool_calls
            ]
        if msg.tool_call_id is not None:
            entry["tool_call_id"] = msg.tool_call_id
        if msg.name is not None:
            entry["name"] = msg.name
        out.append(entry)
    return out


def _serialize_tools(tools: list[LLMToolDefinition]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }
        for tool in tools
    ]


def _parse_tool_call(raw_tc: dict[str, Any]) -> LLMToolCall:
    fn = raw_tc.get("function") or {}
    args_json = str(fn.get("arguments") or "{}")
    parsed: dict[str, Any] | None = None
    try:
        loaded = json.loads(args_json)
        if isinstance(loaded, dict):
            parsed = loaded
    except json.JSONDecodeError:
        parsed = None
    return LLMToolCall(
        id=str(raw_tc.get("id") or ""),
        name=str(fn.get("name") or ""),
        arguments_json=args_json,
        parsed_arguments=parsed,
        provider_metadata=raw_tc.get("extra_content")
        if isinstance(raw_tc.get("extra_content"), dict)
        else None,
    )


class GroqProvider:
    """Async GroqCloud inference adapter using OpenAI-compatible Chat Completions."""

    provider_name = "groq"

    def __init__(
        self,
        *,
        api_key: str,
        http_client: httpx.AsyncClient,
        base_url: str = GROQ_CHAT_COMPLETIONS_URL,
        max_retries: int = 2,
    ) -> None:
        if not api_key:
            raise LLMConfigurationError("GROQ_API_KEY is required for GroqProvider.")
        self._api_key = api_key
        self._http_client = http_client
        self._base_url = base_url
        self._max_retries = max_retries

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    def _build_body(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        options: LLMOptions,
        stream: bool,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": options.model,
            "messages": _serialize_messages(messages),
            "max_tokens": options.max_output_tokens,
            "temperature": options.temperature,
            "stream": stream,
        }
        if tools:
            body["tools"] = _serialize_tools(tools)
            body["tool_choice"] = "auto"
        return body

    async def generate(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        options: LLMOptions,
    ) -> LLMResponse:
        body = self._build_body(messages=messages, tools=tools, options=options, stream=False)
        started = time.perf_counter()

        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                resp = await self._http_client.post(
                    self._base_url,
                    headers=self._headers(),
                    json=body,
                    timeout=options.timeout_seconds,
                )
            except httpx.TimeoutException as exc:
                last_exc = exc
                if attempt < self._max_retries:
                    await asyncio.sleep(0.5)
                    continue
                raise LLMTimeoutError() from exc
            except httpx.HTTPError as exc:
                raise LLMProviderError(
                    f"Unable to reach {self.provider_name} inference endpoint."
                ) from exc

            if resp.status_code == 429:
                try:
                    retry_after = min(max(float(resp.headers.get("retry-after", "2")), 1.0), 30.0)
                except ValueError:
                    retry_after = 2.0
                if attempt < self._max_retries:
                    await asyncio.sleep(retry_after)
                    continue
                raise LLMRateLimitError(http_status=429, retry_after_seconds=retry_after)
            if resp.status_code >= 500:
                if attempt < self._max_retries:
                    await asyncio.sleep(0.5)
                    continue
                raise LLMProviderError(
                    f"{self.provider_name} inference service returned a server error.",
                    http_status=resp.status_code,
                    retryable=True,
                )
            if resp.status_code >= 400:
                raise LLMClientRequestError(
                    f"{self.provider_name} inference rejected the request ({resp.status_code}).",
                    http_status=resp.status_code,
                    retryable=False,
                )

            try:
                data = resp.json()
            except ValueError as exc:
                raise LLMProviderError("Inference endpoint returned invalid JSON.") from exc
            choice = (data.get("choices") or [{}])[0]
            msg = choice.get("message") or {}
            raw_tcs = msg.get("tool_calls") or []
            usage_raw = data.get("usage") or {}
            duration_ms = int((time.perf_counter() - started) * 1000)
            return LLMResponse(
                text=str(msg.get("content") or ""),
                tool_calls=[_parse_tool_call(tc) for tc in raw_tcs],
                finish_reason=str(choice.get("finish_reason") or "stop"),
                usage=LLMUsage(
                    input_tokens=usage_raw.get("prompt_tokens"),
                    output_tokens=usage_raw.get("completion_tokens"),
                    total_tokens=usage_raw.get("total_tokens"),
                    cost_type="unknown",
                ),
                provider=self.provider_name,
                model=options.model,
                duration_ms=duration_ms,
            )

        raise LLMTimeoutError() from last_exc

    async def stream(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        options: LLMOptions,
    ) -> AsyncIterator[LLMStreamDelta]:
        body = self._build_body(messages=messages, tools=tools, options=options, stream=True)
        tool_buffers: dict[int, dict[str, str]] = {}
        tool_metadata: dict[int, dict[str, Any]] = {}

        try:
            async with self._http_client.stream(
                "POST",
                self._base_url,
                headers=self._headers(),
                json=body,
                timeout=options.timeout_seconds,
            ) as resp:
                if resp.status_code == 429:
                    try:
                        retry_after = min(
                            max(float(resp.headers.get("retry-after", "2")), 1.0), 30.0
                        )
                    except ValueError:
                        retry_after = None
                    raise LLMRateLimitError(http_status=429, retry_after_seconds=retry_after)
                if resp.status_code >= 500:
                    raise LLMProviderError(
                        f"{self.provider_name} streaming request failed ({resp.status_code}).",
                        http_status=resp.status_code,
                        retryable=True,
                    )
                if resp.status_code >= 400:
                    raise LLMClientRequestError(
                        f"{self.provider_name} streaming request failed ({resp.status_code}).",
                        http_status=resp.status_code,
                        retryable=False,
                    )

                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data: "):
                        continue
                    raw_data = line[6:].strip()
                    if raw_data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(raw_data)
                    except json.JSONDecodeError as exc:
                        raise LLMProviderError("Inference stream returned invalid JSON.") from exc
                    if "error" in chunk:
                        raise LLMProviderError("Inference stream reported a provider error.")
                    choice = (chunk.get("choices") or [{}])[0]
                    delta = choice.get("delta") or {}
                    finish = choice.get("finish_reason")
                    usage_raw = chunk.get("usage")

                    for tc_delta in delta.get("tool_calls") or []:
                        idx = int(tc_delta.get("index", 0))
                        if isinstance(tc_delta.get("extra_content"), dict):
                            tool_metadata[idx] = tc_delta["extra_content"]
                        buf = tool_buffers.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                        if tc_delta.get("id"):
                            buf["id"] = str(tc_delta["id"])
                        fn = tc_delta.get("function") or {}
                        if fn.get("name"):
                            buf["name"] += str(fn["name"])
                        if fn.get("arguments"):
                            buf["arguments"] += str(fn["arguments"])

                    text_delta = str(delta.get("content") or "")
                    assembled_calls: list[LLMToolCall] = []
                    if finish in ("tool_calls", "stop") and tool_buffers:
                        for idx in sorted(tool_buffers):
                            buf = tool_buffers[idx]
                            assembled_calls.append(
                                _parse_tool_call(
                                    {
                                        "id": buf["id"],
                                        "function": {
                                            "name": buf["name"],
                                            "arguments": buf["arguments"],
                                        },
                                        "extra_content": tool_metadata.get(idx),
                                    }
                                )
                            )
                        tool_buffers.clear()
                        tool_metadata.clear()

                    usage = (
                        LLMUsage(
                            input_tokens=usage_raw.get("prompt_tokens"),
                            output_tokens=usage_raw.get("completion_tokens"),
                            total_tokens=usage_raw.get("total_tokens"),
                            cost_type="unknown",
                        )
                        if isinstance(usage_raw, dict)
                        else None
                    )
                    if text_delta or assembled_calls or finish or usage:
                        yield LLMStreamDelta(
                            text_delta=text_delta,
                            tool_calls=assembled_calls,
                            finish_reason=finish,
                            usage=usage,
                        )
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError() from exc
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"{self.provider_name} streaming connection error.") from exc
