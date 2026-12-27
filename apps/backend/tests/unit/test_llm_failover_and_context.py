"""Focused tests for safe LLM provider failover and provider-independent conversation memory."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from app.agent.confirmation_gate import ConfirmationSecretStore
from app.agent.context_builder import (
    CONTEXT_SCHEMA_VERSION,
    build_canonical_context,
    build_llm_messages,
)
from app.agent.orchestrator import AgentOrchestrator
from app.agent.tool_registry import AgentState, MCPToolRegistry
from app.core.config import Settings
from app.infrastructure.database.enums import AccountStatus, AccountType, UserRole
from app.infrastructure.llm.compatible_provider import NVIDIA_MODEL
from app.infrastructure.llm.factory import create_llm_provider
from app.infrastructure.llm.failover_provider import (
    CircuitBreakerState,
    FailoverLLMProvider,
    reset_shared_breaker_states,
)
from app.infrastructure.llm.schemas import (
    LLMClientRequestError,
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
from app.infrastructure.mcp.client import DiscoveredMCPTool, MCPCallOutcome
from app.modules.conversations.models import Conversation, ConversationMessage, InferenceUsage
from app.modules.identity.models import UserProfile
from app.modules.identity.schemas import COMMERCE_CUSTOMER_SCOPES, AuthPrincipal


@dataclass
class _StubProvider:
    provider_name: str
    responses: list[LLMResponse | Exception]
    calls: list[dict[str, Any]]

    def __init__(self, provider_name: str, responses: list[LLMResponse | Exception]) -> None:
        self.provider_name = provider_name
        self.responses = list(responses)
        self.calls = []

    async def generate(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        options: LLMOptions,
    ) -> LLMResponse:
        self.calls.append({"messages": messages, "tools": tools, "options": options})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    async def stream(
        self,
        *,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition],
        options: LLMOptions,
    ) -> AsyncIterator[LLMStreamDelta]:
        self.calls.append({"messages": messages, "tools": tools, "options": options})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, list):
            for chunk in item:
                if isinstance(chunk, Exception):
                    raise chunk
                yield chunk
            return
        yield LLMStreamDelta(
            text_delta=item.text, finish_reason=item.finish_reason, usage=item.usage
        )


def _ok_response(provider: str, model: str, text: str = "ok") -> LLMResponse:
    return LLMResponse(
        text=text,
        tool_calls=[],
        finish_reason="stop",
        usage=LLMUsage(input_tokens=10, output_tokens=5, total_tokens=15, cost_type="unknown"),
        provider=provider,
        model=model,
        duration_ms=42,
    )


@pytest.mark.asyncio
async def test_primary_success_without_fallback() -> None:
    primary = _StubProvider("gemini", [_ok_response("gemini", "gemini-2.5-flash", "hello")])
    fallback = _StubProvider("nvidia", [_ok_response("nvidia", NVIDIA_MODEL, "fallback")])
    provider = FailoverLLMProvider(primary=primary, fallback=fallback, fallback_model=NVIDIA_MODEL)
    resp = await provider.generate(
        messages=[LLMMessage(role="user", content="hi")],
        tools=[],
        options=LLMOptions(model="gemini-2.5-flash"),
    )
    assert resp.provider == "gemini"
    assert resp.failover_used is False
    assert len(primary.calls) == 1
    assert len(fallback.calls) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("exc", "expected_reason"),
    [
        (LLMRateLimitError("429", http_status=429, retry_after_seconds=2.0), "rate_limit"),
        (
            LLMRateLimitError("RESOURCE_EXHAUSTED", http_status=429, retry_after_seconds=5.0),
            "rate_limit",
        ),
        (LLMTimeoutError("timed out"), "timeout"),
        (LLMProviderError("upstream 503", http_status=503, retryable=True), "provider_outage"),
    ],
)
async def test_eligible_failures_trigger_single_fallback_and_strip_thought_sig(
    exc: Exception, expected_reason: str
) -> None:
    primary = _StubProvider("gemini", [exc])
    fallback = _StubProvider("nvidia", [_ok_response("nvidia", NVIDIA_MODEL, "from-nvidia")])
    provider = FailoverLLMProvider(primary=primary, fallback=fallback, fallback_model=NVIDIA_MODEL)

    msg_with_sig = LLMMessage(
        role="assistant",
        tool_calls=[
            LLMToolCall(
                id="tc1",
                name="search_restaurants",
                arguments_json="{}",
                parsed_arguments={},
                provider_metadata={"thoughtSignature": "gemini-secret-sig"},
            )
        ],
    )
    resp = await provider.generate(
        messages=[msg_with_sig],
        tools=[],
        options=LLMOptions(model="gemini-2.5-flash"),
    )
    assert resp.provider == "nvidia"
    assert resp.model == NVIDIA_MODEL
    assert resp.failover_used is True
    assert resp.failover_reason == expected_reason
    assert len(primary.calls) == 1
    assert len(fallback.calls) == 1
    assert fallback.calls[0]["options"].model == NVIDIA_MODEL
    assert fallback.calls[0]["messages"][0].tool_calls[0].provider_metadata is None


@pytest.mark.asyncio
async def test_both_providers_unavailable_raises_recoverable_error() -> None:
    primary = _StubProvider("gemini", [LLMRateLimitError(http_status=429)])
    fallback = _StubProvider("nvidia", [LLMTimeoutError("nvidia timeout")])
    provider = FailoverLLMProvider(primary=primary, fallback=fallback, fallback_model=NVIDIA_MODEL)
    with pytest.raises(LLMProviderError, match="unavailable"):
        await provider.generate(
            messages=[LLMMessage(role="user", content="hi")],
            tools=[],
            options=LLMOptions(model="gemini-2.5-flash"),
        )
    assert len(primary.calls) == 1
    assert len(fallback.calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [400, 422])
async def test_http_400_and_422_never_trigger_failover_or_breaker(status_code: int) -> None:
    breaker = CircuitBreakerState()
    primary = _StubProvider(
        "gemini",
        [LLMClientRequestError("invalid request", http_status=status_code, retryable=False)],
    )
    fallback = _StubProvider("nvidia", [_ok_response("nvidia", NVIDIA_MODEL)])
    provider = FailoverLLMProvider(
        primary=primary,
        fallback=fallback,
        fallback_model=NVIDIA_MODEL,
        failure_threshold=1,
        breaker_state=breaker,
    )
    with pytest.raises(LLMClientRequestError):
        await provider.generate(
            messages=[LLMMessage(role="user", content="hi")],
            tools=[],
            options=LLMOptions(model="gemini-2.5-flash"),
        )
    assert len(fallback.calls) == 0
    assert breaker.consecutive_failures == 0
    assert breaker.cooldown_until is None


@pytest.mark.asyncio
async def test_circuit_breaker_opens_and_recovers_after_cooldown() -> None:
    now = [100.0]
    breaker = CircuitBreakerState()
    primary = _StubProvider(
        "gemini",
        [
            LLMRateLimitError(http_status=429),
            LLMRateLimitError(http_status=429),
            _ok_response("gemini", "gemini-2.5-flash", "recovered"),
        ],
    )
    fallback = _StubProvider(
        "nvidia",
        [
            _ok_response("nvidia", NVIDIA_MODEL, "fb1"),
            _ok_response("nvidia", NVIDIA_MODEL, "fb2"),
            _ok_response("nvidia", NVIDIA_MODEL, "fb3-open"),
        ],
    )
    provider = FailoverLLMProvider(
        primary=primary,
        fallback=fallback,
        fallback_model=NVIDIA_MODEL,
        failure_threshold=2,
        cooldown_seconds=30.0,
        breaker_state=breaker,
        clock=lambda: now[0],
    )
    opts = LLMOptions(model="gemini-2.5-flash")
    msgs = [LLMMessage(role="user", content="hi")]

    r1 = await provider.generate(messages=msgs, tools=[], options=opts)
    assert r1.provider == "nvidia"
    assert breaker.cooldown_until is None

    r2 = await provider.generate(messages=msgs, tools=[], options=opts)
    assert r2.provider == "nvidia"
    assert breaker.cooldown_until == 130.0

    # Circuit is open at t=110: primary should NOT be called.
    now[0] = 110.0
    r3 = await provider.generate(messages=msgs, tools=[], options=opts)
    assert r3.provider == "nvidia"
    assert len(primary.calls) == 2

    # Cooldown elapsed at t=131: primary is probed and recovers.
    now[0] = 131.0
    r4 = await provider.generate(messages=msgs, tools=[], options=opts)
    assert r4.provider == "gemini"
    assert r4.text == "recovered"
    assert breaker.consecutive_failures == 0
    assert breaker.cooldown_until is None


@pytest.mark.asyncio
async def test_stream_never_fails_over_after_partial_emission() -> None:
    class _PartialFailPrimary:
        provider_name = "gemini"

        async def generate(self, **kwargs: Any) -> LLMResponse:
            raise AssertionError("unused")

        async def stream(self, **kwargs: Any) -> AsyncIterator[LLMStreamDelta]:
            yield LLMStreamDelta(text_delta="partial ")
            raise LLMTimeoutError("mid-stream timeout")

    fallback = _StubProvider("nvidia", [_ok_response("nvidia", NVIDIA_MODEL, "fb")])
    provider = FailoverLLMProvider(
        primary=_PartialFailPrimary(), fallback=fallback, fallback_model=NVIDIA_MODEL
    )
    chunks: list[LLMStreamDelta] = []
    with pytest.raises(LLMTimeoutError):
        async for chunk in provider.stream(
            messages=[LLMMessage(role="user", content="hi")],
            tools=[],
            options=LLMOptions(model="gemini-2.5-flash"),
        ):
            chunks.append(chunk)
    assert len(chunks) == 1
    assert len(fallback.calls) == 0


@pytest.mark.asyncio
async def test_factory_failover_disabled_by_default_and_enabled_when_configured() -> None:
    reset_shared_breaker_states()
    async with httpx.AsyncClient() as client:
        default_settings = Settings(
            _env_file=None,
            llm_provider="gemini",
            gemini_api_key="test-gemini",
            gemini_free_tier_confirmed=True,
            nvidia_api_key="test-nvidia",
            nvidia_free_tier_confirmed=True,
        )
        assert default_settings.llm_failover_enabled is False
        direct = create_llm_provider(default_settings, http_client=client)
        assert not isinstance(direct, FailoverLLMProvider)

        enabled_settings = Settings(
            _env_file=None,
            llm_provider="gemini",
            llm_failover_enabled=True,
            llm_fallback_provider="nvidia",
            llm_fallback_model=NVIDIA_MODEL,
            gemini_api_key="test-gemini",
            gemini_free_tier_confirmed=True,
            nvidia_api_key="test-nvidia",
            nvidia_free_tier_confirmed=True,
        )
        wrapped = create_llm_provider(enabled_settings, http_client=client)
        assert isinstance(wrapped, FailoverLLMProvider)


@pytest.mark.asyncio
async def test_orchestrator_does_not_replay_cart_or_checkout_mutation_on_failover() -> None:
    user_id = uuid.uuid4()
    conv_id = uuid.uuid4()
    principal = AuthPrincipal(
        user_id=user_id,
        supabase_user_id=None,
        account_type=AccountType.REGISTERED,
        account_status=AccountStatus.ACTIVE,
        role=UserRole.CUSTOMER,
        credential_type="supabase_jwt",
        scopes=frozenset(COMMERCE_CUSTOMER_SCOPES),
    )
    profile = UserProfile(
        user_id=user_id,
        city="Bengaluru",
        diet="veg",
        restricted_allergens=["peanut"],
        default_budget_paise=50000,
    )
    conv = Conversation(
        id=conv_id,
        user_id=user_id,
        agent_state=AgentState.IDLE.value,
        state_metadata={},
    )

    executed_tools: list[str] = []

    class _FakeMCP:
        async def discover_tools(self, *, bearer_token: str) -> list[DiscoveredMCPTool]:
            return [
                DiscoveredMCPTool(
                    name="add_to_cart",
                    description="add",
                    input_schema={"type": "object", "properties": {}},
                )
            ]

        async def call_tool(
            self, *, bearer_token: str, tool_name: str, arguments: dict[str, Any]
        ) -> MCPCallOutcome:
            executed_tools.append(tool_name)
            return MCPCallOutcome(
                tool_name=tool_name,
                is_error=False,
                data={
                    "cart_id": str(uuid.uuid4()),
                    "cart_version": 2,
                    "status": "active",
                    "restaurant_id": "R001",
                    "restaurant_name": "Spice Hub",
                    "items": [
                        {
                            "item_id": str(uuid.uuid4()),
                            "dish_id": "D0001",
                            "dish_name": "Paneer Biryani",
                            "quantity": 1,
                            "unit_price_paise": 25000,
                            "line_total_paise": 25000,
                            "is_eligible": True,
                        }
                    ],
                    "subtotal_paise": 25000,
                    "total_paise": 25000,
                    "estimated_eta_minutes": 25,
                    "is_valid_for_checkout": True,
                    "invalid_item_ids": [],
                    "requires_additional_approval": False,
                    "effective_diet": "veg",
                    "effective_allergens": ["peanut"],
                    "max_budget_paise": 50000,
                    "warnings": [],
                },
            )

    # Iter 0: Gemini emits add_to_cart. Iter 1: Gemini hits 429 AND NVIDIA is also unavailable.
    # The orchestrator must NOT fail or replay add_to_cart; it returns the grounded cart update.
    primary = _StubProvider(
        "gemini",
        [
            LLMResponse(
                text="",
                tool_calls=[
                    LLMToolCall(
                        id="call_1",
                        name="add_to_cart",
                        arguments_json='{"dish_id":"D0001","quantity":1}',
                        parsed_arguments={"dish_id": "D0001", "quantity": 1},
                    )
                ],
                finish_reason="tool_calls",
                usage=LLMUsage(input_tokens=10, output_tokens=5, total_tokens=15),
                provider="gemini",
                model="gemini-2.5-flash",
                duration_ms=20,
            ),
            LLMRateLimitError(http_status=429),
        ],
    )
    fallback = _StubProvider("nvidia", [LLMTimeoutError("down")])
    failover = FailoverLLMProvider(primary=primary, fallback=fallback, fallback_model=NVIDIA_MODEL)

    mcp = _FakeMCP()
    orch = AgentOrchestrator(
        settings=Settings(_env_file=None, llm_provider="gemini", llm_model="gemini-2.5-flash"),
        llm_provider=failover,
        mcp_client=mcp,  # type: ignore[arg-type]
        tool_registry=MCPToolRegistry(mcp_client=mcp),  # type: ignore[arg-type]
        secret_store=ConfirmationSecretStore(),
    )
    usage_sink: list[InferenceUsage] = []
    events = [
        item
        async for item in orch.run_turn(
            principal=principal,
            conversation=conv,
            profile=profile,
            history=[],
            user_text="Please proceed with D0001",
            explicit_confirm=False,
            explicit_decline=False,
            mcp_bearer_token="tok",
            usage_sink=usage_sink,
        )
    ]
    assert executed_tools == ["add_to_cart"]
    final_ev = next(body for kind, body in events if kind == "final")
    assert "Paneer Biryani" in final_ev["assistant_text"]


def test_canonical_context_preserves_state_and_strips_expired_refs_and_secrets() -> None:
    user_id = uuid.uuid4()
    conv_id = uuid.uuid4()
    profile = UserProfile(
        user_id=user_id,
        city="Bengaluru",
        diet="veg",
        restricted_allergens=["peanut"],
        default_budget_paise=40000,
    )
    now = datetime.now(UTC)
    fresh_meta = {
        "unverifiable_sesame": True,
        "recommendation_refs": {
            "created_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=10)).isoformat(),
            "quantity": 2,
            "items": [
                {
                    "dish_id": "D0001",
                    "dish_name": "Veg Biryani",
                    "restaurant_id": "R001",
                    "restaurant_name": "Spice Hub",
                    "price_paise": 22000,
                    "city": "Bengaluru",
                }
            ],
        },
    }
    history = [
        ConversationMessage(
            id=uuid.uuid4(),
            conversation_id=conv_id,
            role="user",
            content="Find veg biryani",
            sequence_number=1,
            created_at=now,
        ),
        ConversationMessage(
            id=uuid.uuid4(),
            conversation_id=conv_id,
            role="assistant",
            content="Here is Veg Biryani at Spice Hub.",
            sequence_number=2,
            created_at=now,
        ),
    ]
    ctx = build_canonical_context(
        conversation_id=conv_id,
        profile=profile,
        agent_state=AgentState.RECOMMENDING,
        state_metadata=fresh_meta,
        history=history,
        cart_summary={
            "cart_id": "c1",
            "cart_version": 3,
            "restaurant_id": "R001",
            "items": [
                {
                    "item_id": "i1",
                    "dish_id": "D0001",
                    "dish_name": "Veg Biryani",
                    "quantity": 2,
                }
            ],
        },
        effective_constraints={"max_price_paise": 30000, "max_eta_minutes": 30},
        completed_tool_results=[
            {
                "tool_name": "preview_order",
                "confirmation_secret": "TOP_SECRET",
                "total_paise": 44000,
            }
        ],
    )
    assert ctx["schema_version"] == CONTEXT_SCHEMA_VERSION
    assert ctx["conversation_id"] == str(conv_id)
    assert ctx["effective_constraints"]["unverifiable_allergens"] == ["sesame"]
    assert ctx["effective_constraints"]["max_price_paise"] == 30000
    assert len(ctx["valid_recommendation_refs"]) == 1
    assert ctx["valid_recommendation_refs"][0]["quantity"] == 2
    assert ctx["completed_tool_results"][0]["total_paise"] == 44000
    assert "confirmation_secret" not in ctx["completed_tool_results"][0]

    # Expired references must be excluded automatically.
    expired_meta = {
        "recommendation_refs": {
            "created_at": (now - timedelta(minutes=20)).isoformat(),
            "expires_at": (now - timedelta(minutes=10)).isoformat(),
            "items": [{"dish_id": "D0001", "dish_name": "Old"}],
        }
    }
    msgs = build_llm_messages(
        conversation_id=conv_id,
        profile=profile,
        agent_state=AgentState.RECOMMENDING,
        state_metadata=expired_meta,
        history=history,
        user_message="Order the 1st one",
    )
    system_json = json.loads(msgs[0].content.split("CanonicalContext:\n", 1)[1])
    assert system_json["valid_recommendation_refs"] == []
