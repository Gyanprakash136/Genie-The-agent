"""Provider-specific OpenAI-compatible endpoints using the shared async transport."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any

import httpx

from app.infrastructure.llm.groq_provider import GroqProvider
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

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
GEMINI_NATIVE_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
NUMES_URL = "https://api.numes.ai/api/v1/chat/completions"
NUMES_FREE_MODEL = "deepseek/deepseek-v4.1-flash:free"
NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
NVIDIA_MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
NVIDIA_MODELS = frozenset(
    {NVIDIA_MODEL, "minimaxai/minimax-m3.1-flash", "moonshotai/kimi-k3.1-pro"}
)


def _sanitize_gemini_schema(schema: Any, defs: dict[str, Any] | None = None) -> Any:
    """Inline $defs/$ref and strip JSON Schema keywords unsupported by Gemini."""
    if isinstance(schema, list):
        return [_sanitize_gemini_schema(item, defs) for item in schema]
    if not isinstance(schema, dict):
        return schema
    active_defs = (
        schema.get("$defs") if defs is None and isinstance(schema.get("$defs"), dict) else defs
    )
    if "$ref" in schema and isinstance(schema["$ref"], str) and active_defs:
        ref_name = schema["$ref"].rsplit("/", 1)[-1]
        if ref_name in active_defs:
            return _sanitize_gemini_schema(active_defs[ref_name], active_defs)
    cleaned: dict[str, Any] = {}
    for k, v in schema.items():
        if k in (
            "$defs",
            "$ref",
            "additionalProperties",
            "$schema",
            "title",
            "default",
            "exclusiveMinimum",
            "exclusiveMaximum",
        ):
            continue
        if k == "anyOf" and isinstance(v, list):
            non_null = [
                item for item in v if not (isinstance(item, dict) and item.get("type") == "null")
            ]
            if non_null:
                chosen = _sanitize_gemini_schema(non_null[0], active_defs)
                if isinstance(chosen, dict):
                    cleaned.update(chosen)
            continue
        cleaned[k] = _sanitize_gemini_schema(v, active_defs)
    return cleaned


class CompatibleProvider(GroqProvider):
    """Reuse bounded OpenAI-compatible transport; cost is unknown without billing evidence."""

    def __init__(self, *, provider: str, api_key: str, http_client: httpx.AsyncClient) -> None:
        if provider not in ("gemini", "numes", "nvidia") or not api_key:
            raise LLMConfigurationError("A valid provider and API key are required.")
        self.provider_name = provider
        self._raw_api_key = api_key
        self._http_client = http_client
        super().__init__(
            api_key=api_key,
            http_client=http_client,
            base_url={"gemini": GEMINI_URL, "numes": NUMES_URL, "nvidia": NVIDIA_URL}[provider],
        )

    def _validate_model(self, model: str) -> None:
        if self.provider_name == "numes" and model != NUMES_FREE_MODEL:
            raise LLMConfigurationError("Numes is restricted to the configured free model.")
        if self.provider_name == "gemini" and not model.startswith("gemini-"):
            raise LLMConfigurationError("Configure an eligible Gemini model explicitly.")
        if self.provider_name == "nvidia" and model not in NVIDIA_MODELS:
            raise LLMConfigurationError("Configure the approved NVIDIA model explicitly.")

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
        if self.provider_name == "nvidia" and stream:
            body["stream_options"] = {"include_usage": True}
        if self.provider_name == "nvidia" and options.model == "minimaxai/minimax-m3.1-flash":
            body["chat_template_kwargs"] = {"reasoning_effort": "low"}
        return body

    async def generate(
        self, *, messages: list[LLMMessage], tools: list[LLMToolDefinition], options: LLMOptions
    ) -> LLMResponse:
        self._validate_model(options.model)
        if self.provider_name == "gemini" and self._raw_api_key.startswith("AQ."):
            return await self._generate_gemini_native(
                messages=messages, tools=tools, options=options
            )
        result = await super().generate(messages=messages, tools=tools, options=options)
        return replace(
            result,
            usage=replace(result.usage, cost_type="unknown"),
            tool_calls=(
                [replace(call, provider_metadata=None) for call in result.tool_calls]
                if self.provider_name == "nvidia"
                else result.tool_calls
            ),
        )

    async def stream(
        self, *, messages: list[LLMMessage], tools: list[LLMToolDefinition], options: LLMOptions
    ) -> AsyncIterator[LLMStreamDelta]:
        self._validate_model(options.model)
        if self.provider_name == "gemini" and self._raw_api_key.startswith("AQ."):
            resp = await self._generate_gemini_native(
                messages=messages, tools=tools, options=options
            )
            if resp.text:
                yield LLMStreamDelta(text_delta=resp.text)
            if resp.tool_calls:
                yield LLMStreamDelta(tool_calls=resp.tool_calls)
            yield LLMStreamDelta(finish_reason=resp.finish_reason, usage=resp.usage)
            return
        async for chunk in super().stream(messages=messages, tools=tools, options=options):
            yield replace(
                chunk,
                usage=replace(chunk.usage, cost_type="unknown") if chunk.usage else None,
                tool_calls=(
                    [replace(call, provider_metadata=None) for call in chunk.tool_calls]
                    if self.provider_name == "nvidia" and chunk.tool_calls
                    else chunk.tool_calls
                ),
            )

    def _build_gemini_native_body(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        options: LLMOptions,
    ) -> dict[str, Any]:
        system_parts: list[dict[str, str]] = []
        contents: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "system":
                if msg.content:
                    system_parts.append({"text": msg.content})
                continue
            if msg.role == "user":
                contents.append({"role": "user", "parts": [{"text": msg.content or ""}]})
                continue
            if msg.role == "assistant":
                parts: list[dict[str, Any]] = []
                if msg.content:
                    parts.append({"text": msg.content})
                for tc in msg.tool_calls:
                    args = tc.parsed_arguments
                    if args is None:
                        try:
                            args = json.loads(tc.arguments_json or "{}")
                        except ValueError:
                            args = {}
                    fc_part: dict[str, Any] = {"functionCall": {"name": tc.name, "args": args}}
                    if tc.provider_metadata and "thoughtSignature" in tc.provider_metadata:
                        fc_part["thoughtSignature"] = tc.provider_metadata["thoughtSignature"]
                    parts.append(fc_part)
                if parts:
                    contents.append({"role": "model", "parts": parts})
                continue
            if msg.role == "tool":
                try:
                    resp_obj = json.loads(msg.content or "{}")
                    if not isinstance(resp_obj, dict):
                        resp_obj = {"result": resp_obj}
                except ValueError:
                    resp_obj = {"result": msg.content or ""}
                fr_part = {
                    "functionResponse": {
                        "name": msg.name or "tool",
                        "response": resp_obj,
                    }
                }
                if (
                    contents
                    and contents[-1]["role"] == "user"
                    and any("functionResponse" in p for p in contents[-1]["parts"])
                ):
                    contents[-1]["parts"].append(fr_part)
                else:
                    contents.append({"role": "user", "parts": [fr_part]})

        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"maxOutputTokens": options.max_output_tokens},
        }
        if system_parts:
            body["systemInstruction"] = {"parts": system_parts}
        if tools:
            body["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": t.name,
                            "description": t.description,
                            "parameters": _sanitize_gemini_schema(t.parameters),
                        }
                        for t in tools
                    ]
                }
            ]
        return body

    async def _generate_gemini_native(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        options: LLMOptions,
    ) -> LLMResponse:
        url = f"{GEMINI_NATIVE_BASE}/{options.model}:generateContent"
        body = self._build_gemini_native_body(messages=messages, tools=tools, options=options)
        started = time.monotonic()
        try:
            resp = await self._http_client.post(
                url,
                headers={"x-goog-api-key": self._raw_api_key},
                json=body,
                timeout=options.timeout_seconds,
            )
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError("Gemini request timed out.") from exc
        except httpx.HTTPError as exc:
            raise LLMProviderError("Gemini transport error.") from exc
        if resp.status_code == 429:
            try:
                retry_after = min(max(float(resp.headers.get("retry-after", "2")), 1.0), 30.0)
            except ValueError:
                retry_after = None
            raise LLMRateLimitError(
                "Gemini rate limit or quota reached.",
                http_status=429,
                retry_after_seconds=retry_after,
            )
        if resp.status_code >= 500:
            raise LLMProviderError(
                f"gemini inference service returned a server error ({resp.status_code}).",
                http_status=resp.status_code,
                retryable=True,
            )
        if resp.status_code >= 400:
            raise LLMClientRequestError(
                f"gemini inference rejected the request ({resp.status_code}).",
                http_status=resp.status_code,
                retryable=False,
            )
        payload = resp.json()
        candidates = payload.get("candidates") or []
        if not candidates:
            raise LLMProviderError("Gemini returned no candidates.")
        cand = candidates[0]
        parts = (cand.get("content") or {}).get("parts") or []
        text_chunks: list[str] = []
        tool_calls: list[LLMToolCall] = []
        for idx, part in enumerate(parts):
            if isinstance(part.get("text"), str):
                text_chunks.append(part["text"])
            if isinstance(part.get("functionCall"), dict):
                fc = part["functionCall"]
                args = fc.get("args") if isinstance(fc.get("args"), dict) else {}
                meta = (
                    {"thoughtSignature": part["thoughtSignature"]}
                    if "thoughtSignature" in part
                    else None
                )
                tool_calls.append(
                    LLMToolCall(
                        id=str(fc.get("id") or f"call_{idx}"),
                        name=str(fc.get("name") or ""),
                        arguments_json=json.dumps(args),
                        parsed_arguments=args,
                        provider_metadata=meta,
                    )
                )
        usage_meta = payload.get("usageMetadata") or {}
        usage = LLMUsage(
            input_tokens=int(usage_meta.get("promptTokenCount") or 0),
            output_tokens=int(usage_meta.get("candidatesTokenCount") or 0),
            total_tokens=int(usage_meta.get("totalTokenCount") or 0),
            cost_type="unknown",
        )
        return LLMResponse(
            text="".join(text_chunks),
            tool_calls=tool_calls,
            finish_reason=str(cand.get("finishReason") or "STOP"),
            usage=usage,
            provider="gemini",
            model=options.model,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
