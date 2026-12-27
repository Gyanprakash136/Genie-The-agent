"""Unit tests for reconciliation of a conversation with an existing order."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from app.agent.confirmation_gate import ConfirmationSecretStore
from app.agent.service import AgentConversationService


@pytest.mark.asyncio
async def test_pending_conversation_reconciles_only_its_recorded_cart() -> None:
    user_id, conversation_id, cart_id, order_id = (uuid.uuid4() for _ in range(4))
    conv = SimpleNamespace(
        user_id=user_id,
        id=conversation_id,
        agent_state="AWAITING_CONFIRMATION",
        state_metadata={"cart_id": str(cart_id)},
    )
    order = SimpleNamespace(id=order_id, order_number="TG-42", status="placed")
    result = Mock()
    result.scalar_one_or_none.return_value = order
    session = SimpleNamespace(execute=AsyncMock(return_value=result))
    service = AgentConversationService.__new__(AgentConversationService)
    service._secret_store = ConfirmationSecretStore()
    assert await service._reconcile_placed_order(session, conv)
    assert conv.agent_state == "ORDER_PLACED"
    assert conv.state_metadata["last_order_id"] == str(order_id)
    assert conv.state_metadata["reconciled_order"] is True
    sql = str(session.execute.call_args.args[0])
    assert "orders.cart_id" in sql and "orders.user_id" in sql


@pytest.mark.asyncio
async def test_no_matching_order_does_not_clear_pending_confirmation() -> None:
    conv = SimpleNamespace(
        user_id=uuid.uuid4(),
        id=uuid.uuid4(),
        agent_state="AWAITING_CONFIRMATION",
        state_metadata={"cart_id": str(uuid.uuid4())},
    )
    result = Mock()
    result.scalar_one_or_none.return_value = None
    session = SimpleNamespace(execute=AsyncMock(return_value=result))
    service = AgentConversationService.__new__(AgentConversationService)
    service._secret_store = ConfirmationSecretStore()
    assert not await service._reconcile_placed_order(session, conv)
    assert conv.agent_state == "AWAITING_CONFIRMATION"


@pytest.mark.asyncio
async def test_stale_confirmation_after_rest_placement_does_not_call_tools() -> None:
    from app.agent.orchestrator import AgentOrchestrator

    agent = AgentOrchestrator.__new__(AgentOrchestrator)
    agent._mcp_client = SimpleNamespace(call_tool=AsyncMock())
    conversation = SimpleNamespace(
        id=uuid.uuid4(),
        agent_state="ORDER_PLACED",
        state_metadata={"reconciled_order": True, "order_number": "TG-42"},
    )
    events = [
        entry
        async for entry in agent.run_turn(
            principal=SimpleNamespace(user_id=uuid.uuid4()),
            conversation=conversation,
            profile=None,
            history=[],
            user_text="yes",
            explicit_confirm=False,
            explicit_decline=False,
            mcp_bearer_token="unused",
            usage_sink=[],
        )
    ]
    assert any(
        kind == "final" and "already placed" in body["assistant_text"] for kind, body in events
    )
    agent._mcp_client.call_tool.assert_not_awaited()


@pytest.mark.asyncio
async def test_native_second_approval_requires_server_verified_challenge() -> None:
    from datetime import UTC, datetime, timedelta

    from app.agent.orchestrator import AgentOrchestrator
    from app.agent.schemas import StoredConfirmationSecret
    from app.infrastructure.mcp.client import MCPCallOutcome

    principal = SimpleNamespace(user_id=uuid.uuid4(), credential_type="supabase_jwt")
    conversation = SimpleNamespace(
        id=uuid.uuid4(),
        agent_state="AWAITING_SECOND_APPROVAL",
        state_metadata={"challenge_id": str(uuid.uuid4())},
    )
    agent = AgentOrchestrator.__new__(AgentOrchestrator)
    agent._secret_store = ConfirmationSecretStore()
    agent._secret_store.put(
        StoredConfirmationSecret(
            user_id=principal.user_id,
            conversation_id=conversation.id,
            confirmation_id=None,
            second_confirmation_id="test-secret",
            challenge_id=conversation.state_metadata["challenge_id"],
            cart_version=1,
            total_paise=200001,
            requires_additional_approval=True,
            expires_at=datetime.now(UTC) + timedelta(minutes=5),
        )
    )
    agent._mcp_client = SimpleNamespace(
        call_tool=AsyncMock(
            return_value=MCPCallOutcome(
                tool_name="place_order",
                is_error=False,
                data={"order_id": str(uuid.uuid4()), "order_number": "TG-42"},
            )
        )
    )

    async def run(approved: bool):
        return [
            event
            async for event in agent.run_turn(
                principal=principal,
                conversation=conversation,
                profile=None,
                history=[],
                user_text="yes",
                explicit_confirm=True,
                explicit_decline=False,
                mcp_bearer_token="unused",
                usage_sink=[],
                native_approval_granted=approved,
            )
        ]

    blocked = await run(False)
    agent._mcp_client.call_tool.assert_not_awaited()
    assert any(
        kind == "final" and body["agent_state"] == "AWAITING_SECOND_APPROVAL"
        for kind, body in blocked
    )
    completed = await run(True)
    agent._mcp_client.call_tool.assert_awaited_once()
    assert any(
        kind == "final" and body["agent_state"] == "ORDER_PLACED" for kind, body in completed
    )
    assert "test-secret" not in str(completed)


def test_lost_confirmation_invalidates_stale_conversation_without_guessing_order() -> None:
    service = AgentConversationService.__new__(AgentConversationService)
    service._secret_store = ConfirmationSecretStore()
    conversation = SimpleNamespace(
        user_id=uuid.uuid4(),
        id=uuid.uuid4(),
        agent_state="AWAITING_SECOND_APPROVAL",
        state_metadata={"challenge_id": str(uuid.uuid4())},
    )
    assert service._recover_missing_confirmation(conversation)
    assert conversation.agent_state == "CART_EDITING"
    assert conversation.state_metadata == {"confirmation_recovery_required": True}


@pytest.mark.asyncio
async def test_lost_confirmation_requires_fresh_preview_before_approval() -> None:
    from app.agent.orchestrator import AgentOrchestrator

    agent = AgentOrchestrator.__new__(AgentOrchestrator)
    agent._mcp_client = SimpleNamespace(call_tool=AsyncMock())
    conversation = SimpleNamespace(
        id=uuid.uuid4(),
        agent_state="CART_EDITING",
        state_metadata={"confirmation_recovery_required": True},
    )
    events = [
        entry
        async for entry in agent.run_turn(
            principal=SimpleNamespace(user_id=uuid.uuid4()),
            conversation=conversation,
            profile=None,
            history=[],
            user_text="yes",
            explicit_confirm=True,
            explicit_decline=False,
            mcp_bearer_token="unused",
            usage_sink=[],
        )
    ]
    assert any(
        kind == "final" and "fresh preview" in body["assistant_text"] for kind, body in events
    )
    agent._mcp_client.call_tool.assert_not_awaited()


@pytest.mark.asyncio
async def test_declining_second_approval_clears_state_without_placing() -> None:
    from app.agent.orchestrator import AgentOrchestrator

    agent = AgentOrchestrator.__new__(AgentOrchestrator)
    agent._secret_store = ConfirmationSecretStore()
    agent._mcp_client = SimpleNamespace(call_tool=AsyncMock())
    conversation = SimpleNamespace(
        id=uuid.uuid4(), agent_state="AWAITING_SECOND_APPROVAL", state_metadata={}
    )
    events = [
        entry
        async for entry in agent.run_turn(
            principal=SimpleNamespace(user_id=uuid.uuid4()),
            conversation=conversation,
            profile=None,
            history=[],
            user_text="no",
            explicit_confirm=False,
            explicit_decline=True,
            mcp_bearer_token="unused",
            usage_sink=[],
        )
    ]
    assert any(kind == "final" and body["agent_state"] == "CART_EDITING" for kind, body in events)
    agent._mcp_client.call_tool.assert_not_awaited()


@pytest.mark.asyncio
async def test_explicit_confirm_with_modification_never_places_order() -> None:
    from datetime import UTC, datetime, timedelta

    from app.agent.orchestrator import AgentOrchestrator
    from app.agent.schemas import StoredConfirmationSecret

    user_id, conversation_id = uuid.uuid4(), uuid.uuid4()
    agent = AgentOrchestrator.__new__(AgentOrchestrator)
    agent._secret_store = ConfirmationSecretStore()
    agent._secret_store.put(
        StoredConfirmationSecret(
            user_id=user_id,
            conversation_id=conversation_id,
            confirmation_id="test-secret",
            second_confirmation_id=None,
            challenge_id=None,
            cart_version=1,
            total_paise=10000,
            requires_additional_approval=False,
            expires_at=datetime.now(UTC) + timedelta(minutes=5),
        )
    )
    agent._mcp_client = SimpleNamespace(call_tool=AsyncMock())
    events = [
        event
        async for event in agent.run_turn(
            principal=SimpleNamespace(user_id=user_id),
            conversation=SimpleNamespace(
                id=conversation_id, agent_state="AWAITING_CONFIRMATION", state_metadata={}
            ),
            profile=None,
            history=[],
            user_text="Yes, but without sesame",
            explicit_confirm=True,
            explicit_decline=False,
            mcp_bearer_token="unused",
            usage_sink=[],
        )
    ]
    agent._mcp_client.call_tool.assert_not_awaited()
    assert any(
        kind == "final" and body["agent_state"] == "AWAITING_CONFIRMATION" for kind, body in events
    )


@pytest.mark.asyncio
async def test_unverifiable_sesame_restriction_blocks_later_confirmation() -> None:
    from app.agent.orchestrator import AgentOrchestrator

    agent = AgentOrchestrator.__new__(AgentOrchestrator)
    agent._mcp_client = SimpleNamespace(call_tool=AsyncMock())
    user_id, conversation_id = uuid.uuid4(), uuid.uuid4()
    conv = SimpleNamespace(
        id=conversation_id, agent_state="AWAITING_CONFIRMATION", state_metadata={}
    )

    async def turn(text: str, confirm: bool) -> dict:
        events = [
            event
            async for event in agent.run_turn(
                principal=SimpleNamespace(user_id=user_id),
                conversation=conv,
                profile=None,
                history=[],
                user_text=text,
                explicit_confirm=confirm,
                explicit_decline=False,
                mcp_bearer_token="unused",
                usage_sink=[],
            )
        ]
        return next(body for kind, body in events if kind == "final")

    first = await turn("Please make it sesame-free", False)
    conv.state_metadata = first["state_metadata"]
    await turn("yes", True)
    agent._mcp_client.call_tool.assert_not_awaited()


@pytest.mark.asyncio
async def test_sesame_guard_blocks_conflicting_confirmation_flags() -> None:
    from app.agent.orchestrator import AgentOrchestrator

    agent = AgentOrchestrator.__new__(AgentOrchestrator)
    agent._mcp_client = SimpleNamespace(call_tool=AsyncMock())
    events = [
        event
        async for event in agent.run_turn(
            principal=SimpleNamespace(user_id=uuid.uuid4()),
            conversation=SimpleNamespace(
                id=uuid.uuid4(),
                agent_state="AWAITING_CONFIRMATION",
                state_metadata={"unverifiable_sesame": True},
            ),
            profile=None,
            history=[],
            user_text="yes",
            explicit_confirm=True,
            explicit_decline=True,
            mcp_bearer_token="unused",
            usage_sink=[],
        )
    ]
    agent._mcp_client.call_tool.assert_not_awaited()
    assert any(
        kind == "final" and "cannot verify" in body["assistant_text"] for kind, body in events
    )


@pytest.mark.asyncio
async def test_saved_address_confirmation_missing_address_id_fails_closed() -> None:
    from datetime import UTC, datetime, timedelta

    from app.modules.checkout.exceptions import ConfirmationInvalidatedError
    from app.modules.checkout.schemas import PlaceOrderRequest
    from app.modules.checkout.service import CheckoutService

    user_id, cart_id = uuid.uuid4(), uuid.uuid4()
    conf = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=user_id,
        cart_id=cart_id,
        restaurant_id="R001",
        cart_version=1,
        consumed_at=None,
        invalidated_at=None,
        approval_stage="INITIAL_PENDING",
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        delivery_snapshot={"source": "default_address", "city": "Bengaluru", "address_id": None},
    )
    cart = SimpleNamespace(id=cart_id, restaurant_id="R001", version=1)
    svc = CheckoutService.__new__(CheckoutService)
    svc._cart_repo = SimpleNamespace(
        lock_user_row=AsyncMock(),
        get_active_cart=AsyncMock(return_value=cart),
    )
    svc._checkout_repo = SimpleNamespace(
        get_idempotent_order=AsyncMock(return_value=None),
        get_confirmation_by_digest=AsyncMock(return_value=conf),
    )
    principal = SimpleNamespace(user_id=user_id)
    with pytest.raises(ConfirmationInvalidatedError, match="missing from checkout confirmation"):
        await svc.place_order(
            principal=principal,
            payload=PlaceOrderRequest(
                confirmation_id="secret_confirmation_12345", idempotency_key="idem-1"
            ),
        )
