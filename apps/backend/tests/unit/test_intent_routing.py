"""Regressions for explicit, low-risk conversational routes."""

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.infrastructure.mcp.client import MCPCallOutcome

from tests.unit.test_audit_closure import agent_for


@pytest.mark.asyncio
async def test_three_portion_search_does_not_depend_on_model_tool_selection() -> None:
    agent = agent_for([])
    search = {"city": "Bengaluru", "total_matches": 0, "results": [], "warnings": []}
    agent._executor = SimpleNamespace(
        execute=AsyncMock(
            side_effect=[
                (MCPCallOutcome(tool_name="set_order_constraints", is_error=False, data={}), {}),
                (
                    MCPCallOutcome(tool_name="search_restaurants", is_error=False, data=search),
                    search,
                ),
            ]
        )
    )
    events = [
        event
        async for event in agent.run_turn(
            principal=SimpleNamespace(user_id=uuid.uuid4()),
            conversation=SimpleNamespace(id=uuid.uuid4(), agent_state="IDLE", state_metadata={}),
            profile=None,
            history=[],
            user_text="Find 3 portions of vegetarian food under ₹300, no peanuts",
            explicit_confirm=False,
            explicit_decline=False,
            mcp_bearer_token="unused",
            usage_sink=[],
        )
    ]
    calls = agent._executor.execute.await_args_list
    assert [call.kwargs["tool_name"] for call in calls] == [
        "set_order_constraints",
        "search_restaurants",
    ]
    assert calls[1].kwargs["arguments"]["quantity"] == 3
    assert any(
        kind == "final" and "couldn't find" in body["assistant_text"] for kind, body in events
    )


def test_ambiguous_or_unrecognized_requests_are_not_forced_into_search() -> None:
    from app.agent.intent import resolve_intent

    assert resolve_intent("Something nice").name == "CLARIFICATION"
    assert resolve_intent("Make it two").name == "DEFER"
    assert resolve_intent("Find 3 portions of chicken and mango curry").name == "DEFER"
    assert (
        resolve_intent("Find three portions of vegetarian rasmalai under 500").name
        == "FOOD_DISCOVERY"
    )


def test_preview_renders_verified_items_and_approval_warning() -> None:
    from app.agent.responses import render_checkout_preview

    data = {
        "items": [
            {
                "item_id": str(uuid.uuid4()),
                "dish_id": "D0001",
                "dish_name": "Dessert",
                "quantity": 2,
                "unit_price_paise": 100050,
                "line_total_paise": 200100,
                "is_eligible": True,
            }
        ],
        "total_paise": 200100,
        "requires_additional_approval": True,
        "warnings": ["Delivery estimate may change"],
    }
    text = render_checkout_preview(data)
    assert text is not None
    assert "2 x Dessert" in text and "₹2001.00" in text
    assert "separate second approval" in text and "Delivery estimate" in text


@pytest.mark.asyncio
async def test_checkout_review_previews_without_placing() -> None:
    agent = agent_for([])
    data = {
        "cart_id": str(uuid.uuid4()),
        "cart_version": 1,
        "total_paise": 200001,
        "requires_additional_approval": True,
        "items": [],
    }
    agent._executor = SimpleNamespace(
        execute=AsyncMock(
            return_value=(
                MCPCallOutcome(tool_name="preview_order", is_error=False, data=data),
                data,
            )
        )
    )
    events = [
        event
        async for event in agent.run_turn(
            principal=SimpleNamespace(user_id=uuid.uuid4()),
            conversation=SimpleNamespace(
                id=uuid.uuid4(), agent_state="CART_EDITING", state_metadata={}
            ),
            profile=None,
            history=[],
            user_text="Review my order",
            explicit_confirm=False,
            explicit_decline=False,
            mcp_bearer_token="unused",
            usage_sink=[],
        )
    ]
    assert agent._executor.execute.await_count == 1
    assert agent._executor.execute.await_args.kwargs["tool_name"] == "preview_order"
    assert any(
        kind == "event" and body["event_type"] == "checkout_preview" for kind, body in events
    )
    assert any(
        kind == "final" and body["agent_state"] == "AWAITING_CONFIRMATION" for kind, body in events
    )
