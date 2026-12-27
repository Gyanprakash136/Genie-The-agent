"""Focused customer-facing response and reference regressions."""

from app.agent.responses import render_recommendations_response
from app.mcp.schemas import SearchRestaurantsOutput


def test_recommendations_do_not_expose_catalogue_identifiers() -> None:
    result = SearchRestaurantsOutput.model_validate(
        {
            "city": "Pune",
            "total_matches": 1,
            "warnings": [],
            "results": [
                {
                    "dish_id": "D0001",
                    "dish_name": "Dish",
                    "restaurant_id": "R001",
                    "restaurant_name": "Kitchen",
                    "cuisine": "Indian",
                    "is_open": True,
                    "restaurant_rating": 4.0,
                    "dish_rating": 4.5,
                    "price_paise": 12300,
                    "price_inr": 123.0,
                    "dietary_category": "veg",
                    "is_jain_friendly": True,
                    "declared_allergens": [],
                    "spice_level": 2,
                    "prep_time_minutes": 10,
                    "estimated_eta_minutes": 20,
                    "reasons": [],
                }
            ],
        }
    )
    text = render_recommendations_response(result)
    assert "matching options" in text and "₹123.00" not in text
    assert "D0001" not in text and "R001" not in text


def test_ordinal_and_menu_reference_phrases() -> None:
    from app.agent.references import explicit_add_reference, explicit_menu_reference

    assert explicit_add_reference("i want to order 1st one") == 0
    assert explicit_add_reference("order the 2nd one") == 1
    assert explicit_add_reference("Add the first one") == 0
    assert explicit_add_reference("please add 2 portions of the 3rd option") == 2
    assert explicit_menu_reference("show me the menu") == -1
    assert explicit_menu_reference("show me the 1st restaurant's menu") == 0


def test_ordinal_reference_is_bounded_and_expires() -> None:
    from datetime import UTC, datetime, timedelta

    from app.agent.references import explicit_add_reference, resolve_reference

    now = datetime.now(UTC)
    evidence = {
        "created_at": now.isoformat(),
        "items": [{"dish_id": "D0001", "restaurant_id": "R001"}],
    }
    assert explicit_add_reference("Add the first one") == 0
    assert explicit_add_reference("Add the first one, but no peanuts") is None
    assert explicit_add_reference("the first one") is None
    assert resolve_reference(evidence, 0, now=now)["dish_id"] == "D0001"
    assert resolve_reference(evidence, 1, now=now) is None
    assert resolve_reference(evidence, 0, now=now + timedelta(minutes=11)) is None


def test_restaurant_reference_requires_an_unambiguous_current_set() -> None:
    from datetime import UTC, datetime, timedelta

    from app.agent.references import explicit_menu_reference, resolve_restaurant_reference

    now = datetime.now(UTC)
    evidence = {
        "created_at": now.isoformat(),
        "items": [
            {"dish_id": "D0001", "restaurant_id": "R001"},
            {"dish_id": "D0002", "restaurant_id": "R001"},
            {"dish_id": "D0003", "restaurant_id": "R002"},
        ],
    }
    assert explicit_menu_reference("Show me its menu") == -1
    assert resolve_restaurant_reference(evidence, -1, now=now) is None
    assert explicit_menu_reference("Show the second restaurant's menu") == 1
    assert resolve_restaurant_reference(evidence, 1, now=now) == "R002"
    assert resolve_restaurant_reference(evidence, 1, now=now + timedelta(minutes=11)) is None


def test_group_follow_up_recognizes_sweets_as_dessert() -> None:
    from app.modules.search.taxonomy import extract_requested_category_from_text

    assert extract_requested_category_from_text("Traditional sweets under ₹3000") == "dessert"


def test_group_unit_price_ceiling_respects_strict_paise_boundaries() -> None:
    from app.infrastructure.database.enums import PriceComparison
    from app.modules.search.service import unit_price_ceiling

    assert unit_price_ceiling(30000, 3, PriceComparison.LT) == 9999
    assert unit_price_ceiling(30000, 3, PriceComparison.LTE) == 10000
    assert unit_price_ceiling(0, 2, PriceComparison.LT) == -1


def test_explicit_portions_are_not_inferred_from_people() -> None:
    from app.agent.references import explicit_search_portions

    assert explicit_search_portions("17 portions of rasmalai") == 17
    assert explicit_search_portions("desserts for 17 people") is None
    assert explicit_search_portions("not 17 portions") is None


async def test_search_does_not_accept_model_invented_group_quantity() -> None:
    import uuid
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.infrastructure.llm.schemas import LLMToolCall

    from tests.unit.test_audit_closure import agent_for, response

    call = LLMToolCall(
        id="search",
        name="search_restaurants",
        arguments_json="{}",
        parsed_arguments={"dish_name": "dessert", "quantity": 17},
    )
    agent = agent_for([response("", [call])])
    agent._executor = SimpleNamespace(execute=AsyncMock())
    conv = SimpleNamespace(id=uuid.uuid4(), agent_state="RECOMMENDING", state_metadata={})
    events = await _run_reference_turn(agent, conv, "Desserts for 17 people")
    assert agent._executor.execute.await_count == 0
    assert any(
        kind == "final" and "How many portions" in body["assistant_text"] for kind, body in events
    )


async def test_group_headcount_cannot_be_used_as_an_add_quantity() -> None:
    import uuid
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.infrastructure.llm.schemas import LLMToolCall

    from tests.unit.test_audit_closure import agent_for, response

    call = LLMToolCall(
        id="add",
        name="add_to_cart",
        arguments_json="{}",
        parsed_arguments={"dish_id": "D0001", "quantity": 17},
    )
    agent = agent_for([response("", [call])])
    agent._executor = SimpleNamespace(execute=AsyncMock())
    conversation = SimpleNamespace(id=uuid.uuid4(), agent_state="RECOMMENDING", state_metadata={})
    events = await _run_reference_turn(
        agent,
        conversation,
        "Add that dessert",
        [SimpleNamespace(role="user", content="Desserts for 17 people")],
    )
    agent._executor.execute.assert_not_awaited()
    assert any(
        kind == "final" and "How many portions" in body["assistant_text"] for kind, body in events
    )


def test_conversation_titles_use_content_without_obvious_secrets() -> None:
    from app.agent.service import conversation_title

    assert conversation_title("Desserts for 17 people") == "Desserts for 17 people"
    assert conversation_title("Bearer example-secret-value") == "Food conversation"
    assert conversation_title("Dinner for me@example.com") == "Food conversation"


async def test_group_dessert_follow_up_has_relevant_clarification() -> None:
    import uuid
    from types import SimpleNamespace

    from tests.unit.test_audit_closure import agent_for, response

    agent = agent_for([response("", [])])
    conv = SimpleNamespace(id=uuid.uuid4(), agent_state="RECOMMENDING", state_metadata={})
    history = [SimpleNamespace(role="user", content="Desserts for 17 people")]
    events = await _run_reference_turn(agent, conv, "Traditional sweets", history)
    assert any(
        kind == "final"
        and "dessert" in body["assistant_text"]
        and "group" in body["assistant_text"]
        for kind, body in events
    )


async def _run_reference_turn(agent, conversation, text: str, history=None):
    import uuid
    from types import SimpleNamespace

    return [
        event
        async for event in agent.run_turn(
            principal=SimpleNamespace(user_id=uuid.uuid4()),
            conversation=conversation,
            profile=None,
            history=history or [],
            user_text=text,
            explicit_confirm=False,
            explicit_decline=False,
            mcp_bearer_token="unused",
            usage_sink=[],
        )
    ]


async def test_add_first_rechecks_menu_before_mutation() -> None:
    import uuid
    from datetime import UTC, datetime
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.infrastructure.mcp.client import MCPCallOutcome

    from tests.unit.test_audit_closure import agent_for

    agent = agent_for([])
    menu = {
        "restaurant_id": "R001",
        "restaurant_name": "Kitchen",
        "city": "Pune",
        "cuisine": "Indian",
        "is_open": True,
        "rating": 4.0,
        "estimated_eta_minutes": None,
        "total_items": 1,
        "items": [
            {
                "dish_id": "D0001",
                "name": "Dish",
                "price_paise": 12300,
                "price_inr": 123.0,
                "dietary_category": "veg",
                "is_jain_friendly": True,
                "declared_allergens": [],
                "spice_level": 2,
                "prep_time_minutes": 10,
                "rating": 4.0,
                "is_available": True,
            }
        ],
    }
    cart = {"items": [{"dish_id": "D0001", "quantity": 1}]}
    agent._executor = SimpleNamespace(
        execute=AsyncMock(
            side_effect=[
                (MCPCallOutcome(tool_name="get_menu", is_error=False, data=menu), menu),
                (MCPCallOutcome(tool_name="add_to_cart", is_error=False, data=cart), cart),
            ]
        )
    )
    conversation = SimpleNamespace(
        id=uuid.uuid4(),
        agent_state="RECOMMENDING",
        state_metadata={
            "recommendation_refs": {
                "created_at": datetime.now(UTC).isoformat(),
                "items": [
                    {"dish_id": "D0001", "restaurant_id": "R001"},
                ],
            },
        },
    )
    events = await _run_reference_turn(agent, conversation, "Add the first one")
    calls = agent._executor.execute.await_args_list
    assert [c.kwargs["tool_name"] for c in calls] == ["get_menu", "add_to_cart"]
    assert calls[1].kwargs["arguments"] == {"dish_id": "D0001", "quantity": 1}
    assert any(kind == "final" and "Dish" in body["assistant_text"] for kind, body in events)

    agent._executor.execute.reset_mock(side_effect=True)
    agent._executor.execute.side_effect = [
        (MCPCallOutcome(tool_name="get_menu", is_error=False, data=menu), menu),
        (MCPCallOutcome(tool_name="add_to_cart", is_error=False, data=cart), cart),
    ]
    conversation.state_metadata["pending_portion_reference"] = 0
    events = await _run_reference_turn(agent, conversation, "17 portions")
    assert agent._executor.execute.await_args_list[1].kwargs["arguments"]["quantity"] == 17
    assert any(kind == "final" and "17 portion" in body["assistant_text"] for kind, body in events)


async def test_stale_or_group_reference_never_mutates_cart() -> None:
    import uuid
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from tests.unit.test_audit_closure import agent_for

    agent = agent_for([])
    agent._executor = SimpleNamespace(execute=AsyncMock())
    conv = SimpleNamespace(
        id=uuid.uuid4(),
        agent_state="RECOMMENDING",
        state_metadata={
            "recommendation_refs": {
                "created_at": (datetime.now(UTC) - timedelta(minutes=11)).isoformat(),
                "items": [{"dish_id": "D0001", "restaurant_id": "R001"}],
            },
        },
    )
    await _run_reference_turn(agent, conv, "Add the first one")
    assert agent._executor.execute.await_count == 0
    conv.state_metadata["recommendation_refs"]["created_at"] = datetime.now(UTC).isoformat()
    history = [SimpleNamespace(role="user", content="Desserts for 17 people")]
    events = await _run_reference_turn(agent, conv, "Add the first one", history)
    assert agent._executor.execute.await_count == 0
    assert any(
        kind == "final" and "How many portions" in body["assistant_text"] for kind, body in events
    )
    final = next(body for kind, body in events if kind == "final")
    assert final["state_metadata"]["pending_portion_reference"] == 0


async def test_portion_count_without_pending_selection_does_not_choose_a_dish() -> None:
    import uuid
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from tests.unit.test_audit_closure import agent_for

    agent = agent_for([])
    agent._executor = SimpleNamespace(execute=AsyncMock())
    conv = SimpleNamespace(id=uuid.uuid4(), agent_state="RECOMMENDING", state_metadata={})
    events = await _run_reference_turn(agent, conv, "17 portions")
    assert agent._executor.execute.await_count == 0
    assert any(kind == "final" and "Which dish" in body["assistant_text"] for kind, body in events)


async def test_replacement_does_not_remove_existing_item_first() -> None:
    import uuid
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.infrastructure.llm.schemas import LLMToolCall

    from tests.unit.test_audit_closure import agent_for, response

    removal = LLMToolCall(
        id="call", name="remove_from_cart", arguments_json="{}", parsed_arguments={}
    )
    agent = agent_for([response("", [removal])])
    agent._executor = SimpleNamespace(execute=AsyncMock())
    conv = SimpleNamespace(id=uuid.uuid4(), agent_state="CART_EDITING", state_metadata={})
    events = await _run_reference_turn(agent, conv, "Replace it with another option")
    assert agent._executor.execute.await_count == 0
    assert any(kind == "final" and "original" in body["assistant_text"] for kind, body in events)


async def test_replacement_failure_reports_both_items_may_remain() -> None:
    import uuid
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.infrastructure.llm.schemas import LLMToolCall
    from app.infrastructure.mcp.client import MCPCallOutcome

    from tests.unit.test_audit_closure import agent_for, response

    calls = [
        LLMToolCall(
            id="a", name="add_to_cart", arguments_json="{}", parsed_arguments={"dish_id": "D0002"}
        ),
        LLMToolCall(
            id="b",
            name="remove_from_cart",
            arguments_json="{}",
            parsed_arguments={"item_or_dish_id": "D0001"},
        ),
    ]
    agent = agent_for([response("", calls)])
    added = {"cart_version": 8, "items": []}
    agent._executor = SimpleNamespace(
        execute=AsyncMock(
            side_effect=[
                (MCPCallOutcome(tool_name="add_to_cart", is_error=False, data=added), added),
                (
                    MCPCallOutcome(
                        tool_name="remove_from_cart", is_error=True, data={}, error_code="CONFLICT"
                    ),
                    {},
                ),
            ]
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
            user_text="Replace it with another option",
            explicit_confirm=False,
            explicit_decline=False,
            mcp_bearer_token="unused",
            usage_sink=[],
            cart_summary={"items": [{"item_id": "old", "dish_id": "D0001"}]},
        )
    ]
    assert (
        agent._executor.execute.await_args_list[1].kwargs["arguments"]["expected_cart_version"] == 8
    )
    assert any(
        kind == "final" and "couldn't remove the original" in body["assistant_text"]
        for kind, body in events
    )
