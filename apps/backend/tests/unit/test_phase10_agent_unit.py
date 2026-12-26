"""Phase 10 unit tests for LLM adapter, confirmation gate, tool registry, and executor."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.agent.confirmation_gate import (
    ConfirmationSecretStore,
    is_unambiguous_approval,
    is_unambiguous_decline,
    sanitize_for_llm_and_logs,
)
from app.agent.context_builder import build_llm_messages
from app.agent.schemas import StoredConfirmationSecret
from app.agent.tool_executor import AgentToolExecutor
from app.agent.tool_registry import AgentState, is_tool_permitted
from app.infrastructure.llm.groq_provider import GroqProvider
from app.infrastructure.llm.schemas import (
    LLMMessage,
    LLMOptions,
    LLMRateLimitError,
    LLMToolDefinition,
)
from app.infrastructure.mcp.client import GenieMCPClient
from app.modules.conversations.models import ConversationMessage


@pytest.mark.unit
async def test_groq_provider_generate_stream_and_rate_limit() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if body.get("stream"):
            sse = (
                'data: {"choices":[{"delta":{"content":"Hello "},"finish_reason":null}]}\n\n'
                'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"tc_1",'
                '"function":{"name":"view_","arguments":"{\\"a\\""}}]},"finish_reason":null}]}\n\n'
                'data: {"choices":[{"delta":{"tool_calls":[{"index":0,'
                '"function":{"name":"cart","arguments":":1}"}}]},'
                '"finish_reason":"tool_calls"}],'
                '"usage":{"prompt_tokens":10,"completion_tokens":5,"total_tokens":15}}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "search_restaurants",
                                        "arguments": '{"city":"Bengaluru"}',
                                    },
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 8, "total_tokens": 28},
            },
        )

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        provider = GroqProvider(api_key="test_key", http_client=client, max_retries=0)
        opts = LLMOptions(model="openai/gpt-oss-20b")
        resp = await provider.generate(
            messages=[LLMMessage(role="user", content="Find food")],
            tools=[LLMToolDefinition(name="search_restaurants", description="d", parameters={})],
            options=opts,
        )
        assert resp.tool_calls[0].name == "search_restaurants"
        assert resp.tool_calls[0].parsed_arguments == {"city": "Bengaluru"}
        assert resp.usage.input_tokens == 20

        deltas = [
            d
            async for d in provider.stream(
                messages=[LLMMessage(role="user", content="Hi")],
                tools=[],
                options=opts,
            )
        ]
        assert deltas[0].text_delta == "Hello "
        assembled = [d for d in deltas if d.tool_calls]
        assert len(assembled) == 1
        assert assembled[0].tool_calls[0].name == "view_cart"
        assert assembled[0].tool_calls[0].parsed_arguments == {"a": 1}

    # Rate limit mapping
    rl_transport = httpx.MockTransport(
        lambda _req: httpx.Response(429, headers={"retry-after": "1"})
    )
    async with httpx.AsyncClient(transport=rl_transport) as rl_client:
        rl_provider = GroqProvider(api_key="test_key", http_client=rl_client, max_retries=0)
        with pytest.raises(LLMRateLimitError):
            await rl_provider.generate(
                messages=[LLMMessage(role="user", content="Hi")],
                tools=[],
                options=LLMOptions(model="openai/gpt-oss-20b"),
            )


@pytest.mark.unit
def test_confirmation_gate_sanitization_and_state_authorization() -> None:
    assert is_unambiguous_approval("Yes, place the order.") is True
    assert is_unambiguous_approval("Confirm!") is True
    assert is_unambiguous_approval("Yes, but add one more item") is False
    assert is_unambiguous_decline("No, cancel") is True

    sanitized = sanitize_for_llm_and_logs(
        {
            "total_paise": 25000,
            "confirmation_id": "twg_chk_secret_123",
            "nested": {"second_confirmation_id": "twg_chk_secret_456"},
        }
    )
    assert "confirmation_id" not in sanitized
    assert sanitized["confirmation_id_redacted"] is True
    assert "second_confirmation_id" not in sanitized["nested"]

    assert is_tool_permitted("search_restaurants", AgentState.IDLE) is True
    assert is_tool_permitted("place_order", AgentState.AWAITING_CONFIRMATION) is False
    assert is_tool_permitted("unknown_sql_tool", AgentState.CART_EDITING) is False

    # Context truncation
    uid = uuid.uuid4()
    cid = uuid.uuid4()
    msgs = [
        ConversationMessage(
            id=uuid.uuid4(),
            conversation_id=cid,
            role="user",
            content=f"msg-{i}",
            sequence_number=i,
        )
        for i in range(1, 25)
    ]
    built = build_llm_messages(
        profile=None,
        agent_state=AgentState.IDLE,
        state_metadata=None,
        history=msgs,
        user_message="latest",
        max_history_messages=5,
    )
    # 1 system + 5 history + 1 current user = 7
    assert len(built) == 7
    assert built[1].content == "msg-20"

    store = ConfirmationSecretStore()
    store.put(
        StoredConfirmationSecret(
            user_id=uid,
            conversation_id=cid,
            confirmation_id="twg_chk_abc",
            second_confirmation_id=None,
            challenge_id=None,
            cart_version=1,
            total_paise=10000,
            requires_additional_approval=False,
            expires_at=datetime.now(UTC) + timedelta(minutes=5),
        )
    )
    assert store.get(user_id=uid, conversation_id=cid) is not None
    store.clear(user_id=uid, conversation_id=cid)
    assert store.get(user_id=uid, conversation_id=cid) is None


@pytest.mark.unit
async def test_tool_executor_blocks_premature_place_order() -> None:
    executor = AgentToolExecutor(
        mcp_client=GenieMCPClient(mcp_url="http://127.0.0.1:9999/mcp"),
        secret_store=ConfirmationSecretStore(),
    )
    outcome, _ = await executor.execute(
        user_id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        bearer_token="twg_eval_123",
        agent_state=AgentState.CART_EDITING,
        tool_name="place_order",
        arguments={"confirmation_id": "fake"},
        seen_failures=set(),
    )
    assert outcome.is_error is True
    assert outcome.error_code == "TOOL_NOT_PERMITTED"
