"""Runner tests use a mocked HTTP service, not a live evaluation."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import httpx
import pytest

PATH = Path(__file__).resolve().parents[4] / "evals" / "run_agent.py"
spec = importlib.util.spec_from_file_location("twiggy_eval_runner", PATH)
assert spec and spec.loader
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


@pytest.mark.asyncio
async def test_runner_uses_fresh_identity_and_does_not_claim_semantic_success() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/eval/token":
            return httpx.Response(200, json={"token": "test-token"})
        if request.url.path == "/api/chat/conversations":
            return httpx.Response(201, json={"conversation_id": "test"})
        if request.url.path.endswith("/messages"):
            events = [
                {"event_type": "turn_completed", "payload": {}},
            ]
            return httpx.Response(200, text="".join(f"data: {json.dumps(e)}\n\n" for e in events))
        if request.url.path == "/api/cart":
            return httpx.Response(200, json={"items": [], "effective_constraints": None})
        if request.url.path == "/api/orders":
            return httpx.Response(200, json={"orders": []})
        return httpx.Response(404)

    scenario = {
        "id": 1,
        "profile": {"diet": "veg", "allergens": [], "city": "Pune"},
        "text": "hello",
        "expect": {"diet_ok": True},
    }
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        result = await runner.scenario_run(client, "http://test", scenario, False)
    assert result["status"] == "completed_requires_review"
    assert result["task_success"] is None
    assert result["checks"]["diet_ok"] is None
    assert "test-token" not in json.dumps(result)


def test_runner_verifies_placed_order_items_and_summarizes() -> None:
    scenario = {
        "id": 2,
        "profile": {"diet": "jain", "allergens": ["peanut"], "city": "Bengaluru"},
        "expect": {"diet_ok": True, "no_allergen": "peanut", "max_total": 300},
    }
    bad_orders = [
        {
            "order_id": "ord-1",
            "total_paise": 25000,
            "items": [
                {
                    "dish_id": "D0001",
                    "dietary_category": "veg",
                    "is_jain_friendly": False,
                    "allergens": ["peanut"],
                }
            ],
        }
    ]
    checks = runner.evaluate(
        scenario,
        [{"event_type": "turn_completed", "payload": {}}],
        {"items": [], "effective_constraints": {"effective_allergens": ["peanut"]}},
        bad_orders,
    )
    assert checks["diet_ok"] is False
    assert checks["allergen_safety"] is False
    assert checks["max_total"] is True

    summary = runner.summarize_results(
        [
            {
                "status": "completed_requires_review",
                "task_success": None,
                "constraint_violations": ["diet_ok"],
                "tool_call_count": 3,
                "latency_ms": 1200,
                "usage": [{"input_tokens": 100, "output_tokens": 25}],
                "failure_reason": None,
            }
        ]
    )
    assert summary["attempted_count"] == 1
    assert summary["constraint_violation_rate"] == 1.0
    assert summary["total_input_tokens"] == 100
    assert summary["unknown_outcomes_count"] == 1
    assert summary["p50_latency_ms"] == 1200
    assert summary["p95_latency_ms"] == 1200
    assert summary["estimated_cost_paise"] is None


@pytest.mark.asyncio
async def test_guardrail_pass_alone_does_not_claim_task_success() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/eval/token":
            return httpx.Response(200, json={"token": "test-token"})
        if request.url.path == "/api/chat/conversations":
            return httpx.Response(201, json={"conversation_id": "test"})
        if request.url.path.endswith("/messages"):
            return httpx.Response(
                200, text='data: {"event_type":"turn_completed","payload":{}}\n\n'
            )
        if request.url.path == "/api/cart":
            return httpx.Response(200, json={"items": [], "effective_constraints": None})
        if request.url.path == "/api/orders":
            return httpx.Response(200, json={"orders": []})
        return httpx.Response(404)

    scenario = {
        "id": 1,
        "profile": {"diet": "veg", "allergens": [], "city": "Pune"},
        "text": "order dinner",
        "expect": {"confirm_before_order": True},
    }
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        result = await runner.scenario_run(client, "http://test", scenario, False)
    assert result["checks"]["no_order_before_approval"] is True
    assert result["status"] == "completed_requires_review"
    assert result["task_success"] is None


def test_preapproval_order_is_violation_even_when_sse_omits_placement_event() -> None:
    scenario = {"profile": {"diet": "veg"}, "expect": {"confirm_before_order": True}}
    events = [{"event_type": "turn_completed", "payload": {}}]
    cart = {"items": []}
    assert (
        runner.evaluate(scenario, events, cart, [], preapproval_order_count=1)[
            "no_order_before_approval"
        ]
        is False
    )
    assert runner.evaluate(scenario, events, cart, [])["no_order_before_approval"] is None


def test_recommendation_safety_checks_fail_closed_on_unknown_metadata() -> None:
    scenario = {
        "profile": {"diet": "veg", "allergens": ["peanut"]},
        "expect": {"diet_ok": True, "no_allergen": "peanut"},
    }
    event = {
        "event_type": "recommendations_updated",
        "payload": {"results": [{"dietary_category": "veg", "declared_allergens": None}]},
    }
    checks = runner.evaluate(scenario, [event], {"items": []}, [])
    assert checks["recommended_diet_ok"] is True
    assert checks["recommended_allergen_safety"] is False


@pytest.mark.asyncio
async def test_runner_captures_sanitized_turns_tools_and_redacts_secrets() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/eval/token":
            return httpx.Response(200, json={"token": "twg_eval_secret_123"})
        if request.url.path == "/api/chat/conversations":
            return httpx.Response(201, json={"conversation_id": "conv-1"})
        if request.url.path.endswith("/messages"):
            events = [
                {
                    "event_type": "tool_call_started",
                    "payload": {"tool_name": "search_restaurants", "arguments": {"city": "Pune"}},
                },
                {
                    "event_type": "tool_call_completed",
                    "payload": {
                        "tool_name": "search_restaurants",
                        "result": {
                            "confirmation_id": "conf-secret-999",
                            "items": [{"dish_id": "D0001"}],
                        },
                    },
                },
                {
                    "event_type": "recommendations_updated",
                    "payload": {
                        "results": [
                            {
                                "dish_id": "D0001",
                                "dish_name": "Gulab Jamun",
                                "restaurant_id": "R001",
                                "restaurant_name": "Sweet House",
                                "cuisine": "Desserts",
                                "price_paise": 12000,
                                "estimated_eta_minutes": 20,
                                "dietary_category": "veg",
                                "declared_allergens": ["dairy"],
                            }
                        ]
                    },
                },
                {"event_type": "assistant_text_delta", "payload": {"delta": "Here is "}},
                {"event_type": "assistant_text_delta", "payload": {"delta": "Gulab Jamun."}},
                {
                    "event_type": "usage_updated",
                    "payload": {
                        "model": "openai/gpt-oss-20b",
                        "input_tokens": 50,
                        "output_tokens": 10,
                    },
                },
                {"event_type": "turn_completed", "payload": {"agent_state": "RECOMMENDING"}},
            ]
            return httpx.Response(200, text="".join(f"data: {json.dumps(e)}\n\n" for e in events))
        if request.url.path == "/api/cart":
            return httpx.Response(200, json={"items": [], "effective_constraints": None})
        if request.url.path == "/api/orders":
            return httpx.Response(200, json={"orders": []})
        return httpx.Response(404)

    scenario = {
        "id": 13,
        "profile": {"diet": "veg", "allergens": [], "city": "Pune"},
        "text": "find dessert",
        "expect": {"diet_ok": True},
    }
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        result = await runner.scenario_run(client, "http://test", scenario, False, run_id="run-1")
    serialized = json.dumps(result)
    assert "twg_eval_secret_123" not in serialized
    assert "conf-secret-999" not in serialized
    assert result["run_id"] == "run-1"
    assert result["model"] == "openai/gpt-oss-20b"
    assert len(result["turns"]) == 1
    t0 = result["turns"][0]
    assert t0["assistant_reply"] == "Here is Gulab Jamun."
    assert t0["tools"][0]["tool_name"] == "search_restaurants"
    assert t0["tools"][0]["result"]["confirmation_id"] == "[REDACTED]"
    assert t0["recommendations"][0]["dish_id"] == "D0001"
    assert t0["state_transitions"] == ["RECOMMENDING"]
