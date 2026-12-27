"""PostgreSQL integration tests for Phase 04 dataset ingestion and idempotency."""

from __future__ import annotations

import asyncio
import os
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
from app.infrastructure.database.enums import ApprovalStage, CartStatus, OrderStatus
from app.infrastructure.database.session import create_session_factory, session_context
from app.modules.cart.models import Cart
from app.modules.catalogue.ingestion.importer import ingest_dataset
from app.modules.catalogue.ingestion.validator import validate_and_analyze_dataset
from app.modules.catalogue.models import Dish, Restaurant
from app.modules.checkout.models import CheckoutConfirmation
from app.modules.identity.models import User
from app.modules.orders.models import Order, OrderItem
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


def _get_test_db_url() -> str:
    test_db = os.environ.get("TEST_DATABASE_URL")
    ci_mode = os.environ.get("CI") == "true" or os.environ.get("REQUIRE_INTEGRATION_TESTS") == "1"
    if not test_db:
        msg = "TEST_DATABASE_URL is not configured."
        if ci_mode:
            pytest.fail(msg)
        pytest.skip(msg)
    return validate_test_database_url(
        test_db,
        dev_url=os.environ.get("DATABASE_URL"),
        migration_url=os.environ.get("MIGRATION_DATABASE_URL"),
    )


@pytest.fixture
async def seeded_test_db(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[tuple[AsyncEngine, async_sessionmaker[AsyncSession]], None]:
    db_url = _get_test_db_url()
    monkeypatch.setenv("MIGRATION_DATABASE_URL", db_url)
    monkeypatch.setenv("DATABASE_URL", db_url)
    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="testing",
        database_url=db_url,
    )
    engine = create_db_engine(settings)
    assert engine is not None

    async with engine.begin() as conn:
        await conn.execute(text(f"DROP SCHEMA IF EXISTS {APP_SCHEMA} CASCADE"))

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    await asyncio.to_thread(command.upgrade, cfg, "head")

    factory = create_session_factory(engine)
    try:
        yield engine, factory
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {APP_SCHEMA} CASCADE"))
        await dispose_db_engine(engine)
        get_settings.cache_clear()


@pytest.mark.integration
async def test_bulk_dataset_ingestion_idempotency_and_protection(
    seeded_test_db: tuple[AsyncEngine, async_sessionmaker[AsyncSession]],
) -> None:
    _, factory = seeded_test_db
    dataset = validate_and_analyze_dataset(DATASET_DIR)
    assert dataset.is_valid
    assert len(dataset.restaurants) == 120
    assert len(dataset.dishes) == 3000

    # 1. Dry-run must not mutate DB
    async with session_context(factory) as session:
        dry_summary = await ingest_dataset(session, dataset, batch_size=500, dry_run=True)
        assert dry_summary.restaurants_inserted == 120
        assert dry_summary.dishes_inserted == 3000
        assert dry_summary.db_restaurant_count == 0
        assert dry_summary.db_dish_count == 0

    # 2. Initial transactional bulk import
    async with session_context(factory) as session:
        initial = await ingest_dataset(session, dataset, batch_size=500, dry_run=False)
        assert initial.restaurants_inserted == 120
        assert initial.dishes_inserted == 3000
        assert initial.db_restaurant_count == 120
        assert initial.db_dish_count == 3000
        assert initial.batch_count == 7  # 1 restaurant batch + 6 dish batches

    print(
        f"\nInitial import: db_insert_ms={initial.db_insert_ms}, total_ms={initial.total_ms}, "
        f"batches={initial.batch_count}"
    )

    # Verify R001, D0001, and 25 dishes per restaurant
    async with session_context(factory) as session:
        r001 = await session.get(Restaurant, "R001")
        d0001 = await session.get(Dish, "D0001")
        assert r001 is not None and r001.open_hours == "10:00-23:00" and r001.price_band == 2
        assert d0001 is not None and d0001.restaurant_id == "R001" and d0001.price_paise == 34300

        counts_res = await session.execute(
            select(Dish.restaurant_id, func.count()).group_by(Dish.restaurant_id)
        )
        counts = dict(counts_res.fetchall())
        assert len(counts) == 120
        assert all(cnt == 25 for cnt in counts.values())

    # 3. Repeat import is idempotent
    async with session_context(factory) as session:
        repeat = await ingest_dataset(session, dataset, batch_size=500, dry_run=False)
        assert repeat.restaurants_inserted == 0
        assert repeat.restaurants_unchanged == 120
        assert repeat.dishes_inserted == 0
        assert repeat.dishes_unchanged == 3000
        assert repeat.restaurants_conflicting == 0
        assert repeat.dishes_conflicting == 0

    print(f"Repeat import: db_insert_ms={repeat.db_insert_ms}, total_ms={repeat.total_ms}")

    # 4. Operational edits and historical order snapshots are protected on re-import
    uid = uuid.uuid4()
    cart_id = uuid.uuid4()
    conf_id = uuid.uuid4()
    order_id = uuid.uuid4()
    now = datetime.now(UTC)

    async with session_context(factory) as session:
        r001 = await session.get(Restaurant, "R001")
        d0001 = await session.get(Dish, "D0001")
        assert r001 is not None and d0001 is not None
        r001.is_open = False
        d0001.price_paise = 50000

        session.add(User(id=uid, account_type="evaluation", role="CUSTOMER"))
        await session.flush()
        session.add(
            Cart(
                id=cart_id,
                user_id=uid,
                restaurant_id="R001",
                status=CartStatus.CHECKED_OUT.value,
            )
        )
        await session.flush()
        session.add(
            CheckoutConfirmation(
                id=conf_id,
                confirmation_digest="phase04_order_prot",
                user_id=uid,
                cart_id=cart_id,
                restaurant_id="R001",
                cart_version=1,
                profile_version=1,
                constraint_version=1,
                delivery_snapshot={"city": "Bengaluru"},
                items_snapshot=[],
                total_paise=50000,
                approval_stage=ApprovalStage.CONSUMED.value,
                expires_at=now + timedelta(minutes=10),
                consumed_at=now,
            )
        )
        await session.flush()
        session.add(
            Order(
                id=order_id,
                order_number="ORD-P4-1",
                user_id=uid,
                restaurant_id="R001",
                cart_id=cart_id,
                checkout_confirmation_id=conf_id,
                status=OrderStatus.PLACED.value,
                subtotal_paise=50000,
                delivery_fee_paise=0,
                total_paise=50000,
                delivery_snapshot={"city": "Bengaluru"},
                estimated_eta_minutes=20,
            )
        )
        await session.flush()
        session.add(
            OrderItem(
                order_id=order_id,
                dish_id="D0001",
                dish_name_snapshot="Mysore Masala Dosa",
                dietary_category_snapshot="veg",
                is_jain_friendly_snapshot=False,
                allergens_snapshot=[],
                unit_price_paise=50000,
                quantity=1,
                line_total_paise=50000,
            )
        )
        await session.commit()

    async with session_context(factory) as session:
        conflict_run = await ingest_dataset(session, dataset, batch_size=500, dry_run=False)
        assert conflict_run.restaurants_conflicting == 1
        assert conflict_run.dishes_conflicting == 1

    async with session_context(factory) as session:
        r001_after = await session.get(Restaurant, "R001")
        d0001_after = await session.get(Dish, "D0001")
        assert r001_after is not None and r001_after.is_open is False
        assert d0001_after is not None and d0001_after.price_paise == 50000
