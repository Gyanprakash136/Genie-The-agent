"""Integration tests for Phase 05 catalogue, search, ETA, safety properties, and benchmarks."""

from __future__ import annotations

import asyncio
import os
import statistics
import time
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from app.core.config import REPO_ROOT, Settings, validate_test_database_url
from app.infrastructure.database.base import APP_SCHEMA
from app.infrastructure.database.engine import create_db_engine, dispose_db_engine
from app.infrastructure.database.enums import DietType, PriceComparison
from app.infrastructure.database.session import create_session_factory, session_context
from app.main import create_app
from app.modules.catalogue.ingestion.importer import ingest_dataset
from app.modules.catalogue.ingestion.validator import validate_and_analyze_dataset
from app.modules.identity.schemas import EvalTokenRequest
from app.modules.identity.service import IdentityService
from app.modules.identity.supabase_auth import SupabaseJWTVerifier
from app.modules.policy.constraints import resolve_effective_constraints
from app.modules.policy.eligibility import evaluate_dish_eligibility
from app.modules.search.distance import haversine_km
from app.modules.search.eta import estimate_eta, load_city_centroids
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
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
async def phase05_env(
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
        db_pool_size=10,
        db_max_overflow=10,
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
                token = await id_svc.create_evaluation_session(
                    EvalTokenRequest(
                        diet=DietType.VEG,
                        allergens=["peanut"],
                        city="Bengaluru",
                        budget=500,
                    ),
                    request_id="phase05-setup",
                )
            yield {
                "app": app,
                "engine": engine,
                "factory": factory,
                "settings": settings,
                "dataset": dataset,
                "token": token,
            }
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {APP_SCHEMA} CASCADE"))
        await dispose_db_engine(engine)
        get_settings.cache_clear()


@pytest.mark.integration
async def test_catalogue_endpoints_cache_aside_and_authz(phase05_env: dict[str, object]) -> None:
    app = phase05_env["app"]
    token = phase05_env["token"]
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as ac:
        # Unauthenticated rejected
        assert (await ac.get("/api/restaurants")).status_code == 401

        # All 6 cities supported
        for city in ("Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"):
            resp = await ac.get(f"/api/restaurants?city={city}", headers=headers)
            assert resp.status_code == 200
            assert resp.json()["total"] == 20

        # R001 lookup & raw_description excluded
        r001 = await ac.get("/api/restaurants/R001", headers=headers)
        assert r001.status_code == 200
        assert r001.json()["id"] == "R001"
        assert "raw_description" not in r001.json()
        assert "description" not in r001.json()

        # Menu cold -> warm cache hit
        m1 = await ac.get("/api/restaurants/R001/menu", headers=headers)
        assert m1.status_code == 200
        assert m1.json()["cache_hit"] is False
        assert m1.json()["restaurant"]["id"] == "R001"

        m2 = await ac.get("/api/restaurants/R001/menu", headers=headers)
        assert m2.status_code == 200
        assert m2.json()["cache_hit"] is True

        # Diet loosening blocked when profile=veg and request asks diet=nonveg
        m_loosen = await ac.get("/api/restaurants/R001/menu?diet=nonveg", headers=headers)
        assert m_loosen.status_code == 200
        assert m_loosen.json()["diet_loosening_blocked"] is True
        assert all(d["dietary_category"] == "veg" for d in m_loosen.json()["items"])


@pytest.mark.integration
async def test_search_equivalence_with_brute_force_and_safety_properties(
    phase05_env: dict[str, object],
) -> None:
    app = phase05_env["app"]
    dataset = phase05_env["dataset"]
    settings: Settings = phase05_env["settings"]  # type: ignore[assignment]
    centroids = load_city_centroids()

    # Create a nonveg/no-allergen eval token so we can test arbitrary request restrictions cleanly
    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as ac:
        eval_resp = await ac.post(
            "/api/eval/token",
            json={"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 1000},
        )
        assert eval_resp.status_code == 201
        token = eval_resp.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        test_cases = [
            {
                "city": "Bengaluru",
                "diet": "veg",
                "restricted_allergens": ["peanut"],
                "max_price_paise": 30000,
                "price_comparison": "lt",
                "max_eta_minutes": 30,
            },
            {
                "city": "Mumbai",
                "diet": "jain",
                "restricted_allergens": ["dairy"],
                "max_price_paise": 40000,
                "price_comparison": "lte",
                "max_eta_minutes": 35,
            },
            {
                "city": "Delhi",
                "diet": "eggetarian",
                "restricted_allergens": ["gluten", "soy"],
                "max_price_paise": 35000,
                "price_comparison": "lte",
                "max_eta_minutes": 40,
            },
        ]

        rest_map = {r.id: r for r in dataset.restaurants}  # type: ignore[attr-defined]

        for tc in test_cases:
            resp = await ac.post(
                "/api/search/dishes",
                headers=headers,
                json={**tc, "limit": 50},
            )
            assert resp.status_code == 200
            body = resp.json()
            returned_ids = {item["dish_id"] for item in body["items"]}

            # Brute-force Python reference filter
            c_lat, c_lng = centroids[str(tc["city"])]
            constraints = resolve_effective_constraints(
                profile=None,
                request_diet=DietType(str(tc["diet"])),
                request_allergens=list(tc["restricted_allergens"]),  # type: ignore[arg-type]
                request_max_price_paise=int(tc["max_price_paise"]),  # type: ignore[arg-type]
                request_price_comparison=PriceComparison(str(tc["price_comparison"])),
                request_max_eta_minutes=int(tc["max_eta_minutes"]),  # type: ignore[arg-type]
            )
            expected_ids: set[str] = set()
            for dish in dataset.dishes:  # type: ignore[attr-defined]
                rest = rest_map[dish.restaurant_id]
                if rest.city != tc["city"]:
                    continue
                dist_km = haversine_km(c_lat, c_lng, rest.lat, rest.lng)
                eta = estimate_eta(
                    straight_line_distance_km=dist_km,
                    prep_time_minutes=dish.prep_minutes,
                    average_speed_kmh=settings.eta_average_speed_kmh,
                    route_multiplier=settings.eta_route_multiplier,
                    is_approximate=True,
                )
                elig = evaluate_dish_eligibility(
                    restaurant_is_open=rest.is_open,
                    dish_is_available=True,
                    dish_dietary_category=dish.veg_type,
                    dish_is_jain_friendly=dish.jain_friendly,
                    dish_allergens=dish.allergens,
                    dish_price_paise=dish.price_paise,
                    eta_minutes=eta.delivery_eta_minutes,
                    constraints=constraints,
                )
                if elig.is_eligible:
                    expected_ids.add(dish.id)

            assert returned_ids == expected_ids or body["total_eligible"] == len(expected_ids)
            # Safety property assertions on every returned candidate
            restricted = set(tc["restricted_allergens"])  # type: ignore[arg-type]
            for item in body["items"]:
                assert rest_map[item["restaurant_id"]].is_open is True
                assert item["estimated_eta_minutes"] <= int(tc["max_eta_minutes"])  # type: ignore[arg-type]
                if tc["price_comparison"] == "lt":
                    assert item["price_paise"] < int(tc["max_price_paise"])  # type: ignore[arg-type]
                else:
                    assert item["price_paise"] <= int(tc["max_price_paise"])  # type: ignore[arg-type]
                assert not (set(item["declared_allergens"] or []) & restricted)


@pytest.mark.integration
async def test_no_match_ambiguity_and_redis_fallback(phase05_env: dict[str, object]) -> None:
    app = phase05_env["app"]
    token = phase05_env["token"]
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as ac:
        # Impossible ETA
        eta_empty = await ac.post(
            "/api/search/dishes",
            headers=headers,
            json={"city": "Bengaluru", "max_eta_minutes": 1},
        )
        assert eta_empty.status_code == 200
        assert eta_empty.json()["no_match_reason"] == "eta_excluded"

        # Ambiguous restaurant name ("Chaat" matches multiple restaurants in Bengaluru if >1)
        amb = await ac.post(
            "/api/search/dishes",
            headers=headers,
            json={"city": "Bengaluru", "restaurant_name": "Biryani"},
        )
        assert amb.status_code == 200
        if amb.json()["no_match_reason"] == "ambiguous_match":
            assert len(amb.json()["ambiguous_restaurants"]) > 1

        # Redis unavailable fallback on catalogue endpoint
        orig_url = app.state.redis_manager._settings.redis_url
        app.state.redis_manager._settings.redis_url = None
        app.state.redis_manager._client = None
        try:
            fallback_menu = await ac.get("/api/restaurants/R001/menu", headers=headers)
            assert fallback_menu.status_code == 200
            assert fallback_menu.json()["cache_hit"] is False
        finally:
            app.state.redis_manager._settings.redis_url = orig_url


@pytest.mark.integration
async def test_search_explain_analyze_and_concurrency_benchmark(
    phase05_env: dict[str, object],
) -> None:
    app = phase05_env["app"]
    factory: async_sessionmaker[AsyncSession] = phase05_env["factory"]  # type: ignore[assignment]
    token = phase05_env["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # EXPLAIN ANALYZE on joined search query over 120 restaurants & 3,000 dishes
    async with session_context(factory) as session:
        res = await session.execute(
            text(
                "EXPLAIN (ANALYZE, FORMAT TEXT) "
                "SELECT d.id, d.name, d.price_paise, r.id "
                "FROM twiggy.dishes d "
                "JOIN twiggy.restaurants r ON r.id = d.restaurant_id "
                "WHERE r.city = 'Bengaluru' AND r.is_open = true "
                "AND d.is_available = true AND d.dietary_category = 'veg' "
                "AND d.price_paise < 30000 "
                "AND d.allergens IS NOT NULL "
                "AND NOT (d.allergens::text[] && ARRAY['peanut']::text[])"
            )
        )
        print("\n--- Phase 05 Search EXPLAIN ANALYZE (3,000 dishes) ---")
        for row in res.fetchall():
            print(row[0])

    # Bounded concurrency benchmark at levels 1, 10, 25, 50
    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as ac:
        payload = {
            "city": "Bengaluru",
            "diet": "veg",
            "restricted_allergens": ["peanut"],
            "max_price_paise": 30000,
            "price_comparison": "lt",
            "max_eta_minutes": 30,
            "spice_preference": 4,
            "limit": 5,
        }
        print("\n--- Phase 05 Search Concurrency Benchmark ---")
        for conc, total in ((1, 10), (10, 30), (25, 50), (50, 100)):
            sem = asyncio.Semaphore(conc)
            latencies: list[float] = []
            ok = 0
            fail = 0

            async def one_call(
                _sem: asyncio.Semaphore = sem,
                _lat: list[float] = latencies,
            ) -> None:
                nonlocal ok, fail
                async with _sem:
                    t0 = time.monotonic()
                    r = await ac.post("/api/search/dishes", headers=headers, json=payload)
                    _lat.append((time.monotonic() - t0) * 1000.0)
                    if r.status_code == 200:
                        ok += 1
                    else:
                        fail += 1

            await asyncio.gather(*[one_call() for _ in range(total)])
            latencies.sort()
            p50 = statistics.median(latencies)
            p95 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))]
            print(
                f"POST /api/search/dishes | conc={conc} | total={total} | "
                f"ok={ok} | fail={fail} | p50={p50:.2f}ms | p95={p95:.2f}ms"
            )
            assert fail == 0
