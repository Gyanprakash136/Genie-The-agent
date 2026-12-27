"""Phase 08 PostgreSQL integration, concurrency, outbox, and SSE streaming tests."""

from __future__ import annotations

import asyncio
import os
import statistics
import time
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from alembic import command
from alembic.config import Config
from app.core.config import REPO_ROOT, Settings, validate_test_database_url
from app.infrastructure.database.base import APP_SCHEMA
from app.infrastructure.database.engine import create_db_engine, dispose_db_engine
from app.infrastructure.database.enums import OrderStatus, OutboxStatus
from app.infrastructure.database.session import create_session_factory, session_context
from app.infrastructure.events.models import Notification, OutboxEvent
from app.main import create_app
from app.modules.catalogue.ingestion.importer import ingest_dataset
from app.modules.catalogue.ingestion.validator import validate_and_analyze_dataset
from app.modules.catalogue.models import Dish, Restaurant
from app.modules.orders.models import OrderStatusEvent
from app.modules.orders.simulator import process_due_order_transitions
from app.workers.outbox_worker import process_pending_outbox_batch
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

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
async def phase08_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[tuple[Settings, AsyncEngine], None]:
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
        sim_placed_to_accepted_seconds=5,
        sim_accepted_to_preparing_seconds=5,
        sim_preparing_to_out_for_delivery_seconds=15,
        sim_out_for_delivery_to_delivered_seconds=20,
        sse_heartbeat_seconds=0.3,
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

    try:
        yield settings, engine
    finally:
        await dispose_db_engine(engine)
        get_settings.cache_clear()


async def _create_order_via_checkout(
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[str, uuid.UUID]:
    eval_resp = await client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 5000},
    )
    assert eval_resp.status_code in (200, 201), eval_resp.text
    token = str(eval_resp.json()["token"])
    headers = {"Authorization": f"Bearer {token}"}

    async with session_factory() as session:
        rows = (
            await session.execute(
                select(Dish, Restaurant)
                .join(Restaurant, Dish.restaurant_id == Restaurant.id)
                .where(
                    Restaurant.city == "Bengaluru",
                    Restaurant.is_open.is_(True),
                    Dish.is_available.is_(True),
                    Dish.dietary_category == "veg",
                    Dish.price_paise <= 30000,
                )
                .limit(50)
            )
        ).all()
        dish, _ = next(
            (d, r) for d, r in rows if d.allergens is not None and "peanut" not in d.allergens
        )

    add_resp = await client.post(
        "/api/cart/items", json={"dish_id": dish.id, "quantity": 1}, headers=headers
    )
    assert add_resp.status_code == 200, add_resp.text

    prev = await client.post("/api/checkout/preview", json={}, headers=headers)
    assert prev.status_code == 200, prev.text
    place = await client.post(
        "/api/checkout/place",
        json={"confirmation_id": prev.json()["confirmation_id"]},
        headers=headers,
    )
    assert place.status_code == 200, place.text
    return token, uuid.UUID(place.json()["order_id"])


@pytest.mark.integration
async def test_full_simulated_order_journey_tracking_and_notifications(
    phase08_env: tuple[Settings, AsyncEngine],
) -> None:
    settings, engine = phase08_env
    app = create_app(settings)
    session_factory = create_session_factory(engine)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            token, order_id = await _create_order_via_checkout(client, session_factory)
            other_resp = await client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
            )
            other_headers = {"Authorization": f"Bearer {other_resp.json()['token']}"}
            headers = {"Authorization": f"Bearer {token}"}

            # Cross-user tracking rejected (404 ORDER_NOT_FOUND)
            cross = await client.get(f"/api/orders/{order_id}", headers=other_headers)
            assert cross.status_code == 404
            assert cross.json()["error"]["code"] == "ORDER_NOT_FOUND"

            # Advance through all 4 simulated transitions deterministically
            t_clock = datetime.now(UTC) + timedelta(seconds=10)
            expected_statuses = [
                OrderStatus.ACCEPTED,
                OrderStatus.PREPARING,
                OrderStatus.OUT_FOR_DELIVERY,
                OrderStatus.DELIVERED,
            ]
            for _expected in expected_statuses:
                async with session_factory() as sim_session:
                    moved = await process_due_order_transitions(sim_session, settings, now=t_clock)
                    assert moved == 1
                t_clock += timedelta(seconds=30)

            # Terminal order is not processed again
            async with session_factory() as sim_session:
                assert await process_due_order_transitions(sim_session, settings, now=t_clock) == 0

            # Track order & verify 5 chronological status events
            track = await client.get(f"/api/orders/{order_id}", headers=headers)
            assert track.status_code == 200
            tdata = track.json()
            assert tdata["status"] == OrderStatus.DELIVERED.value
            assert tdata["delivered_at"] is not None
            assert tdata["is_cancellable"] is False
            assert tdata["is_simulated"] is True
            assert [ev["new_status"] for ev in tdata["status_history"]] == [
                "PLACED",
                "ACCEPTED",
                "PREPARING",
                "OUT_FOR_DELIVERY",
                "DELIVERED",
            ]
            assert [ev["sequence_number"] for ev in tdata["status_history"]] == [1, 2, 3, 4, 5]

            # Order history endpoint
            hist = await client.get("/api/orders?status=DELIVERED", headers=headers)
            assert hist.status_code == 200
            assert hist.json()["total"] == 1
            assert hist.json()["orders"][0]["order_id"] == str(order_id)

            # Outbox worker processes all 5 events into 5 idempotent notifications
            async with session_factory() as out_session:
                processed = await process_pending_outbox_batch(
                    out_session, settings, redis_manager=app.state.redis_manager
                )
                assert processed == 5

            notifs = await client.get("/api/notifications?unread_only=true", headers=headers)
            assert notifs.status_code == 200
            ndata = notifs.json()
            assert ndata["total"] == 5

            first_nid = ndata["notifications"][0]["notification_id"]
            read_resp = await client.patch(f"/api/notifications/{first_nid}/read", headers=headers)
            assert read_resp.status_code == 200
            assert read_resp.json()["is_read"] is True

            # Cross-user notification read rejected
            cross_n = await client.patch(
                f"/api/notifications/{first_nid}/read", headers=other_headers
            )
            assert cross_n.status_code == 404


@pytest.mark.integration
async def test_cancellation_policy_and_outbox_idempotency_retry(
    phase08_env: tuple[Settings, AsyncEngine],
) -> None:
    settings, engine = phase08_env
    app = create_app(settings)
    session_factory = create_session_factory(engine)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Cancel in PLACED
            t1, oid1 = await _create_order_via_checkout(client, session_factory)
            h1 = {"Authorization": f"Bearer {t1}"}
            c1 = await client.post(
                f"/api/orders/{oid1}/cancel", json={"reason": "Changed mind"}, headers=h1
            )
            assert c1.status_code == 200
            assert c1.json()["status"] == OrderStatus.CANCELLED.value
            assert c1.json()["already_cancelled"] is False

            # Duplicate cancel is idempotent (no duplicate status event)
            c1_dup = await client.post(f"/api/orders/{oid1}/cancel", headers=h1)
            assert c1_dup.status_code == 200
            assert c1_dup.json()["already_cancelled"] is True

            # 2. Cancel in ACCEPTED
            t2, oid2 = await _create_order_via_checkout(client, session_factory)
            h2 = {"Authorization": f"Bearer {t2}"}
            async with session_factory() as s:
                await process_due_order_transitions(
                    s, settings, now=datetime.now(UTC) + timedelta(seconds=10)
                )
            c2 = await client.post(f"/api/orders/{oid2}/cancel", headers=h2)
            assert c2.status_code == 200
            assert c2.json()["status"] == OrderStatus.CANCELLED.value

            # Cancelled order cannot resume simulation
            async with session_factory() as s:
                assert (
                    await process_due_order_transitions(
                        s, settings, now=datetime.now(UTC) + timedelta(seconds=60)
                    )
                    == 0
                )

            # 3. Cannot cancel in PREPARING
            t3, oid3 = await _create_order_via_checkout(client, session_factory)
            h3 = {"Authorization": f"Bearer {t3}"}
            clk = datetime.now(UTC) + timedelta(seconds=10)
            async with session_factory() as s:
                await process_due_order_transitions(s, settings, now=clk)
            clk += timedelta(seconds=10)
            async with session_factory() as s:
                await process_due_order_transitions(s, settings, now=clk)

            c3 = await client.post(f"/api/orders/{oid3}/cancel", headers=h3)
            assert c3.status_code == 409
            assert c3.json()["error"]["code"] == "ORDER_NOT_CANCELLABLE"

            # 4. Outbox dead-letter on unsupported event & duplicate notification idempotency
            async with session_factory() as s:
                bad_id = uuid.uuid4()
                s.add(
                    OutboxEvent(
                        id=bad_id,
                        aggregate_type="order",
                        aggregate_id=str(oid1),
                        event_type="UNKNOWN_EVENT",
                        payload={"user_id": str(uuid.uuid4())},
                        status=OutboxStatus.PENDING.value,
                    )
                )
                await s.commit()

            async with session_factory() as s:
                await process_pending_outbox_batch(s, settings, redis_manager=None)
                bad_row = (
                    await s.execute(select(OutboxEvent).where(OutboxEvent.id == bad_id))
                ).scalar_one()
                assert bad_row.status == OutboxStatus.DEAD_LETTER.value

            # Re-running an already processed event via RETRY produces zero duplicate notifications
            async with session_factory() as s:
                ev = (
                    await s.execute(
                        select(OutboxEvent)
                        .where(
                            OutboxEvent.aggregate_id == str(oid1),
                            OutboxEvent.event_type == "ORDER_PLACED",
                        )
                        .limit(1)
                    )
                ).scalar_one()
                ev.status = OutboxStatus.RETRY.value
                await s.commit()

            async with session_factory() as s:
                await process_pending_outbox_batch(s, settings, redis_manager=None)
                notif_count = int(
                    (
                        await s.execute(
                            select(func.count(Notification.id)).where(
                                Notification.source_event_id == ev.id
                            )
                        )
                    ).scalar_one()
                )
                assert notif_count == 1


@pytest.mark.integration
async def test_concurrency_workers_cancel_race_and_sse_recovery(
    phase08_env: tuple[Settings, AsyncEngine],
) -> None:
    settings, engine = phase08_env
    app = create_app(settings)
    session_factory = create_session_factory(engine)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            token, order_id = await _create_order_via_checkout(client, session_factory)
            headers = {"Authorization": f"Bearer {token}"}

            # 1. Two concurrent simulator workers claim the same due order -> 1 transition only
            future_clock = datetime.now(UTC) + timedelta(seconds=10)

            async def run_sim() -> int:
                async with session_factory() as s:
                    return await process_due_order_transitions(s, settings, now=future_clock)

            m1, m2 = await asyncio.gather(run_sim(), run_sim())
            assert sorted([m1, m2]) == [0, 1]

            async with session_factory() as s:
                ev_count = int(
                    (
                        await s.execute(
                            select(func.count(OrderStatusEvent.id)).where(
                                OrderStatusEvent.order_id == order_id
                            )
                        )
                    ).scalar_one()
                )
                assert ev_count == 2  # PLACED + ACCEPTED

            # 2. Two concurrent outbox workers -> 0 duplicate notifications
            async def run_outbox() -> int:
                async with session_factory() as s:
                    return await process_pending_outbox_batch(
                        s, settings, redis_manager=app.state.redis_manager
                    )

            o1, o2 = await asyncio.gather(run_outbox(), run_outbox())
            assert o1 + o2 == 2

            # 3. SSE authentication, cross-user rejection, catch-up & Last-Event-ID recovery
            unauth_sse = await client.get(f"/api/orders/{order_id}/events")
            assert unauth_sse.status_code == 401

            async with client.stream(
                "GET",
                f"/api/orders/{order_id}/events?max_events=2",
                headers=headers,
            ) as sse_resp:
                assert sse_resp.status_code == 200
                body = (await sse_resp.aread()).decode("utf-8")
                assert "PLACED" in body
                assert "ACCEPTED" in body

            # Reconnect with Last-Event-ID: 1 -> receives only sequence >= 2 (ACCEPTED)
            # Works even when Redis is unavailable (durable PostgreSQL catch-up)
            with patch.object(app.state.redis_manager, "get_client", return_value=None):
                async with client.stream(
                    "GET",
                    f"/api/orders/{order_id}/events?max_events=1",
                    headers={**headers, "Last-Event-ID": "1"},
                ) as sse_rec:
                    assert sse_rec.status_code == 200
                    rec_body = (await sse_rec.aread()).decode("utf-8")
                    assert "id: 2\n" in rec_body
                    assert "id: 1\n" not in rec_body
                    assert '"status":"ACCEPTED"' in rec_body

            # 4. Measure tracking & history latency across 10 requests
            track_latencies: list[float] = []
            for _ in range(10):
                t0 = time.perf_counter()
                r = await client.get(f"/api/orders/{order_id}", headers=headers)
                track_latencies.append((time.perf_counter() - t0) * 1000)
                assert r.status_code == 200

            p50 = statistics.median(track_latencies)
            p95 = sorted(track_latencies)[int(0.95 * len(track_latencies)) - 1]
            print(f"\n[BENCHMARK] track_order (10 reqs): p50={p50:.2f}ms, p95={p95:.2f}ms")
