"""Provider transport tests use mocked HTTP and never exercise paid inference."""

import json

import httpx
import pytest
from app.infrastructure.llm.compatible_provider import NUMES_FREE_MODEL, CompatibleProvider
from app.infrastructure.llm.schemas import (
    LLMConfigurationError,
    LLMMessage,
    LLMOptions,
    LLMToolDefinition,
)


@pytest.mark.asyncio
@pytest.mark.parametrize("provider,model", [("gemini", "gemini-test"), ("numes", NUMES_FREE_MODEL)])
async def test_compatible_tools_streaming_and_signature_roundtrip(
    provider: str, model: str
) -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        if body["stream"]:
            return httpx.Response(
                200,
                text=(
                    'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call1",'
                    '"function":{"name":"view_cart","arguments":"{}"},'
                    '"extra_content":{"google":{"thought_signature":"opaque"}}}]},'
                    '"finish_reason":"tool_calls"}]}\n\n'
                    'data: {"choices":[],"usage":{"prompt_tokens":3,"completion_tokens":4}}\n\n'
                    "data: [DONE]\n\n"
                ),
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "id": "call1",
                                    "function": {"name": "view_cart", "arguments": "{}"},
                                    "extra_content": {"google": {"thought_signature": "opaque"}},
                                }
                            ]
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {"prompt_tokens": 3, "completion_tokens": 4},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = CompatibleProvider(provider=provider, api_key="test", http_client=client)
        options = LLMOptions(model=model)
        tools = [
            LLMToolDefinition(name="view_cart", description="Cart", parameters={"type": "object"})
        ]
        result = await adapter.generate(
            messages=[LLMMessage(role="user", content="cart")], tools=tools, options=options
        )
        if provider == "numes":
            assert seen[0]["provider"]["max_price"] == {"prompt": 0, "completion": 0}
            assert seen[0]["provider"]["require_parameters"] is True
        assert result.provider == provider and result.usage.cost_type == "unknown"
        assert result.tool_calls[0].parsed_arguments == {}
        await adapter.generate(
            messages=[LLMMessage(role="assistant", tool_calls=result.tool_calls)],
            tools=tools,
            options=options,
        )
        assert (
            seen[-1]["messages"][0]["tool_calls"][0]["extra_content"]["google"]["thought_signature"]
            == "opaque"
        )
        chunks = [
            c
            async for c in adapter.stream(
                messages=[LLMMessage(role="user", content="cart")], tools=tools, options=options
            )
        ]
        assert chunks[0].tool_calls[0].provider_metadata == {
            "google": {"thought_signature": "opaque"}
        }
        assert chunks[-1].usage is not None and chunks[-1].usage.input_tokens == 3


@pytest.mark.asyncio
async def test_numes_rejects_nonfree_model_before_network() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(500))
    ) as client:
        adapter = CompatibleProvider(provider="numes", api_key="test", http_client=client)
        with pytest.raises(LLMConfigurationError):
            await adapter.generate(messages=[], tools=[], options=LLMOptions(model="paid-model"))


@pytest.mark.asyncio
async def test_gemini_factory_requires_free_tier_verification() -> None:
    from app.core.config import Settings
    from app.infrastructure.llm.factory import create_llm_provider

    settings = Settings(_env_file=None, llm_provider="gemini", gemini_api_key="test")
    async with httpx.AsyncClient() as client:
        with pytest.raises(LLMConfigurationError, match="free tier"):
            create_llm_provider(settings, http_client=client)


@pytest.mark.asyncio
async def test_stream_error_is_not_silently_treated_as_success() -> None:
    from app.infrastructure.llm.schemas import LLMProviderError

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text='data: {"error":{}}\n\n'))
    ) as client:
        adapter = CompatibleProvider(provider="numes", api_key="test", http_client=client)
        with pytest.raises(LLMProviderError):
            _ = [
                chunk
                async for chunk in adapter.stream(
                    messages=[], tools=[], options=LLMOptions(model=NUMES_FREE_MODEL)
                )
            ]


def test_sanitize_gemini_schema_inlines_defs_and_strips_unsupported_keys() -> None:
    from app.infrastructure.llm.compatible_provider import _sanitize_gemini_schema

    raw = {
        "$defs": {
            "Params": {
                "type": "object",
                "title": "Params",
                "additionalProperties": False,
                "properties": {
                    "city": {"anyOf": [{"type": "string"}, {"type": "null"}], "default": None}
                },
            }
        },
        "type": "object",
        "properties": {"params": {"$ref": "#/$defs/Params"}},
        "required": ["params"],
    }
    cleaned = _sanitize_gemini_schema(raw)
    assert "$defs" not in cleaned
    assert "$ref" not in cleaned["properties"]["params"]
    assert "additionalProperties" not in cleaned["properties"]["params"]
    assert cleaned["properties"]["params"]["properties"]["city"]["type"] == "string"
