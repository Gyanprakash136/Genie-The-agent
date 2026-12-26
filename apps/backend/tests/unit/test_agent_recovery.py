"""Regression cases for the conversational guard."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.infrastructure.llm.schemas import LLMToolCall
from app.infrastructure.mcp.client import MCPCallOutcome

from tests.unit.test_audit_closure import agent_for, events_for, response


@pytest.mark.asyncio
async def test_specific_safe_clarification_is_preserved() -> None:
    events = await events_for(agent_for([response("Which cuisine would you prefer?", [])]))
    assert "Which cuisine would you prefer?" in str(events)


@pytest.mark.asyncio
async def test_cart_response_is_grounded_in_tool_result() -> None:
    call = LLMToolCall(id="1", name="view_cart", arguments_json="{}", parsed_arguments={})
    agent = agent_for([response("", [call]), response("Here is your cart.", [])])
    data = {"items": [], "total_paise": 0}
    outcome = MCPCallOutcome(tool_name="view_cart", is_error=False, data=data)
    agent._executor = SimpleNamespace(execute=AsyncMock(return_value=(outcome, data)))
    events = await events_for(agent)
    assert "cart is empty" in str(events).lower()


def test_recognizes_explicit_allergen_budget_and_eta() -> None:
    from app.agent.constraint_guard import extract_explicit_constraints

    result = extract_explicit_constraints("Vegetarian, no peanuts, under ₹300 within 30 minutes")
    assert result.clarification is None
    assert result.constraints == {
        "diet": "veg",
        "additional_allergens": ["peanut"],
        "max_budget_inr": 300,
        "price_comparison": "lt",
        "max_eta_minutes": 30,
    }


def test_unclear_allergy_requires_clarification() -> None:
    from app.agent.constraint_guard import extract_explicit_constraints

    assert extract_explicit_constraints("I am allergic to sesame").clarification is not None
    assert extract_explicit_constraints("I am not allergic to peanuts").clarification is not None


@pytest.mark.asyncio
async def test_explicit_restrictions_are_sent_before_model_search() -> None:
    import uuid

    call = LLMToolCall(id="1", name="search_restaurants", arguments_json="{}", parsed_arguments={})
    agent = agent_for([response("", [call]), response("No results.", [])])
    data = {"city": "Pune", "total_matches": 0, "results": [], "warnings": []}
    agent._executor = SimpleNamespace(
        execute=AsyncMock(
            side_effect=[
                (MCPCallOutcome(tool_name="set_order_constraints", is_error=False, data={}), {}),
                (MCPCallOutcome(tool_name="search_restaurants", is_error=False, data=data), data),
                (MCPCallOutcome(tool_name="search_restaurants", is_error=False, data=data), data),
            ]
        )
    )
    _events = [
        event
        async for event in agent.run_turn(
            principal=SimpleNamespace(user_id=uuid.uuid4()),
            conversation=SimpleNamespace(id=uuid.uuid4(), agent_state="IDLE", state_metadata={}),
            profile=None,
            history=[],
            user_text="Without peanuts, under ₹300",
            explicit_confirm=False,
            explicit_decline=False,
            mcp_bearer_token="unused",
            usage_sink=[],
        )
    ]
    calls = agent._executor.execute.await_args_list
    assert calls[0].kwargs["tool_name"] == "set_order_constraints"
    assert calls[0].kwargs["arguments"]["additional_allergens"] == ["peanut"]
    assert calls[0].kwargs["arguments"]["price_comparison"] == "lt"
    assert calls[1].kwargs["tool_name"] == "search_restaurants"


def test_unsupported_compound_allergy_is_not_silently_dropped() -> None:
    from app.agent.constraint_guard import extract_explicit_constraints

    assert extract_explicit_constraints("allergic to peanuts and sesame").clarification
    assert extract_explicit_constraints("allergic to sesame and peanuts").clarification
    assert extract_explicit_constraints("without sesame").clarification
    assert extract_explicit_constraints("within 30 minutes").constraints == {"max_eta_minutes": 30}


def test_menu_and_tracking_are_rendered_from_typed_tool_data() -> None:
    from app.agent.responses import ResponseKind, render_tool_response

    menu = {
        "restaurant_id": "R001",
        "restaurant_name": "Test Kitchen",
        "city": "Pune",
        "cuisine": "Indian",
        "is_open": True,
        "rating": 4.0,
        "estimated_eta_minutes": None,
        "total_items": 1,
        "items": [
            {
                "dish_id": "D0001",
                "name": "Test Dish",
                "price_paise": 12550,
                "price_inr": 125.5,
                "dietary_category": "veg",
                "is_jain_friendly": False,
                "declared_allergens": [],
                "spice_level": 1,
                "prep_time_minutes": 10,
                "rating": 4.0,
                "is_available": True,
            }
        ],
    }
    rendered = render_tool_response("get_menu", menu)
    assert rendered is not None and rendered.kind == ResponseKind.MENU
    assert "Test Dish (D0001): ₹125.50" in rendered.text
    bad = render_tool_response("track_order", {"status": "made up"})
    assert bad is not None and bad.kind == ResponseKind.RECOVERABLE_ERROR
