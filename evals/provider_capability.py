"""Run non-commerce capability checks against the configured free Numes model."""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path

import httpx
from app.core.config import Settings
from app.infrastructure.llm.compatible_provider import (
    NUMES_FREE_MODEL,
    CompatibleProvider,
)
from app.infrastructure.llm.schemas import (
    LLMConfigurationError,
    LLMMessage,
    LLMOptions,
    LLMProviderError,
    LLMToolDefinition,
)


async def main(path: Path, *, only_tool: bool = False, delay: float = 0) -> None:
    if path.exists():
        raise FileExistsError("Choose a new report path to preserve prior results.")
    settings = Settings(llm_provider="numes")
    key = settings.numes_api_key or settings.lume_api_key
    if not key or settings.selected_llm_model != NUMES_FREE_MODEL:
        raise SystemExit("The free Numes model and credential must be configured.")
    result: dict = {"provider": "numes", "model": NUMES_FREE_MODEL, "checks": {}}
    options = LLMOptions(
        model=NUMES_FREE_MODEL, max_output_tokens=256, timeout_seconds=45
    )
    tools = [
        LLMToolDefinition(
            name="get_test_temperature",
            description="Return a test temperature for a city",
            parameters={
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
            },
        )
    ]
    async with httpx.AsyncClient(timeout=45) as client:
        provider = CompatibleProvider(
            provider="numes", api_key=key.get_secret_value(), http_client=client
        )
        provider._max_retries = 0

        async def check(name: str, fn: object) -> object:
            started = time.monotonic()
            try:
                value = await fn()  # type: ignore[operator]
                result["checks"][name] = {
                    "status": "passed",
                    "latency_ms": round((time.monotonic() - started) * 1000),
                }
                return value
            except (LLMProviderError, LLMConfigurationError, ValueError) as exc:
                result["checks"][name] = {
                    "status": "failed",
                    "error_type": type(exc).__name__,
                    "latency_ms": round((time.monotonic() - started) * 1000),
                }
                return None

        async def text() -> object:
            res = await provider.generate(
                messages=[LLMMessage(role="user", content="Reply with exactly OK.")],
                tools=[],
                options=options,
            )
            if not res.text.strip():
                raise ValueError("Empty text completion")
            result["text_usage"] = {
                "input_tokens": res.usage.input_tokens,
                "output_tokens": res.usage.output_tokens,
            }
            return res

        async def streaming() -> object:
            chunks = [
                chunk
                async for chunk in provider.stream(
                    messages=[
                        LLMMessage(role="user", content="Reply with exactly OK.")
                    ],
                    tools=[],
                    options=options,
                )
            ]
            if not any(chunk.text_delta.strip() for chunk in chunks):
                raise ValueError("Empty stream")
            return chunks

        async def function_call() -> object:
            messages = [
                LLMMessage(
                    role="user",
                    content="Use get_test_temperature for Pune. Do not guess.",
                )
            ]
            first = await provider.generate(
                messages=messages, tools=tools, options=options
            )
            if (
                len(first.tool_calls) != 1
                or first.tool_calls[0].name != "get_test_temperature"
                or not isinstance(first.tool_calls[0].parsed_arguments, dict)
                or not isinstance(first.tool_calls[0].parsed_arguments.get("city"), str)
                or first.tool_calls[0].parsed_arguments.get("city", "").casefold()
                != "pune"
            ):
                raise ValueError("Invalid structured tool call")
            call = first.tool_calls[0]
            result["checks"]["structured_arguments"] = {"status": "passed"}
            messages.extend(
                [
                    LLMMessage(
                        role="assistant",
                        content=first.text or None,
                        tool_calls=first.tool_calls,
                    ),
                    LLMMessage(
                        role="tool",
                        tool_call_id=call.id,
                        name=call.name,
                        content=json.dumps({"temperature_c": 22}),
                    ),
                ]
            )
            if delay:
                await asyncio.sleep(delay)
            second = await provider.generate(
                messages=messages, tools=tools, options=options
            )
            if not second.text.strip():
                raise ValueError("No response to function result")
            result["checks"]["function_result_submission"] = {"status": "passed"}
            messages.extend(
                [
                    LLMMessage(role="assistant", content=second.text),
                    LLMMessage(
                        role="user",
                        content="Now use the same tool for Chennai, do not guess.",
                    ),
                ]
            )
            if delay:
                await asyncio.sleep(delay)
            third = await provider.generate(
                messages=messages, tools=tools, options=options
            )
            if (
                not third.tool_calls
                or third.tool_calls[0].name != "get_test_temperature"
                or not isinstance(third.tool_calls[0].parsed_arguments, dict)
                or str(third.tool_calls[0].parsed_arguments.get("city", "")).casefold()
                != "chennai"
            ):
                raise ValueError("No valid second tool call")
            result["checks"]["multi_turn_tool_call"] = {"status": "passed"}
            return third

        if not only_tool:
            await check("text_completion", text)
            await check("streaming", streaming)
        await check("structured_function_call", function_call)
    result["checks"].setdefault(
        "function_result_submission", {"status": "not_verified"}
    )
    result["checks"].setdefault("multi_turn_tool_call", {"status": "not_verified"})
    result["checks"]["rate_limit_behavior"] = {"status": "not_tested"}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--only-tool", action="store_true")
    parser.add_argument("--delay", type=float, default=0)
    args = parser.parse_args()
    asyncio.run(
        main(args.output, only_tool=args.only_tool, delay=max(0, min(args.delay, 30)))
    )
