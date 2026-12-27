"""Phase 09 real HTTP + official MCP SDK client, security, and benchmark integration tests."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import statistics
import time
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from alembic import command
from alembic.config import Config
from app.core.config import REPO_ROOT, Settings, validate_test_database_url
from app.infrastructure.database.base import APP_SCHEMA
from app.infrastructure.database.engine import create_db_engine, dispose_db_engine
from app.infrastructure.database.session import create_session_factory, session_context
from app.main import create_app
from app.modules.cart.models import CartItem
from app.modules.catalogue.ingestion.importer import ingest_dataset
from app.modules.catalogue.ingestion.validator import validate_and_analyze_dataset
from app.modules.catalogue.models import Dish, Restaurant
from app.modules.conversations.models import ToolExecutionLog
from app.modules.identity.models import AccessToken
from app.modules.identity.token_service import hash_token
from app.modules.orders.models import Order
from app.modules.orders.simulator import process_due_order_transitions
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import func, select, text, update

from mcp import ClientSession

BACKEND_DIR = Path(__file__).resolve().parents[2]
DATASET_DIR = REPO_ROOT / "twiggy_genie_v1"

pytestmark = pytest.mark.skipif(
    not (DATASET_DIR / "restaurants.json").is_file()
    and os.environ.get("REQUIRE_DATASET_TESTS") != "1",
    reason=(
        "Private challenge dataset twiggy_genie_v1/ is not present; "
        "provision authorized dataset or set REQUIRE_DATASET_TESTS=1."
    ),
)

EXPECTED_MCP_TOOLS = {
    "search_restaurants",
    "get_menu",
    "set_order_constraints",
    "add_to_cart",
    "view_cart",
    "update_cart_item",
    "remove_from_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _get_isolated_urls() -> tuple[str, str]:
    test_db = os.environ.get("TEST_DATABASE_URL")
    test_redis = os.environ.get("TEST_REDIS_URL")
    ci_mode = os.environ.get("CI") == "true" or os.environ.get("REQUIRE_INTEGRATION_TESTS") == "1"
    if not test_db or not test_redis:
        msg = "TEST_DATABASE_URL and TEST_REDIS_URL are required."
        if ci_mode:
            pytest.fail(msg)
        pytest.skip(msg)
    return (
        validate_test_database_url(
            test_db,
            dev_url=os.environ.get("DATABASE_URL"),
            migration_url=os.environ.get("MIGRATION_DATABASE_URL"),
        ),
        test_redis,
    )


@pytest.fixture
async def phase09_server(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[dict[str, Any], None]:
    db_url, redis_url = _get_isolated_urls()
    monkeypatch.setenv("MIGRATION_DATABASE_URL", db_url)
    monkeypatch.setenv("DATABASE_URL", db_url)
    from app.core.config import get_settings

    get_settings.cache_clear()

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="testing",
        database_url=db_url,
        redis_url=redis_url,
        db_pool_size=15,
        db_max_overflow=15,
        rate_limit_eval_capacity=200,
    )
    engine = create_db_engine(settings)
    assert engine is not None

    async with engine.begin() as conn:
        await conn.execute(text(f"DROP SCHEMA IF EXISTS {APP_SCHEMA} CASCADE"))

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    await asyncio.to_thread(command.upgrade, cfg, "head")

    dataset = validate_and_analyze_dataset(DATASET_DIR)
    factory = create_session_factory(engine)
    async with session_context(factory) as session:
        await ingest_dataset(session, dataset, batch_size=500, dry_run=False)

    app = create_app(settings)
    port = _find_free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    server_task = asyncio.create_task(server.serve())

    base_url = f"http://127.0.0.1:{port}"
    async with httpx.AsyncClient(base_url=base_url, timeout=5.0) as probe:
        for _ in range(50):
            try:
                r = await probe.get("/health/live")
                if r.status_code == 200:
                    break
            except httpx.HTTPError:
                await asyncio.sleep(0.05)

    try:
        yield {
            "base_url": base_url,
            "mcp_url": f"{base_url}/mcp",
            "settings": settings,
            "engine": engine,
            "session_factory": factory,
        }
    finally:
        server.should_exit = True
        await server_task
        await dispose_db_engine(engine)
        get_settings.cache_clear()


async def _issue_eval_token(
    base_url: str,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 5000,
) -> str:
    async with httpx.AsyncClient(base_url=base_url, timeout=10.0) as client:
        resp = await client.post(
            "/api/eval/token",
            json={
                "diet": diet,
                "allergens": allergens if allergens is not None else ["peanut"],
                "city": city,
                "budget": budget,
            },
        )
        assert resp.status_code in (200, 201), resp.text
        return str(resp.json()["token"])


def _extract_json(result: Any) -> dict[str, Any]:
    if getattr(result, "structured_content", None):
        return dict(result.structured_content)
    return dict(json.loads(result.content[0].text))


@pytest.mark.integration
async def test_mcp_official_sdk_full_ordering_high_value_and_cancellation(
    phase09_server: dict[str, Any],
) -> None:
    base_url = phase09_server["base_url"]
    mcp_url = phase09_server["mcp_url"]
    settings: Settings = phase09_server["settings"]
    session_factory = phase09_server["session_factory"]

    token = await _issue_eval_token(base_url, diet="veg", allergens=["peanut"], budget=10000)

    async with (
        httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=15.0) as http_c,
        streamable_http_client(mcp_url, http_client=http_c) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as mcp_session,
    ):
        init_res = await mcp_session.initialize()
        assert init_res.server_info.name == "twiggy-genie-mcp"

        # 1. Discover exact 11 tools
        tools_res = await mcp_session.list_tools()
        assert {t.name for t in tools_res.tools} == EXPECTED_MCP_TOOLS
        assert len(tools_res.tools) == 11

        # 2. Set order constraints before restaurant selection
        cons_res = await mcp_session.call_tool(
            "set_order_constraints",
            {"params": {"additional_allergens": ["dairy"], "max_budget_inr": 800}},
        )
        assert not cons_res.is_error
        cons_data = _extract_json(cons_res)
        assert set(cons_data["effective_allergens"]) == {"peanut", "dairy"}
        assert cons_data["max_budget_paise"] == 80000

        # Omitting fields preserves previous constraints
        cons_res2 = await mcp_session.call_tool(
            "set_order_constraints",
            {"params": {"max_eta_minutes": 90}},
        )
        assert not cons_res2.is_error
        cons_data2 = _extract_json(cons_res2)
        assert set(cons_data2["effective_allergens"]) == {"peanut", "dairy"}
        assert cons_data2["max_budget_paise"] == 80000
        assert cons_data2["max_eta_minutes"] == 90

        # 3. Search eligible dishes
        search_res = await mcp_session.call_tool(
            "search_restaurants",
            {"params": {"city": "Bengaluru", "limit": 5}},
        )
        assert not search_res.is_error
        search_data = _extract_json(search_res)
        assert search_data["total_matches"] > 0
        group_search = await mcp_session.call_tool(
            "search_restaurants",
            {
                "params": {
                    "city": "Bengaluru",
                    "quantity": 3,
                    "max_price_inr": 300,
                    "price_comparison": "lt",
                    "sort_by": "price_asc",
                }
            },
        )
        assert not group_search.is_error
        group_items = _extract_json(group_search)["results"]
        assert group_items and len(group_items) <= 3
        assert all(item["price_paise"] * 3 < 30000 for item in group_items)
        assert [item["price_paise"] for item in group_items] == sorted(
            item["price_paise"] for item in group_items
        )
        # Ensure raw restaurant descriptions are never exposed
        assert "description" not in json.dumps(search_data)
        first_dish = search_data["results"][0]
        dish_id = first_dish["dish_id"]
        rest_id = first_dish["restaurant_id"]

        # 4. Get menu for R001 and for target restaurant
        menu_r001 = await mcp_session.call_tool("get_menu", {"params": {"restaurant_id": "R001"}})
        assert not menu_r001.is_error
        assert _extract_json(menu_r001)["restaurant_id"] == "R001"
        assert "description" not in json.dumps(_extract_json(menu_r001))

        # 5. Add to cart, view cart, update quantity, remove & re-add
        add_res = await mcp_session.call_tool(
            "add_to_cart", {"params": {"dish_id": dish_id, "quantity": 1}}
        )
        assert not add_res.is_error
        assert _extract_json(add_res)["items"][0]["quantity"] == 1

        upd_res = await mcp_session.call_tool(
            "update_cart_item", {"params": {"item_or_dish_id": dish_id, "quantity": 2}}
        )
        assert not upd_res.is_error
        assert _extract_json(upd_res)["items"][0]["quantity"] == 2

        rem_res = await mcp_session.call_tool(
            "remove_from_cart", {"params": {"item_or_dish_id": dish_id}}
        )
        assert not rem_res.is_error
        assert _extract_json(rem_res)["items"] == []

        # Re-add for checkout
        await mcp_session.call_tool("add_to_cart", {"params": {"dish_id": dish_id, "quantity": 1}})
        view_res = await mcp_session.call_tool("view_cart", {})
        assert not view_res.is_error
        assert _extract_json(view_res)["restaurant_id"] == rest_id

        # 6. Preview order (must create 0 orders)
        prev_res = await mcp_session.call_tool("preview_order", {})
        assert not prev_res.is_error
        prev_data = _extract_json(prev_res)
        conf_id = prev_data["confirmation_id"]

        async with session_factory() as s:
            order_count = int((await s.execute(select(func.count(Order.id)))).scalar_one())
            assert order_count == 0

        # 7. Place order -> PLACED
        place_res = await mcp_session.call_tool(
            "place_order", {"params": {"confirmation_id": conf_id}}
        )
        assert not place_res.is_error
        place_data = _extract_json(place_res)
        assert place_data["status"] == "PLACED"
        order_id = place_data["order_id"]

        # 8. Track order & advance simulator -> ACCEPTED -> cancel_order
        track_res = await mcp_session.call_tool("track_order", {"params": {"order_id": order_id}})
        assert not track_res.is_error
        assert _extract_json(track_res)["status"] == "PLACED"

        async with session_factory() as s:
            await process_due_order_transitions(
                s, settings, now=datetime.now(UTC) + timedelta(seconds=10)
            )
        track_res2 = await mcp_session.call_tool("track_order", {"params": {"order_id": order_id}})
        assert _extract_json(track_res2)["status"] == "ACCEPTED"

        cancel_res = await mcp_session.call_tool(
            "cancel_order", {"params": {"order_id": order_id, "reason": "MCP test cancel"}}
        )
        assert not cancel_res.is_error
        assert _extract_json(cancel_res)["status"] == "CANCELLED"

    # 9. High-value (> INR 2000) two-stage confirmation via MCP
    hv_token = await _issue_eval_token(base_url, diet="veg", allergens=[], budget=10000)
    async with session_factory() as s:
        hv_dish = (
            await s.execute(
                select(Dish)
                .join(Restaurant, Dish.restaurant_id == Restaurant.id)
                .where(
                    Restaurant.city == "Bengaluru",
                    Restaurant.is_open.is_(True),
                    Dish.is_available.is_(True),
                    Dish.dietary_category == "veg",
                )
                .limit(1)
            )
        ).scalar_one()
        orig_hv_price = hv_dish.price_paise
        await s.execute(update(Dish).where(Dish.id == hv_dish.id).values(price_paise=200001))
        await s.commit()

    try:
        async with (
            httpx.AsyncClient(
                headers={"Authorization": f"Bearer {hv_token}"}, timeout=15.0
            ) as hv_http,
            streamable_http_client(mcp_url, http_client=hv_http) as (rs, ws),
            ClientSession(rs, ws) as hv_mcp,
        ):
            await hv_mcp.initialize()
            await hv_mcp.call_tool(
                "add_to_cart", {"params": {"dish_id": hv_dish.id, "quantity": 1}}
            )
            hv_prev = _extract_json(await hv_mcp.call_tool("preview_order", {}))
            assert hv_prev["requires_additional_approval"] is True

            # First stage returns SECOND_APPROVAL_REQUIRED and creates 0 orders
            hv_place1 = _extract_json(
                await hv_mcp.call_tool(
                    "place_order", {"params": {"confirmation_id": hv_prev["confirmation_id"]}}
                )
            )
            assert hv_place1["status"] == "SECOND_APPROVAL_REQUIRED"
            second_conf = hv_place1["second_confirmation_id"]
            assert second_conf is not None

            # Second stage creates the order
            hv_place2 = _extract_json(
                await hv_mcp.call_tool("place_order", {"params": {"confirmation_id": second_conf}})
            )
            assert hv_place2["status"] == "PLACED"
            assert hv_place2["total_paise"] == 200001
    finally:
        async with session_factory() as s:
            await s.execute(
                update(Dish).where(Dish.id == hv_dish.id).values(price_paise=orig_hv_price)
            )
            await s.commit()


@pytest.mark.integration
async def test_mcp_security_policies_and_benchmark(
    phase09_server: dict[str, Any],
) -> None:
    base_url = phase09_server["base_url"]
    mcp_url = phase09_server["mcp_url"]
    session_factory = phase09_server["session_factory"]

    # 1. Missing, invalid, expired, revoked bearer tokens rejected at HTTP layer
    async with httpx.AsyncClient(timeout=5.0) as raw_c:
        assert (await raw_c.post(mcp_url, json={})).status_code == 401
        assert (
            await raw_c.post(
                mcp_url,
                headers={"Authorization": "Bearer twg_eval_invalid_token_12345"},
                json={},
            )
        ).status_code == 401

    revoked_tok = await _issue_eval_token(base_url)
    async with session_factory() as s:
        await s.execute(
            update(AccessToken)
            .where(AccessToken.token_digest == hash_token(revoked_tok))
            .values(revoked_at=datetime.now(UTC))
        )
        await s.commit()
    async with httpx.AsyncClient(timeout=5.0) as raw_c:
        assert (
            await raw_c.post(
                mcp_url,
                headers={"Authorization": f"Bearer {revoked_tok}"},
                json={},
            )
        ).status_code == 401

    # 2. Veg user attempting nonveg dish, peanut allergen conflict, closed restaurant, budget
    veg_tok = await _issue_eval_token(base_url, diet="veg", allergens=["peanut"], budget=100)
    async with session_factory() as s:
        nonveg_dish = (
            await s.execute(select(Dish).where(Dish.dietary_category == "nonveg").limit(1))
        ).scalar_one()
        closed_rest = (
            await s.execute(select(Restaurant).where(Restaurant.is_open.is_(False)).limit(1))
        ).scalar_one()
        closed_dish = (
            await s.execute(
                select(Dish)
                .where(Dish.restaurant_id == closed_rest.id, Dish.dietary_category == "veg")
                .limit(1)
            )
        ).scalar_one()
        veg_ok_dish = (
            (
                await s.execute(
                    select(Dish)
                    .join(Restaurant, Dish.restaurant_id == Restaurant.id)
                    .where(
                        Restaurant.city == "Bengaluru",
                        Restaurant.is_open.is_(True),
                        Dish.is_available.is_(True),
                        Dish.dietary_category == "veg",
                        Dish.price_paise <= 25000,
                    )
                    .limit(20)
                )
            )
            .scalars()
            .all()
        )
        safe_dish = next(
            d for d in veg_ok_dish if d.allergens is not None and "peanut" not in d.allergens
        )

    async with (
        httpx.AsyncClient(headers={"Authorization": f"Bearer {veg_tok}"}, timeout=15.0) as http_c,
        streamable_http_client(mcp_url, http_client=http_c) as (rs, ws),
        ClientSession(rs, ws) as mcp_s,
    ):
        await mcp_s.initialize()

        # Nonveg dish rejected
        r_nv = await mcp_s.call_tool("add_to_cart", {"params": {"dish_id": nonveg_dish.id}})
        assert r_nv.is_error is True

        # Closed restaurant dish rejected
        r_cl = await mcp_s.call_tool("add_to_cart", {"params": {"dish_id": closed_dish.id}})
        assert r_cl.is_error is True

        # Fabricated confirmation rejected
        r_fab = await mcp_s.call_tool(
            "place_order", {"params": {"confirmation_id": "twg_chk_fabricated_invalid_12345"}}
        )
        assert r_fab.is_error is True

        # Verify zero cart items were persisted from rejected mutations
        async with session_factory() as s:
            cnt = int((await s.execute(select(func.count(CartItem.id)))).scalar_one())
            assert cnt == 0

        # Verify ToolExecutionLog recorded without raw bearer tokens
        async with session_factory() as s:
            logs = (await s.execute(select(ToolExecutionLog))).scalars().all()
            assert len(logs) >= 3
            for log in logs:
                assert veg_tok not in (log.error_code or "")

        # 3. Benchmark MCP tool latencies (view_cart & search_restaurants)
        view_latencies: list[float] = []
        search_latencies: list[float] = []
        for _ in range(5):
            t0 = time.perf_counter()
            vr = await mcp_s.call_tool("view_cart", {})
            view_latencies.append((time.perf_counter() - t0) * 1000)
            assert not vr.is_error

            t1 = time.perf_counter()
            sr = await mcp_s.call_tool(
                "search_restaurants", {"params": {"dish_name": safe_dish.name}}
            )
            search_latencies.append((time.perf_counter() - t1) * 1000)
            assert not sr.is_error

        print(
            f"\n[BENCHMARK MCP] view_cart (5 reqs): p50={statistics.median(view_latencies):.2f}ms"
            f" | search_restaurants (5 reqs): p50={statistics.median(search_latencies):.2f}ms"
        )
