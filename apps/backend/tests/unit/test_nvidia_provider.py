"""NVIDIA transport tests are mocked; they do not establish live compatibility."""

import json

import httpx
import pytest
from app.core.config import Settings
from app.infrastructure.llm.compatible_provider import NVIDIA_MODEL, CompatibleProvider
from app.infrastructure.llm.factory import create_llm_provider
from app.infrastructure.llm.schemas import (
    LLMConfigurationError,
    LLMMessage,
    LLMOptions,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMToolDefinition,
)
from app.mcp.context import MCPServiceContext
from app.mcp.server import create_mcp_server
from fastapi import FastAPI


@pytest.mark.asyncio
async def test_nvidia_factory_requires_confirmed_free_access() -> None:
    async with httpx.AsyncClient() as client:
        settings = Settings(_env_file=None, llm_provider="nvidia", nvidia_api_key="test")
        with pytest.raises(LLMConfigurationError, match="free"):
            create_llm_provider(settings, http_client=client)
        settings.nvidia_free_tier_confirmed = True
        assert create_llm_provider(settings, http_client=client).provider_name == "nvidia"


@pytest.mark.asyncio
async def test_nvidia_tool_roundtrip_and_reasoning_is_not_exposed() -> None:
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://integrate.api.nvidia.com/v1/chat/completions"
        body = json.loads(request.content)
        seen.append(body)
        if body["stream"]:
            assert body["stream_options"] == {"include_usage": True}
            return httpx.Response(
                200,
                text=(
                    'data: {"choices":[{"delta":{"reasoning_content":"secret reasoning",'
                    '"content":"Hello"},"finish_reason":null}]}\n\n'
                    'data: {"choices":[],"usage":{"prompt_tokens":3,"completion_tokens":2}}\n\n'
                    "data: [DONE]\n\n"
                ),
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "reasoning_content": "secret reasoning",
                            "tool_calls": [
                                {"id": "a", "function": {"name": "one", "arguments": "{}"}},
                                {"id": "b", "function": {"name": "two", "arguments": '{"n":2}'}},
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = CompatibleProvider(provider="nvidia", api_key="test", http_client=client)
        tools = [LLMToolDefinition(name="one", description="test", parameters={"type": "object"})]
        opts = LLMOptions(model=NVIDIA_MODEL)
        result = await adapter.generate(
            messages=[LLMMessage(role="user", content="test")], tools=tools, options=opts
        )
        assert len(result.tool_calls) == 2 and result.tool_calls[1].parsed_arguments == {"n": 2}
        assert "secret reasoning" not in repr(result)
        await adapter.generate(
            messages=[
                LLMMessage(role="assistant", tool_calls=result.tool_calls),
                LLMMessage(role="tool", tool_call_id="a", content="ok"),
            ],
            tools=tools,
            options=opts,
        )
        assert seen[-1]["messages"][1]["tool_call_id"] == "a"
        chunks = [chunk async for chunk in adapter.stream(messages=[], tools=tools, options=opts)]
        assert "secret reasoning" not in repr(chunks)
        assert chunks[0].text_delta == "Hello" and chunks[-1].usage.input_tokens == 3
        with pytest.raises(LLMConfigurationError):
            await adapter.generate(messages=[], tools=[], options=LLMOptions(model="other"))


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["rate", "timeout"])
async def test_nvidia_bounded_errors(failure: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if failure == "timeout":
            raise httpx.ReadTimeout("timeout", request=request)
        return httpx.Response(429)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = CompatibleProvider(provider="nvidia", api_key="test", http_client=client)
        adapter._max_retries = 0
        with pytest.raises(LLMRateLimitError if failure == "rate" else LLMTimeoutError):
            await adapter.generate(messages=[], tools=[], options=LLMOptions(model=NVIDIA_MODEL))


@pytest.mark.parametrize(
    "model", [NVIDIA_MODEL, "minimaxai/minimax-m3.1-flash", "moonshotai/kimi-k3.1-pro"]
)
@pytest.mark.asyncio
async def test_nvidia_serializes_all_real_mcp_tool_schemas(model: str) -> None:
    settings = Settings(_env_file=None)
    mcp = create_mcp_server(MCPServiceContext(settings=settings, host_app=FastAPI()))
    registered = await mcp.list_tools()
    definitions = [
        LLMToolDefinition(name=t.name, description=t.description or "", parameters=t.input_schema)
        for t in registered
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["model"] == model
        if model.startswith("minimaxai/"):
            assert body["chat_template_kwargs"] == {"reasoning_effort": "low"}
        else:
            assert "chat_template_kwargs" not in body
        assert len(body["tools"]) == 11
        assert {tool["function"]["name"] for tool in body["tools"]} == {
            tool.name for tool in registered
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = CompatibleProvider(provider="nvidia", api_key="test", http_client=client)
        await adapter.generate(messages=[], tools=definitions, options=LLMOptions(model=model))
        with pytest.raises(LLMConfigurationError):
            await adapter.generate(
                messages=[], tools=definitions, options=LLMOptions(model="unapproved")
            )
