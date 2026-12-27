"""Phase 07 PostgreSQL integration, security, concurrency, and benchmark tests."""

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
from app.infrastructure.database.enums import (
    AccountStatus,
    AccountType,
    ChallengeStatus,
    DietType,
    OrderStatus,
    UserRole,
)
from app.infrastructure.database.session import create_session_factory, session_context
from app.infrastructure.events.models import OutboxEvent
from app.main import create_app
from app.modules.catalogue.ingestion.importer import ingest_dataset
from app.modules.catalogue.ingestion.validator import validate_and_analyze_dataset
from app.modules.catalogue.models import Dish, Restaurant
from app.modules.checkout.confirmation import hash_confirmation_secret
from app.modules.checkout.models import CheckoutConfirmation
from app.modules.identity.models import User, UserProfile
from app.modules.orders.models import Order, OrderItem, OrderStatusEvent
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine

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
async def phase07_env(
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


async def _issue_eval_token(
    client: httpx.AsyncClient,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 5000,
) -> str:
    resp = await client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or ["peanut"],
            "city": city,
            "budget": budget,
        },
    )
    assert resp.status_code in (200, 201), resp.text
    return str(resp.json()["token"])


@pytest.mark.integration
async def test_standard_checkout_preview_placement_and_rejections(
    phase07_env: tuple[Settings, AsyncEngine],
) -> None:
    integration_settings, migrated_engine = phase07_env
    app = create_app(integration_settings)
    session_factory = create_session_factory(migrated_engine)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            token = await _issue_eval_token(client)
            other_token = await _issue_eval_token(client)
            headers = {"Authorization": f"Bearer {token}"}
            other_headers = {"Authorization": f"Bearer {other_token}"}

            # 1. Empty cart preview rejected
            empty_prev = await client.post("/api/checkout/preview", json={}, headers=headers)
            assert empty_prev.status_code == 422
            assert empty_prev.json()["error"]["code"] == "CART_EMPTY"

            # Find a veg, peanut-free dish in Bengaluru
            async with session_factory() as session:
                dish_row = (
                    await session.execute(
                        select(Dish, Restaurant)
                        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
                        .where(
                            Restaurant.city == "Bengaluru",
                            Restaurant.is_open.is_(True),
                            Dish.is_available.is_(True),
                            Dish.dietary_category == "veg",
                            Dish.price_paise <= 50000,
                        )
                        .limit(50)
                    )
                ).all()
                target_dish, _target_rest = next(
                    (d, r)
                    for d, r in dish_row
                    if d.allergens is not None and "peanut" not in d.allergens
                )
                orig_price = target_dish.price_paise
                orig_name = target_dish.name

            # Add dish to cart (quantity 1, <= 200000 paise)
            add_resp = await client.post(
                "/api/cart/items",
                json={"dish_id": target_dish.id, "quantity": 1},
                headers=headers,
            )
            assert add_resp.status_code == 200, add_resp.text

            # 2. Valid preview
            prev_resp = await client.post("/api/checkout/preview", json={}, headers=headers)
            assert prev_resp.status_code == 200, prev_resp.text
            assert prev_resp.headers.get("cache-control") == "no-store"
            prev_data = prev_resp.json()
            conf_id = prev_data["confirmation_id"]
            assert prev_data["total_paise"] == orig_price
            assert prev_data["requires_additional_approval"] is False
            assert prev_data["payment_mode"] == "simulated"

            # 3. Fabricated confirmation rejected
            fab_resp = await client.post(
                "/api/checkout/place",
                json={"confirmation_id": "twg_chk_fabricated_invalid_secret_123456"},
                headers=headers,
            )
            assert fab_resp.status_code == 422
            assert fab_resp.json()["error"]["code"] == "CONFIRMATION_INVALID"

            # 4. Cross-user confirmation rejected
            cross_resp = await client.post(
                "/api/checkout/place",
                json={"confirmation_id": conf_id},
                headers=other_headers,
            )
            assert cross_resp.status_code == 422
            assert cross_resp.json()["error"]["code"] == "CONFIRMATION_INVALID"

            # 5. Expired confirmation rejected
            async with session_factory() as session:
                conf_row = (
                    await session.execute(
                        select(CheckoutConfirmation).where(
                            CheckoutConfirmation.confirmation_digest
                            == hash_confirmation_secret(conf_id)
                        )
                    )
                ).scalar_one()
                await session.execute(
                    update(CheckoutConfirmation)
                    .where(CheckoutConfirmation.id == conf_row.id)
                    .values(
                        created_at=datetime.now(UTC) - timedelta(seconds=60),
                        expires_at=datetime.now(UTC) - timedelta(seconds=5),
                    )
                )
                await session.commit()

            exp_resp = await client.post(
                "/api/checkout/place",
                json={"confirmation_id": conf_id},
                headers=headers,
            )
            assert exp_resp.status_code == 409
            assert exp_resp.json()["error"]["code"] == "CONFIRMATION_EXPIRED"

            # 6. Fresh preview & valid placement
            prev2 = await client.post("/api/checkout/preview", json={}, headers=headers)
            assert prev2.status_code == 200
            conf_id_2 = prev2.json()["confirmation_id"]

            place_resp = await client.post(
                "/api/checkout/place",
                json={"confirmation_id": conf_id_2},
                headers=headers,
            )
            assert place_resp.status_code == 200, place_resp.text
            order_data = place_resp.json()
            assert order_data["status"] == OrderStatus.PLACED.value
            assert order_data["total_paise"] == orig_price
            assert order_data["payment_mode"] == "simulated"
            order_id = uuid.UUID(order_data["order_id"])

            # 7. Consumed confirmation replay returns ORDER_ALREADY_PLACED
            replay_resp = await client.post(
                "/api/checkout/place",
                json={"confirmation_id": conf_id_2},
                headers=headers,
            )
            assert replay_resp.status_code == 409
            assert replay_resp.json()["error"]["code"] == "ORDER_ALREADY_PLACED"
            assert replay_resp.json()["error"]["details"]["order_id"] == str(order_id)

            # 8. Verify cart closed, OrderStatusEvent, OutboxEvent, and immutable snapshot
            async with session_factory() as session:
                order_row = (
                    await session.execute(select(Order).where(Order.id == order_id))
                ).scalar_one()
                assert order_row.status == OrderStatus.PLACED.value
                status_events = (
                    (
                        await session.execute(
                            select(OrderStatusEvent).where(OrderStatusEvent.order_id == order_id)
                        )
                    )
                    .scalars()
                    .all()
                )
                assert len(status_events) == 1
                assert status_events[0].new_status == OrderStatus.PLACED.value

                outbox_events = (
                    (
                        await session.execute(
                            select(OutboxEvent).where(OutboxEvent.aggregate_id == str(order_id))
                        )
                    )
                    .scalars()
                    .all()
                )
                assert len(outbox_events) == 1
                assert outbox_events[0].event_type == "ORDER_PLACED"

                # Mutate dish price & name after placement; order_items must remain immutable
                await session.execute(
                    update(Dish)
                    .where(Dish.id == target_dish.id)
                    .values(price_paise=orig_price + 9900, name="MUTATED_DISH")
                )
                await session.commit()

                oi = (
                    await session.execute(select(OrderItem).where(OrderItem.order_id == order_id))
                ).scalar_one()
                assert oi.unit_price_paise == orig_price
                assert oi.dish_name_snapshot == orig_name

                # Restore dish
                await session.execute(
                    update(Dish)
                    .where(Dish.id == target_dish.id)
                    .values(price_paise=orig_price, name=orig_name)
                )
                await session.commit()


@pytest.mark.integration
async def test_checkout_invalidations_and_catalogue_drift(
    phase07_env: tuple[Settings, AsyncEngine],
) -> None:
    integration_settings, migrated_engine = phase07_env
    app = create_app(integration_settings)
    session_factory = create_session_factory(migrated_engine)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            token = await _issue_eval_token(client)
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
                        .limit(30)
                    )
                ).all()
                d1, r1 = next(
                    (d, r)
                    for d, r in rows
                    if d.allergens is not None and "peanut" not in d.allergens
                )
                d2, _r2 = next(
                    (d, r)
                    for d, r in rows
                    if r.id != r1.id and d.allergens is not None and "peanut" not in d.allergens
                )
                orig_price = d1.price_paise

            await client.post(
                "/api/cart/items", json={"dish_id": d1.id, "quantity": 1}, headers=headers
            )

            # 1. Cart edit invalidates preview
            p1 = (await client.post("/api/checkout/preview", json={}, headers=headers)).json()[
                "confirmation_id"
            ]
            await client.patch(f"/api/cart/items/{d1.id}", json={"quantity": 2}, headers=headers)
            r_cart_edit = await client.post(
                "/api/checkout/place", json={"confirmation_id": p1}, headers=headers
            )
            assert r_cart_edit.status_code == 409
            assert r_cart_edit.json()["error"]["code"] == "CONFIRMATION_INVALIDATED"

            # 2. Constraint edit invalidates preview
            p2 = (await client.post("/api/checkout/preview", json={}, headers=headers)).json()[
                "confirmation_id"
            ]
            await client.patch(
                "/api/cart/constraints", json={"max_eta_minutes": 120}, headers=headers
            )
            r_cons_edit = await client.post(
                "/api/checkout/place", json={"confirmation_id": p2}, headers=headers
            )
            assert r_cons_edit.status_code == 409
            assert r_cons_edit.json()["error"]["code"] == "CONFIRMATION_INVALIDATED"

            # 3. Profile edit invalidates preview (using registered web customer)
            reg_uid = uuid.uuid4()
            reg_sub = uuid.uuid4()
            async with session_factory() as session:
                session.add(
                    User(
                        id=reg_uid,
                        supabase_user_id=reg_sub,
                        account_type=AccountType.REGISTERED.value,
                        account_status=AccountStatus.ACTIVE.value,
                        role=UserRole.CUSTOMER.value,
                    )
                )
                await session.flush()
                session.add(
                    UserProfile(
                        user_id=reg_uid,
                        diet=DietType.VEG.value,
                        restricted_allergens=["peanut"],
                        default_budget_paise=50000,
                        city="Bengaluru",
                    )
                )
                await session.commit()

            from app.modules.identity.schemas import AuthPrincipal

            reg_principal = AuthPrincipal(
                user_id=reg_uid,
                supabase_user_id=reg_sub,
                account_type=AccountType.REGISTERED,
                account_status=AccountStatus.ACTIVE,
                role=UserRole.CUSTOMER,
                credential_type="supabase_jwt",
                scopes=frozenset(
                    {
                        "catalogue:read",
                        "cart:read",
                        "cart:write",
                        "order:preview",
                        "order:place",
                        "order:read",
                        "order:cancel",
                        "profile:read",
                        "profile:write",
                    }
                ),
            )
            with patch(
                "app.modules.identity.service.IdentityService.authenticate_supabase_jwt",
                return_value=reg_principal,
            ):
                web_h = {"Authorization": "Bearer fake_jwt"}
                await client.post(
                    "/api/cart/items", json={"dish_id": d1.id, "quantity": 1}, headers=web_h
                )
                p3 = (await client.post("/api/checkout/preview", json={}, headers=web_h)).json()[
                    "confirmation_id"
                ]
                prof_patch = await client.patch(
                    "/api/me/profile",
                    json={
                        "diet": "veg",
                        "restricted_allergens": ["peanut", "dairy"],
                        "default_budget_paise": 45000,
                        "city": "Bengaluru",
                    },
                    headers=web_h,
                )
                assert prof_patch.status_code == 200, prof_patch.text
                r_prof_edit = await client.post(
                    "/api/checkout/place", json={"confirmation_id": p3}, headers=web_h
                )
                assert r_prof_edit.status_code == 409
                assert r_prof_edit.json()["error"]["code"] == "CONFIRMATION_INVALIDATED"

                # 4. Address change invalidates preview
                addr_resp = await client.post(
                    "/api/me/addresses",
                    json={
                        "label": "Home",
                        "address_line_1": "12 MG Road",
                        "city": "Bengaluru",
                        "latitude": 12.975,
                        "longitude": 77.605,
                        "is_default": True,
                    },
                    headers=web_h,
                )
                assert addr_resp.status_code == 201, addr_resp.text
                addr_id = addr_resp.json()["id"]
                p4 = (
                    await client.post(
                        "/api/checkout/preview", json={"address_id": addr_id}, headers=web_h
                    )
                ).json()["confirmation_id"]
                await client.patch(
                    f"/api/me/addresses/{addr_id}",
                    json={"latitude": 12.990, "longitude": 77.620},
                    headers=web_h,
                )
                r_addr_edit = await client.post(
                    "/api/checkout/place", json={"confirmation_id": p4}, headers=web_h
                )
                assert r_addr_edit.status_code == 409
                assert r_addr_edit.json()["error"]["code"] == "CONFIRMATION_INVALIDATED"

            # 5. Catalogue price change invalidates placement
            p5 = (await client.post("/api/checkout/preview", json={}, headers=headers)).json()[
                "confirmation_id"
            ]
            async with session_factory() as session:
                await session.execute(
                    update(Dish).where(Dish.id == d1.id).values(price_paise=orig_price + 500)
                )
                await session.commit()
            r_price = await client.post(
                "/api/checkout/place", json={"confirmation_id": p5}, headers=headers
            )
            assert r_price.status_code == 409
            assert r_price.json()["error"]["code"] == "CHECKOUT_PRICE_CHANGED"

            # Restore price, test restaurant closure & dish unavailability
            async with session_factory() as session:
                await session.execute(
                    update(Dish).where(Dish.id == d1.id).values(price_paise=orig_price)
                )
                await session.commit()

            p6 = (await client.post("/api/checkout/preview", json={}, headers=headers)).json()[
                "confirmation_id"
            ]
            async with session_factory() as session:
                await session.execute(
                    update(Restaurant).where(Restaurant.id == r1.id).values(is_open=False)
                )
                await session.commit()
            r_closed = await client.post(
                "/api/checkout/place", json={"confirmation_id": p6}, headers=headers
            )
            assert r_closed.status_code == 409
            assert r_closed.json()["error"]["code"] == "RESTAURANT_CLOSED"

            async with session_factory() as session:
                await session.execute(
                    update(Restaurant).where(Restaurant.id == r1.id).values(is_open=True)
                )
                await session.execute(
                    update(Dish).where(Dish.id == d1.id).values(is_available=False)
                )
                await session.commit()
            r_unavail = await client.post(
                "/api/checkout/place", json={"confirmation_id": p6}, headers=headers
            )
            assert r_unavail.status_code == 409
            assert r_unavail.json()["error"]["code"] == "DISH_UNAVAILABLE"

            async with session_factory() as session:
                await session.execute(
                    update(Dish).where(Dish.id == d1.id).values(is_available=True)
                )
                await session.commit()

            # 6. Restaurant mismatch after cart unbinding & switching to r2
            p7 = (await client.post("/api/checkout/preview", json={}, headers=headers)).json()[
                "confirmation_id"
            ]
            await client.delete(f"/api/cart/items/{d1.id}", headers=headers)
            await client.post(
                "/api/cart/items", json={"dish_id": d2.id, "quantity": 1}, headers=headers
            )
            r_switch = await client.post(
                "/api/checkout/place", json={"confirmation_id": p7}, headers=headers
            )
            assert r_switch.status_code == 409
            assert r_switch.json()["error"]["code"] == "CONFIRMATION_INVALIDATED"


@pytest.mark.integration
async def test_high_value_approval_mcp_and_native_flows(
    phase07_env: tuple[Settings, AsyncEngine],
) -> None:
    integration_settings, migrated_engine = phase07_env
    app = create_app(integration_settings)
    session_factory = create_session_factory(migrated_engine)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # Create a deterministic veg, peanut-free dish priced at 200000 paise (exact boundary)
            # and one at 100001 + 100000 = 200001 paise
            token = await _issue_eval_token(client, budget=10000)
            headers = {"Authorization": f"Bearer {token}"}

            async with session_factory() as session:
                dish_row = (
                    await session.execute(
                        select(Dish, Restaurant)
                        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
                        .where(
                            Restaurant.city == "Bengaluru",
                            Restaurant.is_open.is_(True),
                            Dish.is_available.is_(True),
                            Dish.dietary_category == "veg",
                        )
                        .limit(20)
                    )
                ).all()
                target_dish, _target_rest = next(
                    (d, r)
                    for d, r in dish_row
                    if d.allergens is not None and "peanut" not in d.allergens
                )
                orig_price = target_dish.price_paise

                # Test exact INR 2,000.00 (200000 paise) -> NO extra approval
                await session.execute(
                    update(Dish).where(Dish.id == target_dish.id).values(price_paise=200000)
                )
                await session.commit()

            try:
                await client.post(
                    "/api/cart/items",
                    json={"dish_id": target_dish.id, "quantity": 1},
                    headers=headers,
                )
                prev_exact = await client.post("/api/checkout/preview", json={}, headers=headers)
                assert prev_exact.status_code == 200
                assert prev_exact.json()["total_paise"] == 200000
                assert prev_exact.json()["requires_additional_approval"] is False

                place_exact = await client.post(
                    "/api/checkout/place",
                    json={"confirmation_id": prev_exact.json()["confirmation_id"]},
                    headers=headers,
                )
                assert place_exact.status_code == 200
                assert place_exact.json()["status"] == OrderStatus.PLACED.value

                # Now test 200001 paise (> INR 2,000) with fresh eval user (MCP flow)
                token2 = await _issue_eval_token(client, budget=10000)
                headers2 = {"Authorization": f"Bearer {token2}"}
                async with session_factory() as session:
                    await session.execute(
                        update(Dish).where(Dish.id == target_dish.id).values(price_paise=200001)
                    )
                    await session.commit()

                await client.post(
                    "/api/cart/items",
                    json={"dish_id": target_dish.id, "quantity": 1},
                    headers=headers2,
                )
                prev_hv = await client.post("/api/checkout/preview", json={}, headers=headers2)
                assert prev_hv.status_code == 200
                assert prev_hv.json()["total_paise"] == 200001
                assert prev_hv.json()["requires_additional_approval"] is True
                conf1 = prev_hv.json()["confirmation_id"]

                # First-stage place_order must NOT create an order
                hv1 = await client.post(
                    "/api/checkout/place",
                    json={"confirmation_id": conf1},
                    headers=headers2,
                )
                assert hv1.status_code == 409
                err1 = hv1.json()["error"]
                assert err1["code"] == "SECOND_APPROVAL_REQUIRED"
                challenge_id = err1["details"]["challenge_id"]
                conf2 = err1["details"]["second_confirmation_id"]
                assert conf2 is not None

                # Retry of first-stage conf1 must NOT create order or issue new secret
                hv_retry = await client.post(
                    "/api/checkout/place",
                    json={"confirmation_id": conf1},
                    headers=headers2,
                )
                assert hv_retry.status_code == 409
                assert hv_retry.json()["error"]["code"] == "SECOND_APPROVAL_REQUIRED"
                assert hv_retry.json()["error"]["details"]["second_confirmation_id"] is None

                # Eval token cannot impersonate registered web customer on native approval routes
                native_get_blocked = await client.get(
                    f"/api/checkout/approvals/{challenge_id}", headers=headers2
                )
                assert native_get_blocked.status_code == 403

                # Second-stage MCP confirmation places order
                hv2 = await client.post(
                    "/api/checkout/place",
                    json={"confirmation_id": conf2},
                    headers=headers2,
                )
                assert hv2.status_code == 200, hv2.text
                assert hv2.json()["total_paise"] == 200001
                assert hv2.json()["status"] == OrderStatus.PLACED.value

                # Now test Native Genie approval (decline + approve) with registered web user
                reg_user_id = uuid.uuid4()
                reg_sub = uuid.uuid4()
                async with session_factory() as session:
                    session.add(
                        User(
                            id=reg_user_id,
                            supabase_user_id=reg_sub,
                            account_type=AccountType.REGISTERED.value,
                            account_status=AccountStatus.ACTIVE.value,
                            role=UserRole.CUSTOMER.value,
                        )
                    )
                    await session.flush()
                    session.add(
                        UserProfile(
                            user_id=reg_user_id,
                            diet=DietType.VEG.value,
                            restricted_allergens=["peanut"],
                            default_budget_paise=1000000,
                            city="Bengaluru",
                        )
                    )
                    await session.commit()

                from app.modules.identity.schemas import AuthPrincipal

                reg_principal = AuthPrincipal(
                    user_id=reg_user_id,
                    supabase_user_id=reg_sub,
                    account_type=AccountType.REGISTERED,
                    account_status=AccountStatus.ACTIVE,
                    role=UserRole.CUSTOMER,
                    credential_type="supabase_jwt",
                    scopes=frozenset(
                        {
                            "catalogue:read",
                            "cart:read",
                            "cart:write",
                            "order:preview",
                            "order:place",
                            "order:read",
                            "order:cancel",
                        }
                    ),
                )
                with patch(
                    "app.modules.identity.service.IdentityService.authenticate_supabase_jwt",
                    return_value=reg_principal,
                ):
                    web_headers = {"Authorization": "Bearer fake_supabase_jwt_token"}
                    await client.post(
                        "/api/cart/items",
                        json={"dish_id": target_dish.id, "quantity": 1},
                        headers=web_headers,
                    )
                    web_prev = await client.post(
                        "/api/checkout/preview", json={}, headers=web_headers
                    )
                    web_hv1 = await client.post(
                        "/api/checkout/place",
                        json={"confirmation_id": web_prev.json()["confirmation_id"]},
                        headers=web_headers,
                    )
                    assert web_hv1.status_code == 409
                    web_chal_id = web_hv1.json()["error"]["details"]["challenge_id"]
                    web_conf2 = web_hv1.json()["error"]["details"]["second_confirmation_id"]

                    # GET never approves
                    get_chal = await client.get(
                        f"/api/checkout/approvals/{web_chal_id}", headers=web_headers
                    )
                    assert get_chal.status_code == 200
                    assert get_chal.json()["status"] == ChallengeStatus.PENDING.value

                    # Decline blocks placement
                    dec_resp = await client.post(
                        f"/api/checkout/approvals/{web_chal_id}/decline", headers=web_headers
                    )
                    assert dec_resp.status_code == 200
                    assert dec_resp.json()["status"] == ChallengeStatus.REJECTED.value

                    place_declined = await client.post(
                        "/api/checkout/place",
                        json={"confirmation_id": web_conf2},
                        headers=web_headers,
                    )
                    assert place_declined.status_code == 409
                    assert place_declined.json()["error"]["code"] == "APPROVAL_DECLINED"

                    # Fresh preview + native approve + place
                    web_prev2 = await client.post(
                        "/api/checkout/preview", json={}, headers=web_headers
                    )
                    web_hv1_b = await client.post(
                        "/api/checkout/place",
                        json={"confirmation_id": web_prev2.json()["confirmation_id"]},
                        headers=web_headers,
                    )
                    web_chal_b = web_hv1_b.json()["error"]["details"]["challenge_id"]
                    web_conf2_b = web_hv1_b.json()["error"]["details"]["second_confirmation_id"]

                    app_resp = await client.post(
                        f"/api/checkout/approvals/{web_chal_b}/approve", headers=web_headers
                    )
                    assert app_resp.status_code == 200
                    assert app_resp.json()["status"] == ChallengeStatus.APPROVED.value

                    place_ok = await client.post(
                        "/api/checkout/place",
                        json={"confirmation_id": web_conf2_b},
                        headers=web_headers,
                    )
                    assert place_ok.status_code == 200
                    assert place_ok.json()["status"] == OrderStatus.PLACED.value
            finally:
                async with session_factory() as session:
                    await session.execute(
                        update(Dish).where(Dish.id == target_dish.id).values(price_paise=orig_price)
                    )
                    await session.commit()


@pytest.mark.integration
async def test_checkout_concurrency_rollback_and_benchmark(
    phase07_env: tuple[Settings, AsyncEngine],
) -> None:
    integration_settings, migrated_engine = phase07_env
    app = create_app(integration_settings)
    session_factory = create_session_factory(migrated_engine)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            async with session_factory() as session:
                dish_row = (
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
                        .limit(20)
                    )
                ).all()
                target_dish, _ = next(
                    (d, r)
                    for d, r in dish_row
                    if d.allergens is not None and "peanut" not in d.allergens
                )

            # 1. Two concurrent place_order with same confirmation -> exactly 1 order
            t1 = await _issue_eval_token(client)
            h1 = {"Authorization": f"Bearer {t1}"}
            await client.post(
                "/api/cart/items", json={"dish_id": target_dish.id, "quantity": 1}, headers=h1
            )
            c1 = (await client.post("/api/checkout/preview", json={}, headers=h1)).json()[
                "confirmation_id"
            ]
            r1, r2 = await asyncio.gather(
                client.post("/api/checkout/place", json={"confirmation_id": c1}, headers=h1),
                client.post("/api/checkout/place", json={"confirmation_id": c1}, headers=h1),
            )
            codes1 = sorted([r1.status_code, r2.status_code])
            assert codes1 == [200, 409]

            # 2. Two valid confirmations for same cart concurrently -> at most 1 order
            t2 = await _issue_eval_token(client)
            h2 = {"Authorization": f"Bearer {t2}"}
            await client.post(
                "/api/cart/items", json={"dish_id": target_dish.id, "quantity": 1}, headers=h2
            )
            c2a = (await client.post("/api/checkout/preview", json={}, headers=h2)).json()[
                "confirmation_id"
            ]
            c2b = (await client.post("/api/checkout/preview", json={}, headers=h2)).json()[
                "confirmation_id"
            ]
            ra, rb = await asyncio.gather(
                client.post("/api/checkout/place", json={"confirmation_id": c2a}, headers=h2),
                client.post("/api/checkout/place", json={"confirmation_id": c2b}, headers=h2),
            )
            assert sorted([ra.status_code, rb.status_code]) == [200, 409]

            # 3. Rollback on injected failure inside order creation
            t3 = await _issue_eval_token(client)
            h3 = {"Authorization": f"Bearer {t3}"}
            await client.post(
                "/api/cart/items", json={"dish_id": target_dish.id, "quantity": 1}, headers=h3
            )
            c3 = (await client.post("/api/checkout/preview", json={}, headers=h3)).json()[
                "confirmation_id"
            ]
            with patch(
                "app.modules.checkout.repository.CheckoutRepository.mark_cart_checked_out",
                side_effect=RuntimeError("Injected post-order failure"),
            ):
                fail_resp = await client.post(
                    "/api/checkout/place", json={"confirmation_id": c3}, headers=h3
                )
                assert fail_resp.status_code == 500
            # Verify confirmation was NOT consumed and no order was persisted
            ok_after_rb = await client.post(
                "/api/checkout/place", json={"confirmation_id": c3}, headers=h3
            )
            assert ok_after_rb.status_code == 200

            # 4. Benchmark preview + placement across 10 independent customers
            preview_latencies: list[float] = []
            place_latencies: list[float] = []
            for _ in range(10):
                tk = await _issue_eval_token(client)
                hk = {"Authorization": f"Bearer {tk}"}
                await client.post(
                    "/api/cart/items", json={"dish_id": target_dish.id, "quantity": 1}, headers=hk
                )
                t0 = time.perf_counter()
                pv = await client.post("/api/checkout/preview", json={}, headers=hk)
                preview_latencies.append((time.perf_counter() - t0) * 1000)
                assert pv.status_code == 200

                t1_p = time.perf_counter()
                pl = await client.post(
                    "/api/checkout/place",
                    json={"confirmation_id": pv.json()["confirmation_id"]},
                    headers=hk,
                )
                place_latencies.append((time.perf_counter() - t1_p) * 1000)
                assert pl.status_code == 200

            p50_prev = statistics.median(preview_latencies)
            p95_prev = sorted(preview_latencies)[int(0.95 * len(preview_latencies)) - 1]
            p50_place = statistics.median(place_latencies)
            p95_place = sorted(place_latencies)[int(0.95 * len(place_latencies)) - 1]
            print(
                f"\n[BENCHMARK] preview_order (10 reqs): p50={p50_prev:.2f}ms, p95={p95_prev:.2f}ms"
                f" | place_order (10 reqs): p50={p50_place:.2f}ms, p95={p95_place:.2f}ms"
            )


@pytest.mark.integration
async def test_revocation_replay_and_placement_race(
    phase07_env: tuple[Settings, AsyncEngine],
) -> None:
    from types import SimpleNamespace

    from app.modules.checkout.exceptions import (
        ConfirmationAlreadyUsedError,
        ConfirmationInvalidError,
    )
    from app.modules.checkout.service import CheckoutService

    settings, engine = phase07_env
    app = create_app(settings)
    factory = create_session_factory(engine)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client:
            async with factory() as session:
                rows = (
                    (
                        await session.execute(
                            select(Dish)
                            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
                            .where(
                                Restaurant.city == "Bengaluru",
                                Restaurant.is_open.is_(True),
                                Dish.is_available.is_(True),
                                Dish.dietary_category == "veg",
                                Dish.price_paise <= 30000,
                            )
                            .limit(30)
                        )
                    )
                    .scalars()
                    .all()
                )
                dish = next(
                    d for d in rows if d.allergens is not None and "peanut" not in d.allergens
                )

            async def prepare() -> tuple[dict[str, str], str, uuid.UUID, uuid.UUID]:
                token = await _issue_eval_token(client)
                headers = {"Authorization": f"Bearer {token}"}
                assert (
                    await client.post(
                        "/api/cart/items", json={"dish_id": dish.id, "quantity": 1}, headers=headers
                    )
                ).status_code == 200
                preview = await client.post("/api/checkout/preview", json={}, headers=headers)
                assert preview.status_code == 200
                secret = preview.json()["confirmation_id"]
                async with factory() as session:
                    confirmation = (
                        await session.execute(
                            select(CheckoutConfirmation).where(
                                CheckoutConfirmation.confirmation_digest
                                == hash_confirmation_secret(secret)
                            )
                        )
                    ).scalar_one()
                    return headers, secret, confirmation.user_id, confirmation.cart_id

            headers, secret, user_id, cart_id = await prepare()
            async with factory() as session:
                svc = CheckoutService(session, settings)
                with pytest.raises(ConfirmationInvalidError):
                    await svc.revoke_confirmation(
                        principal=SimpleNamespace(user_id=uuid.uuid4()),
                        confirmation_id=secret,
                        cart_id=cart_id,
                    )
                await session.rollback()
                await svc.revoke_confirmation(
                    principal=SimpleNamespace(user_id=user_id),
                    confirmation_id=secret,
                    cart_id=cart_id,
                )
                await session.commit()
            replay = await client.post(
                "/api/checkout/place", json={"confirmation_id": secret}, headers=headers
            )
            assert replay.status_code == 409

            headers, secret, user_id, cart_id = await prepare()

            async def revoke() -> str:
                async with factory() as session:
                    try:
                        await CheckoutService(session, settings).revoke_confirmation(
                            principal=SimpleNamespace(user_id=user_id),
                            confirmation_id=secret,
                            cart_id=cart_id,
                        )
                        await session.commit()
                        return "revoked"
                    except ConfirmationAlreadyUsedError:
                        await session.rollback()
                        return "placed"

            revoked, placed = await asyncio.gather(
                revoke(),
                client.post(
                    "/api/checkout/place", json={"confirmation_id": secret}, headers=headers
                ),
            )
            assert (revoked, placed.status_code) in (("revoked", 409), ("placed", 200))
