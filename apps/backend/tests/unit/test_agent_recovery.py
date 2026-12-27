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


@pytest.mark.asyncio
async def test_cart_mutation_confirms_verified_quantity() -> None:
    import uuid

    call = LLMToolCall(id="1", name="update_cart_item", arguments_json="{}", parsed_arguments={})
    agent = agent_for([response("", [call]), response("I changed it.", [])])
    data = {
        "cart_id": str(uuid.uuid4()),
        "cart_version": 2,
        "status": "active",
        "restaurant_id": "R001",
        "restaurant_name": "Test restaurant",
        "items": [
            {
                "item_id": str(uuid.uuid4()),
                "dish_id": "D0001",
                "dish_name": "Test dish",
                "quantity": 2,
                "unit_price_paise": 10000,
                "line_total_paise": 20000,
                "is_eligible": True,
            }
        ],
        "subtotal_paise": 20000,
        "total_paise": 20000,
        "estimated_eta_minutes": 25,
        "is_valid_for_checkout": True,
        "invalid_item_ids": [],
        "requires_additional_approval": False,
        "effective_diet": "veg",
        "effective_allergens": [],
        "max_budget_paise": None,
        "warnings": [],
    }
    outcome = MCPCallOutcome(tool_name="update_cart_item", is_error=False, data=data)
    agent._executor = SimpleNamespace(execute=AsyncMock(return_value=(outcome, data)))
    events = await events_for(agent)
    assert "2 x Test dish" in str(events)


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


def test_scenario_1_no_peanuts_comma_i_am_vegetarian_parses_cleanly() -> None:
    from app.agent.constraint_guard import extract_explicit_constraints

    prompt = (
        "order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian"
    )
    result = extract_explicit_constraints(prompt)
    assert result.clarification is None
    assert result.constraints == {
        "diet": "veg",
        "additional_allergens": ["peanut"],
        "max_budget_inr": 300.0,
        "price_comparison": "lt",
        "max_eta_minutes": 30,
    }


def test_multiple_allergens_and_ambiguous_conjunction_handling() -> None:
    from app.agent.constraint_guard import extract_explicit_constraints

    ok = extract_explicit_constraints("no peanuts and no dairy, veg under 400")
    assert ok.clarification is None
    assert ok.constraints["additional_allergens"] == ["dairy", "peanut"]
    assert ok.constraints["diet"] == "veg"

    ambig = extract_explicit_constraints("no peanuts and mustard")
    assert ambig.clarification is not None


@pytest.mark.asyncio
async def test_initial_ambiguous_something_nice_asks_clarification() -> None:
    import uuid

    agent = agent_for([response("Here are dishes", [])])
    events = [
        ev
        async for ev in agent.run_turn(
            principal=SimpleNamespace(user_id=uuid.uuid4()),
            conversation=SimpleNamespace(id=uuid.uuid4(), agent_state="IDLE", state_metadata={}),
            profile=None,
            history=[],
            user_text="something nice",
            explicit_confirm=False,
            explicit_decline=False,
            mcp_bearer_token="tok",
            usage_sink=[],
        )
    ]
    assert "What cuisine or dish are you in the mood for?" in str(events)
    assert "AWAITING_CLARIFICATION" in str(events)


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
    assert "Test Dish: ₹125.50" in rendered.text
    bad = render_tool_response("track_order", {"status": "made up"})
    assert bad is not None and bad.kind == ResponseKind.RECOVERABLE_ERROR


@pytest.mark.parametrize(
    "message",
    [
        "Find sesame-free food under ₹300",
        "No sesame please",
        "without til",
        "I am allergic to sesame",
    ],
)
def test_unsupported_sesame_restriction_fails_closed(message: str) -> None:
    from app.agent.constraint_guard import extract_explicit_constraints

    result = extract_explicit_constraints(message)
    assert result.clarification and "cannot verify" in result.clarification.lower()


@pytest.mark.asyncio
async def test_vague_first_request_asks_before_search() -> None:
    import uuid

    agent = agent_for([response("Suggested dish", [])])
    events = [
        event
        async for event in agent.run_turn(
            principal=SimpleNamespace(user_id=uuid.uuid4()),
            conversation=SimpleNamespace(id=uuid.uuid4(), agent_state="IDLE", state_metadata={}),
            profile=None,
            history=[],
            user_text="I want something to eat.",
            explicit_confirm=False,
            explicit_decline=False,
            mcp_bearer_token="unused",
            usage_sink=[],
        )
    ]
    assert any(
        kind == "final" and body["agent_state"] == "AWAITING_CLARIFICATION" for kind, body in events
    )
    assert "What cuisine or dish" in str(events)
    agent._llm.generate.assert_not_awaited()


def test_initial_clarification_gate_does_not_catch_specific_intents() -> None:
    from app.agent.constraint_guard import needs_initial_food_clarification

    assert needs_initial_food_clarification("I want something to eat.")
    assert not needs_initial_food_clarification("I want spicy vegetarian food under ₹300")
    assert not needs_initial_food_clarification("Show me the restaurant menu")
    assert not needs_initial_food_clarification("Make it two")


@pytest.mark.asyncio
async def test_ungrounded_restaurant_availability_is_not_presented_as_fact() -> None:
    agent = agent_for([response("Golden Terrace is open and serves excellent vegan meals.", [])])
    events = await events_for(agent)
    assert "Golden Terrace" not in str(events)
    assert "verified dishes" in str(events)


def test_cart_summary_injected_in_llm_context_and_replacement_rule_present() -> None:
    from app.agent.context_builder import GENIE_SYSTEM_PROMPT, build_llm_messages
    from app.agent.tool_registry import AgentState

    messages = build_llm_messages(
        profile=None,
        agent_state=AgentState.CART_EDITING,
        state_metadata={},
        history=[],
        user_message="replace paneer tikka with dal fry",
        cart_summary={
            "cart_id": "cart-123",
            "cart_version": 2,
            "restaurant_id": "R001",
            "items": [
                {
                    "item_id": "item-1",
                    "dish_id": "D0001",
                    "dish_name": "Paneer Tikka",
                    "quantity": 2,
                }
            ],
        },
    )
    sys_content = messages[0].content
    assert "cart_id=cart-123" in sys_content
    assert "dish_id=D0001" in sys_content
    assert "item_id=item-1" in sys_content
    assert "qty=2" in sys_content
    assert "remove_from_cart" in GENIE_SYSTEM_PROMPT


def test_cart_mutation_tools_permitted_in_idle_and_recommending_states() -> None:
    from app.agent.tool_registry import AgentState, is_tool_permitted

    for state in (AgentState.IDLE, AgentState.UNDERSTANDING, AgentState.RECOMMENDING):
        assert is_tool_permitted("update_cart_item", state)
        assert is_tool_permitted("remove_from_cart", state)


@pytest.mark.asyncio
async def test_orchestrator_propagates_dessert_category_when_llm_omits_dish_name() -> None:
    import uuid

    tc = LLMToolCall(
        id="tc-1",
        name="search_restaurants",
        arguments_json='{"params": {"max_price": 150}}',
        parsed_arguments={"params": {"max_price": 150}},
    )
    agent = agent_for([response("", [tc]), response("Found desserts.", [])])
    executed_calls: list[tuple[str, dict]] = []

    async def capture_exec(**kwargs):  # type: ignore[no-untyped-def]
        executed_calls.append((kwargs["tool_name"], kwargs["arguments"]))
        outcome = MCPCallOutcome(
            tool_name=kwargs["tool_name"],
            is_error=False,
            data={"items": [], "total_eligible": 0},
        )
        return outcome, {"items": [], "total_eligible": 0}

    agent._executor = SimpleNamespace(execute=AsyncMock(side_effect=capture_exec))
    _ = [
        e
        async for e in agent.run_turn(
            principal=SimpleNamespace(user_id=uuid.uuid4()),
            conversation=SimpleNamespace(id=uuid.uuid4(), agent_state="IDLE", state_metadata={}),
            profile=None,
            history=[],
            user_text="a dessert under 150",
            explicit_confirm=False,
            explicit_decline=False,
            mcp_bearer_token="unused",
            usage_sink=[],
        )
    ]
    search_calls = [args for name, args in executed_calls if name == "search_restaurants"]
    assert search_calls and search_calls[0]["params"]["dish_name"] == "dessert"
