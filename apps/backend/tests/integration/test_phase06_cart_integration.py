"""Integration, safety, concurrency, and benchmark tests for Phase 06 cart & constraints."""

from __future__ import annotations

import asyncio
import os
import statistics
import time
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from app.core.config import REPO_ROOT, Settings, validate_test_database_url
from app.infrastructure.database.base import APP_SCHEMA
from app.infrastructure.database.engine import create_db_engine, dispose_db_engine
from app.infrastructure.database.enums import ApprovalStage, DietType
from app.infrastructure.database.session import create_session_factory, session_context
from app.main import create_app
from app.modules.catalogue.ingestion.importer import ingest_dataset
from app.modules.catalogue.ingestion.validator import validate_and_analyze_dataset
from app.modules.catalogue.models import Dish, Restaurant
from app.modules.checkout.models import CheckoutConfirmation
from app.modules.identity.schemas import EvalTokenRequest
from app.modules.identity.service import IdentityService
from app.modules.identity.supabase_auth import SupabaseJWTVerifier
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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
async def phase06_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[dict[str, object], None]:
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
    try:
        async with app.router.lifespan_context(app):
            redis_client = app.state.redis_manager.get_client()
            if redis_client is not None:
                await redis_client.flushdb()
            async with session_context(factory) as session:
                id_svc = IdentityService(session, settings, SupabaseJWTVerifier(settings))
                veg_token = await id_svc.create_evaluation_session(
                    EvalTokenRequest(
                        diet=DietType.VEG,
                        allergens=["peanut"],
                        city="Bengaluru",
                        budget=500,
                    ),
                    request_id="p6-veg",
                )
                nonveg_token = await id_svc.create_evaluation_session(
                    EvalTokenRequest(
                        diet=DietType.NONVEG,
                        allergens=[],
                        city="Bengaluru",
                        budget=5000,
                    ),
                    request_id="p6-nonveg",
                )
            yield {
                "app": app,
                "engine": engine,
                "factory": factory,
                "veg_token": veg_token,
                "nonveg_token": nonveg_token,
            }
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {APP_SCHEMA} CASCADE"))
        await dispose_db_engine(engine)
        get_settings.cache_clear()


@pytest.mark.integration
async def test_pre_cart_constraints_cart_lifecycle_and_safety(
    phase06_env: dict[str, object],
) -> None:
    app = phase06_env["app"]
    factory: async_sessionmaker[AsyncSession] = phase06_env["factory"]  # type: ignore[assignment]
    veg_headers = {"Authorization": f"Bearer {phase06_env['veg_token']}"}
    other_headers = {"Authorization": f"Bearer {phase06_env['nonveg_token']}"}

    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as ac:
        # 1. Empty cart initially
        empty = await ac.get("/api/cart", headers=veg_headers)
        assert empty.status_code == 200
        assert empty.json()["status"] == "empty"

        # 2. Set constraints BEFORE selecting a restaurant
        c1 = await ac.patch(
            "/api/cart/constraints",
            headers=veg_headers,
            json={
                "max_budget_paise": 75000,
                "price_comparison": "lte",
                "max_eta_minutes": 45,
                "additional_allergens": ["soy"],
            },
        )
        assert c1.status_code == 200
        assert c1.json()["restaurant_id"] is None
        ec = c1.json()["effective_constraints"]
        assert ec["effective_allergens"] == ["peanut", "soy"]
        assert ec["max_budget_paise"] == 75000

        # 3. Partial update preserves omitted constraints; unauthorized budget loosening fails
        c2 = await ac.patch(
            "/api/cart/constraints",
            headers=veg_headers,
            json={"spice_preference": "less_spicy"},
        )
        assert c2.status_code == 200
        assert c2.json()["effective_constraints"]["max_budget_paise"] == 75000
        assert c2.json()["effective_constraints"]["spice_preference"] == "less_spicy"
        assert c2.json()["effective_constraints"]["effective_allergens"] == ["peanut", "soy"]

        bad_loosen = await ac.patch(
            "/api/cart/constraints",
            headers=veg_headers,
            json={"max_budget_paise": 90000},
        )
        assert bad_loosen.status_code == 422

        # 4. Find an eligible dish via search (which now honors persistent constraints!)
        search = await ac.post(
            "/api/search/dishes",
            headers=veg_headers,
            json={"city": "Bengaluru", "limit": 5},
        )
        assert search.status_code == 200
        first_dish = search.json()["items"][0]
        dish_id = first_dish["dish_id"]
        rest_id = first_dish["restaurant_id"]

        # 5. Add dish to cart (binds restaurant_id atomically)
        added = await ac.post(
            "/api/cart/items",
            headers=veg_headers,
            json={"dish_id": dish_id, "quantity": 1},
        )
        assert added.status_code == 200
        assert added.json()["restaurant_id"] == rest_id
        assert len(added.json()["items"]) == 1
        item_id = added.json()["items"][0]["item_id"]
        cart_id = uuid.UUID(added.json()["cart_id"])

        # 6. Additive semantics on second add
        added2 = await ac.post(
            "/api/cart/items",
            headers=veg_headers,
            json={"dish_id": dish_id, "quantity": 1},
        )
        assert added2.status_code == 200
        assert added2.json()["items"][0]["quantity"] == 2
        v_after_add = added2.json()["cart_version"]

        # 7. Cross-restaurant dish fails with CART_RESTAURANT_CONFLICT
        async with session_context(factory) as session:
            other_dish = (
                await session.execute(
                    select(Dish.id)
                    .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                    .where(
                        Restaurant.city == "Bengaluru",
                        Restaurant.is_open.is_(True),
                        Dish.restaurant_id != rest_id,
                    )
                    .limit(1)
                )
            ).scalar_one()
        cross_rest = await ac.post(
            "/api/cart/items",
            headers=veg_headers,
            json={"dish_id": other_dish, "quantity": 1},
        )
        assert cross_rest.status_code == 409
        assert cross_rest.json()["error"]["code"] == "CART_RESTAURANT_CONFLICT"

        # 8. Closed restaurant dish fails with RESTAURANT_CLOSED
        async with session_context(factory) as session:
            closed_dish = (
                await session.execute(
                    select(Dish.id)
                    .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                    .where(Restaurant.is_open.is_(False))
                    .limit(1)
                )
            ).scalar_one()
        closed_resp = await ac.post(
            "/api/cart/items",
            headers=veg_headers,
            json={"dish_id": closed_dish, "quantity": 1},
        )
        assert closed_resp.status_code == 409
        assert closed_resp.json()["error"]["code"] == "RESTAURANT_CLOSED"

        # 9. Cross-user cart isolation: other user cannot update/delete veg user's item
        cross_user = await ac.delete(f"/api/cart/items/{item_id}", headers=other_headers)
        assert cross_user.status_code == 404

        # 10. Stale expected_cart_version fails with CART_VERSION_CONFLICT
        stale_upd = await ac.patch(
            f"/api/cart/items/{item_id}",
            headers=veg_headers,
            json={"quantity": 1, "expected_cart_version": v_after_add - 1},
        )
        assert stale_upd.status_code == 409
        assert stale_upd.json()["error"]["code"] == "CART_VERSION_CONFLICT"

        # 11. Pending checkout confirmation is invalidated on cart mutation
        async with session_context(factory) as session:
            session.add(
                CheckoutConfirmation(
                    id=uuid.uuid4(),
                    confirmation_digest="p6_conf_inval",
                    user_id=uuid.UUID(
                        (await ac.get("/api/me", headers=veg_headers)).json()["user_id"]
                    ),
                    cart_id=cart_id,
                    restaurant_id=rest_id,
                    cart_version=v_after_add,
                    profile_version=1,
                    constraint_version=2,
                    delivery_snapshot={"city": "Bengaluru"},
                    items_snapshot=[],
                    total_paise=first_dish["price_paise"] * 2,
                    approval_stage=ApprovalStage.INITIAL_PENDING.value,
                    expires_at=datetime.now(UTC) + timedelta(minutes=10),
                )
            )
            await session.commit()

        upd_ok = await ac.patch(
            f"/api/cart/items/{item_id}",
            headers=veg_headers,
            json={"quantity": 1, "expected_cart_version": v_after_add},
        )
        assert upd_ok.status_code == 200
        assert upd_ok.json()["items"][0]["quantity"] == 1

        async with session_context(factory) as session:
            stage = (
                await session.execute(
                    text(
                        "SELECT approval_stage FROM twiggy.checkout_confirmations "
                        "WHERE confirmation_digest = 'p6_conf_inval'"
                    )
                )
            ).scalar_one()
            assert stage == ApprovalStage.INVALIDATED.value

        # 12. Removing final item unbinds restaurant_id while retaining constraints
        removed = await ac.delete(f"/api/cart/items/{item_id}", headers=veg_headers)
        assert removed.status_code == 200
        assert removed.json()["restaurant_id"] is None
        assert removed.json()["items"] == []
        assert removed.json()["effective_constraints"]["max_budget_paise"] == 75000


@pytest.mark.integration
async def test_constraint_invalidation_price_change_and_high_value_boundary(
    phase06_env: dict[str, object],
) -> None:
    app = phase06_env["app"]
    factory: async_sessionmaker[AsyncSession] = phase06_env["factory"]  # type: ignore[assignment]
    headers = {"Authorization": f"Bearer {phase06_env['nonveg_token']}"}

    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as ac:
        # Find a dish with peanut allergen in an open Bengaluru restaurant
        async with session_context(factory) as session:
            peanut_dish = (
                await session.execute(
                    select(Dish)
                    .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                    .where(
                        Restaurant.city == "Bengaluru",
                        Restaurant.is_open.is_(True),
                        text("twiggy.dishes.allergens::text[] && ARRAY['peanut']::text[]"),
                    )
                    .limit(1)
                )
            ).scalar_one()
            did = peanut_dish.id

        added = await ac.post(
            "/api/cart/items",
            headers=headers,
            json={"dish_id": did, "quantity": 1},
        )
        assert added.status_code == 200
        assert added.json()["is_valid_for_checkout"] is True

        # Adding peanut allergen invalidates existing cart item without deleting it
        tighten = await ac.patch(
            "/api/cart/constraints",
            headers=headers,
            json={"additional_allergens": ["peanut"]},
        )
        assert tighten.status_code == 200
        assert tighten.json()["is_valid_for_checkout"] is False
        assert len(tighten.json()["invalid_item_ids"]) == 1
        assert tighten.json()["items"][0]["rejection_code"] == "ALLERGEN_CONFLICT"

        # High-value indicator boundary (> 200000 paise)
        item_id = tighten.json()["items"][0]["item_id"]
        await ac.delete(f"/api/cart/items/{item_id}", headers=headers)

        async with session_context(factory) as session:
            safe_dish = (
                await session.execute(
                    select(Dish)
                    .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                    .where(
                        Restaurant.city == "Bengaluru",
                        Restaurant.is_open.is_(True),
                        Dish.price_paise >= 20000,
                        text("NOT (twiggy.dishes.allergens::text[] && ARRAY['peanut']::text[])"),
                    )
                    .limit(1)
                )
            ).scalar_one()
            safe_id = safe_dish.id
            qty_over = (200_000 // safe_dish.price_paise) + 1

        hv = await ac.post(
            "/api/cart/items",
            headers=headers,
            json={"dish_id": safe_id, "quantity": qty_over},
        )
        assert hv.status_code == 200
        assert hv.json()["total_paise"] > 200_000
        assert hv.json()["requires_additional_approval"] is True


@pytest.mark.integration
async def test_concurrent_cart_mutations_idempotency_and_benchmark(
    phase06_env: dict[str, object],
) -> None:
    app = phase06_env["app"]
    headers = {"Authorization": f"Bearer {phase06_env['veg_token']}"}

    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as ac:
        search = await ac.post(
            "/api/search/dishes",
            headers=headers,
            json={"city": "Bengaluru", "limit": 5},
        )
        dish = search.json()["items"][0]
        dish_id = dish["dish_id"]
        price = dish["price_paise"]

        # Set budget allowing at most 2 units of this dish
        await ac.patch(
            "/api/cart/constraints",
            headers=headers,
            json={"max_budget_paise": price * 2, "price_comparison": "lte"},
        )

        # 1. Idempotent replay: same key + same payload twice -> quantity is 1, not 2
        idem_key = f"idem-{uuid.uuid4()}"
        r1, r2 = await asyncio.gather(
            ac.post(
                "/api/cart/items",
                headers=headers,
                json={"dish_id": dish_id, "quantity": 1, "idempotency_key": idem_key},
            ),
            ac.post(
                "/api/cart/items",
                headers=headers,
                json={"dish_id": dish_id, "quantity": 1, "idempotency_key": idem_key},
            ),
        )
        assert r1.status_code == 200 and r2.status_code == 200
        assert (await ac.get("/api/cart", headers=headers)).json()["items"][0]["quantity"] == 1

        # Same idempotency key with different payload -> 409 IDEMPOTENCY_CONFLICT
        conflict = await ac.post(
            "/api/cart/items",
            headers=headers,
            json={"dish_id": dish_id, "quantity": 2, "idempotency_key": idem_key},
        )
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

        # 2. Concurrent additions racing against shared budget (1 in cart, 2 race for 1 slot)
        race = await asyncio.gather(
            ac.post("/api/cart/items", headers=headers, json={"dish_id": dish_id, "quantity": 1}),
            ac.post("/api/cart/items", headers=headers, json={"dish_id": dish_id, "quantity": 1}),
        )
        codes = sorted(r.status_code for r in race)
        assert codes == [200, 422]
        cart_after = (await ac.get("/api/cart", headers=headers)).json()
        assert cart_after["items"][0]["quantity"] == 2
        assert cart_after["total_paise"] == price * 2

        # 3. Local performance benchmark for cart operations
        lat_view: list[float] = []
        for _ in range(15):
            t0 = time.monotonic()
            rv = await ac.get("/api/cart", headers=headers)
            lat_view.append((time.monotonic() - t0) * 1000.0)
            assert rv.status_code == 200
        p50 = statistics.median(lat_view)
        p95 = sorted(lat_view)[int(len(lat_view) * 0.95)]
        print(f"\nGET /api/cart (15 reqs): p50={p50:.2f}ms, p95={p95:.2f}ms")


@pytest.mark.integration
async def test_strict_budget_boundary_cannot_be_relaxed_without_approval(
    phase06_env: dict[str, object],
) -> None:
    headers = {"Authorization": f"Bearer {phase06_env['veg_token']}"}
    async with AsyncClient(
        transport=ASGITransport(app=phase06_env["app"]),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as client:
        strict = await client.patch(
            "/api/cart/constraints",
            headers=headers,
            json={"max_budget_paise": 30000, "price_comparison": "lt"},
        )
        assert strict.status_code == 200
        relaxed = await client.patch(
            "/api/cart/constraints",
            headers=headers,
            json={"price_comparison": "lte"},
        )
        assert relaxed.status_code == 422
        cart = await client.get("/api/cart", headers=headers)
        assert cart.json()["effective_constraints"]["price_comparison"] == "lt"
        tighter = await client.patch(
            "/api/cart/constraints",
            headers=headers,
            json={"max_budget_paise": 29900, "price_comparison": "lte"},
        )
        assert tighter.status_code == 200
        assert tighter.json()["effective_constraints"]["max_budget_paise"] == 29900
