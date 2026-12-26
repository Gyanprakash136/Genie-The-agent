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
