"""PostgreSQL integration tests for migrations, invariants, concurrency, and query plans."""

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
from app.core.config import Settings, validate_test_database_url
from app.infrastructure.database.base import APP_SCHEMA
from app.infrastructure.database.engine import create_db_engine, dispose_db_engine
from app.infrastructure.database.enums import (
    AccountType,
    ApprovalStage,
    CartStatus,
    DeliveryAssignmentStatus,
    DietType,
    DishDietaryCategory,
    OrderStatus,
    OutboxStatus,
    UserRole,
)
from app.infrastructure.database.session import create_session_factory, session_context
from app.infrastructure.events.models import OutboxEvent
from app.modules.cart.models import Cart, CartItem
from app.modules.catalogue.models import Dish, Restaurant
from app.modules.checkout.models import CheckoutConfirmation
from app.modules.identity.models import AccessToken, Address, User, UserProfile
from app.modules.logistics.models import DeliveryAssignment, Rider
from app.modules.orders.models import Order, OrderItem
from app.modules.payments.models import PaymentWebhookEvent
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[2]

EXPECTED_TABLES: set[str] = {
    "users",
    "user_profiles",
    "addresses",
    "access_tokens",
    "restaurant_memberships",
    "restaurants",
    "dishes",
    "carts",
    "cart_items",
    "cart_idempotency_keys",
    "order_constraints",
    "checkout_confirmations",
    "authorization_challenges",
    "approval_events",
    "orders",
    "order_items",
    "order_status_events",
    "payment_sessions",
    "payments",
    "payment_webhook_events",
    "refunds",
    "restaurant_order_operations",
    "riders",
    "delivery_assignments",
    "delivery_routes",
    "rider_location_events",
    "support_tickets",
    "support_ticket_events",
    "conversations",
    "conversation_messages",
    "tool_execution_logs",
    "inference_usage",
    "security_incidents",
    "account_risk_states",
    "security_model_versions",
    "audit_logs",
    "outbox_events",
    "notifications",
}


def _get_test_db_url() -> str:
    test_db = os.environ.get("TEST_DATABASE_URL")
    ci_mode = os.environ.get("CI") == "true" or os.environ.get("REQUIRE_INTEGRATION_TESTS") == "1"
    if not test_db:
        msg = "TEST_DATABASE_URL is not configured."
        if ci_mode:
            pytest.fail(f"{msg} Database schema tests cannot be skipped when CI is enabled.")
        pytest.skip(msg)
    return validate_test_database_url(
        test_db,
        dev_url=os.environ.get("DATABASE_URL"),
        migration_url=os.environ.get("MIGRATION_DATABASE_URL"),
    )


def _alembic_config(db_url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


@pytest.fixture
async def migrated_db(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[tuple[AsyncEngine, async_sessionmaker[AsyncSession], str], None]:
    """Run Alembic upgrade head on an isolated test DB and reset schema after."""
    db_url = _get_test_db_url()
    monkeypatch.setenv("MIGRATION_DATABASE_URL", db_url)
    monkeypatch.setenv("DATABASE_URL", db_url)
    from app.core.config import get_settings

    get_settings.cache_clear()

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="testing",
        database_url=db_url,
        db_pool_size=5,
        db_max_overflow=5,
    )
    engine = create_db_engine(settings)
    assert engine is not None

    async with engine.begin() as conn:
        await conn.execute(text(f"DROP SCHEMA IF EXISTS {APP_SCHEMA} CASCADE"))

    cfg = _alembic_config(db_url)
    await asyncio.to_thread(command.upgrade, cfg, "head")

    factory = create_session_factory(engine)
    try:
        yield engine, factory, db_url
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {APP_SCHEMA} CASCADE"))
        await dispose_db_engine(engine)
        get_settings.cache_clear()


@pytest.mark.integration
async def test_migration_integrity_and_supabase_schema_exclusion(
    migrated_db: tuple[AsyncEngine, async_sessionmaker[AsyncSession], str],
) -> None:
    engine, factory, db_url = migrated_db
    cfg = _alembic_config(db_url)

    async with session_context(factory) as session:
        res = await session.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = :schema AND table_name != 'alembic_version'"
            ),
            {"schema": APP_SCHEMA},
        )
        tables = {row[0] for row in res.fetchall()}

    assert tables == EXPECTED_TABLES
    assert len(tables) == 38

    # Simulate a Supabase-managed schema object and verify Alembic ignores it
    async with engine.begin() as conn:
        await conn.execute(text("CREATE SCHEMA IF NOT EXISTS auth"))
        await conn.execute(
            text("CREATE TABLE IF NOT EXISTS auth.dummy_users (id UUID PRIMARY KEY)")
        )

    try:
        await asyncio.to_thread(command.check, cfg)
        await asyncio.to_thread(command.downgrade, cfg, "base")
        await asyncio.to_thread(command.upgrade, cfg, "head")
        await asyncio.to_thread(command.check, cfg)

        async with session_context(factory) as session:
            auth_exists = await session.execute(
                text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema = 'auth' AND table_name = 'dummy_users'"
                )
            )
            assert int(auth_exists.scalar_one()) == 1
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DROP SCHEMA IF EXISTS auth CASCADE"))


@pytest.mark.integration
async def test_identity_security_and_catalogue_check_constraints(
    migrated_db: tuple[AsyncEngine, async_sessionmaker[AsyncSession], str],
) -> None:
    _, factory, _ = migrated_db

    # Evaluation user cannot hold privileged role
    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                User(
                    account_type=AccountType.EVALUATION.value,
                    role=UserRole.ADMIN.value,
                    supabase_user_id=None,
                )
            )
            await session.flush()

    # Registered user requires supabase_user_id
    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                User(
                    account_type=AccountType.REGISTERED.value,
                    role=UserRole.CUSTOMER.value,
                    supabase_user_id=None,
                )
            )
            await session.flush()

    # Duplicate token digest fails
    user_id = uuid.uuid4()
    async with session_context(factory) as session:
        session.add(
            User(
                id=user_id,
                account_type=AccountType.EVALUATION.value,
                role=UserRole.CUSTOMER.value,
            )
        )
        session.add(
            UserProfile(
                user_id=user_id,
                diet=DietType.VEG.value,
                restricted_allergens=["peanut"],
                city="Bengaluru",
            )
        )
        await session.commit()

    now = datetime.now(UTC)
    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                AccessToken(
                    user_id=user_id,
                    token_digest="sha256_same_digest",
                    token_type="eval_bearer",
                    expires_at=now + timedelta(hours=1),
                )
            )
            session.add(
                AccessToken(
                    user_id=user_id,
                    token_digest="sha256_same_digest",
                    token_type="eval_bearer",
                    expires_at=now + timedelta(hours=2),
                )
            )
            await session.flush()

    # Invalid coordinates on Restaurant fail
    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                Restaurant(
                    id="R_BAD",
                    name="Bad Coords",
                    city="Bengaluru",
                    cuisine="South Indian",
                    rating=4.5,
                    latitude=99.0,
                    longitude=77.5,
                    open_hours="10:00-23:00",
                    price_band=2,
                )
            )
            await session.flush()

    # Jain-friendly nonveg dish fails, invalid allergen fails, negative price fails
    async with session_context(factory) as session:
        session.add(
            Restaurant(
                id="R001",
                name="Spice Garden",
                city="Bengaluru",
                cuisine="North Indian",
                rating=4.4,
                latitude=12.9716,
                longitude=77.5946,
                open_hours="10:00-23:00",
                price_band=2,
            )
        )
        await session.commit()

    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                Dish(
                    id="D_JAIN_BAD",
                    restaurant_id="R001",
                    name="Bad Jain Dish",
                    dietary_category=DishDietaryCategory.NONVEG.value,
                    is_jain_friendly=True,
                    allergens=[],
                    price_paise=15000,
                    prep_time_minutes=20,
                    rating=4.2,
                )
            )
            await session.flush()

    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                Dish(
                    id="D_ALLERGEN_BAD",
                    restaurant_id="R001",
                    name="Bad Allergen",
                    dietary_category=DishDietaryCategory.VEG.value,
                    allergens=["unknown_allergen"],
                    price_paise=15000,
                    prep_time_minutes=20,
                    rating=4.2,
                )
            )
            await session.flush()

    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                Dish(
                    id="D_PRICE_BAD",
                    restaurant_id="R001",
                    name="Negative Price",
                    dietary_category=DishDietaryCategory.VEG.value,
                    allergens=None,
                    price_paise=-100,
                    prep_time_minutes=20,
                    rating=4.2,
                )
            )
            await session.flush()

    # Unknown allergen (NULL) vs explicit empty ([]) are preserved distinctly
    async with session_context(factory) as session:
        session.add(
            Dish(
                id="D0001",
                restaurant_id="R001",
                name="Unknown Allergen Dish",
                dietary_category=DishDietaryCategory.VEG.value,
                allergens=None,
                price_paise=12000,
                prep_time_minutes=15,
                rating=4.5,
            )
        )
        session.add(
            Dish(
                id="D0002",
                restaurant_id="R001",
                name="Explicitly Allergen Free Dish",
                dietary_category=DishDietaryCategory.VEG.value,
                allergens=[],
                price_paise=14000,
                prep_time_minutes=15,
                rating=4.6,
            )
        )
        await session.commit()

    async with session_context(factory) as session:
        d1 = await session.get(Dish, "D0001")
        d2 = await session.get(Dish, "D0002")
        assert d1 is not None and d1.allergens is None
        assert d2 is not None and d2.allergens == []


@pytest.mark.integration
async def test_cart_single_restaurant_and_concurrency_invariants(
    migrated_db: tuple[AsyncEngine, async_sessionmaker[AsyncSession], str],
) -> None:
    _, factory, _ = migrated_db

    user_id = uuid.uuid4()
    async with session_context(factory) as session:
        session.add(
            User(
                id=user_id,
                account_type=AccountType.EVALUATION.value,
                role=UserRole.CUSTOMER.value,
            )
        )
        session.add(
            Restaurant(
                id="R001",
                name="R1",
                city="Bengaluru",
                cuisine="Indian",
                rating=4.5,
                latitude=12.97,
                longitude=77.59,
                open_hours="10:00-23:00",
                price_band=2,
            )
        )
        session.add(
            Restaurant(
                id="R002",
                name="R2",
                city="Bengaluru",
                cuisine="Chinese",
                rating=4.3,
                latitude=12.98,
                longitude=77.60,
                open_hours="10:00-23:00",
                price_band=2,
            )
        )
        session.add(
            Dish(
                id="D0001",
                restaurant_id="R001",
                name="Dish 1",
                dietary_category="veg",
                allergens=[],
                price_paise=10000,
                prep_time_minutes=15,
                rating=4.5,
            )
        )
        session.add(
            Dish(
                id="D0002",
                restaurant_id="R002",
                name="Dish 2",
                dietary_category="veg",
                allergens=[],
                price_paise=12000,
                prep_time_minutes=15,
                rating=4.4,
            )
        )
        await session.commit()

    # Concurrent attempts to create an active cart for the same user: exactly one succeeds
    async def try_create_cart(rest_id: str) -> bool:
        try:
            async with session_context(factory) as session:
                session.add(
                    Cart(
                        user_id=user_id,
                        restaurant_id=rest_id,
                        status=CartStatus.ACTIVE.value,
                    )
                )
                await session.commit()
                return True
        except IntegrityError:
            return False

    outcomes = await asyncio.gather(try_create_cart("R001"), try_create_cart("R002"))
    assert sorted(outcomes) == [False, True]

    # Fetch the winning active cart
    async with session_context(factory) as session:
        res = await session.execute(
            text(
                "SELECT id, restaurant_id FROM twiggy.carts "
                "WHERE user_id = :uid AND status = 'active'"
            ),
            {"uid": user_id},
        )
        cart_id, winning_rest = res.one()

    other_dish = "D0002" if winning_rest == "R001" else "D0001"
    valid_dish = "D0001" if winning_rest == "R001" else "D0002"

    # Cross-restaurant dish insertion must fail via composite FK
    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                CartItem(
                    cart_id=cart_id,
                    restaurant_id=winning_rest,
                    dish_id=other_dish,
                    quantity=1,
                    unit_price_paise=10000,
                )
            )
            await session.flush()

    # Invalid quantity (0) fails
    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                CartItem(
                    cart_id=cart_id,
                    restaurant_id=winning_rest,
                    dish_id=valid_dish,
                    quantity=0,
                    unit_price_paise=10000,
                )
            )
            await session.flush()

    # Duplicate dish in same cart fails
    async with session_context(factory) as session:
        session.add(
            CartItem(
                cart_id=cart_id,
                restaurant_id=winning_rest,
                dish_id=valid_dish,
                quantity=2,
                unit_price_paise=10000,
            )
        )
        await session.commit()

    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                CartItem(
                    cart_id=cart_id,
                    restaurant_id=winning_rest,
                    dish_id=valid_dish,
                    quantity=1,
                    unit_price_paise=10000,
                )
            )
            await session.flush()


@pytest.mark.integration
async def test_orders_snapshots_confirmations_logistics_and_webhooks(
    migrated_db: tuple[AsyncEngine, async_sessionmaker[AsyncSession], str],
) -> None:
    _, factory, _ = migrated_db

    user_a = uuid.uuid4()
    user_b = uuid.uuid4()
    cart_id = uuid.uuid4()
    conf_id = uuid.uuid4()
    order_id = uuid.uuid4()
    now = datetime.now(UTC)

    async with session_context(factory) as session:
        session.add_all(
            [
                User(id=user_a, account_type="evaluation", role="CUSTOMER"),
                User(id=user_b, account_type="evaluation", role="CUSTOMER"),
                Restaurant(
                    id="R001",
                    name="R1",
                    city="Bengaluru",
                    cuisine="Indian",
                    rating=4.5,
                    latitude=12.97,
                    longitude=77.59,
                    open_hours="10:00-23:00",
                    price_band=2,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                Dish(
                    id="D0001",
                    restaurant_id="R001",
                    name="Original Dish Name",
                    dietary_category="veg",
                    allergens=[],
                    price_paise=25000,
                    prep_time_minutes=15,
                    rating=4.5,
                ),
                Cart(
                    id=cart_id,
                    user_id=user_a,
                    restaurant_id="R001",
                    status=CartStatus.CHECKED_OUT.value,
                    version=1,
                ),
            ]
        )
        await session.commit()

    async with session_context(factory) as session:
        session.add(
            CheckoutConfirmation(
                id=conf_id,
                confirmation_digest="conf_digest_1",
                user_id=user_a,
                cart_id=cart_id,
                restaurant_id="R001",
                cart_version=1,
                profile_version=1,
                constraint_version=1,
                delivery_snapshot={"city": "Bengaluru"},
                items_snapshot=[{"dish_id": "D0001", "qty": 2}],
                total_paise=50000,
                approval_stage=ApprovalStage.CONSUMED.value,
                expires_at=now + timedelta(minutes=10),
                consumed_at=now,
            )
        )
        await session.commit()

    # Cross-user order referencing user_a's confirmation must fail
    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                Order(
                    order_number="ORD-CROSS",
                    user_id=user_b,
                    restaurant_id="R001",
                    cart_id=cart_id,
                    checkout_confirmation_id=conf_id,
                    status=OrderStatus.PLACED.value,
                    subtotal_paise=50000,
                    delivery_fee_paise=0,
                    total_paise=50000,
                    delivery_snapshot={"city": "Bengaluru"},
                    estimated_eta_minutes=25,
                )
            )
            await session.flush()

    # Create valid order + snapshot item
    async with session_context(factory) as session:
        session.add(
            Order(
                id=order_id,
                order_number="ORD-0001",
                user_id=user_a,
                restaurant_id="R001",
                cart_id=cart_id,
                checkout_confirmation_id=conf_id,
                status=OrderStatus.PLACED.value,
                subtotal_paise=50000,
                delivery_fee_paise=0,
                total_paise=50000,
                delivery_snapshot={"city": "Bengaluru"},
                estimated_eta_minutes=25,
            )
        )
        session.add(
            OrderItem(
                order_id=order_id,
                dish_id="D0001",
                dish_name_snapshot="Original Dish Name",
                dietary_category_snapshot="veg",
                is_jain_friendly_snapshot=False,
                allergens_snapshot=[],
                unit_price_paise=25000,
                quantity=2,
                line_total_paise=50000,
            )
        )
        await session.commit()

    # Duplicate order for same confirmation must fail
    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                Order(
                    order_number="ORD-DUP",
                    user_id=user_a,
                    restaurant_id="R001",
                    cart_id=cart_id,
                    checkout_confirmation_id=conf_id,
                    status=OrderStatus.PLACED.value,
                    subtotal_paise=50000,
                    delivery_fee_paise=0,
                    total_paise=50000,
                    delivery_snapshot={"city": "Bengaluru"},
                    estimated_eta_minutes=25,
                )
            )
            await session.flush()

    # Inconsistent line_total_paise fails
    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                OrderItem(
                    order_id=order_id,
                    dish_id="D0001",
                    dish_name_snapshot="Mismatch",
                    dietary_category_snapshot="veg",
                    is_jain_friendly_snapshot=False,
                    allergens_snapshot=[],
                    unit_price_paise=25000,
                    quantity=2,
                    line_total_paise=49999,
                )
            )
            await session.flush()

    # Catalogue update does NOT alter historical order_item snapshot; deleting Dish fails
    async with session_context(factory) as session:
        dish = await session.get(Dish, "D0001")
        assert dish is not None
        dish.price_paise = 99900
        dish.name = "Renamed Dish"
        await session.commit()

    async with session_context(factory) as session:
        res = await session.execute(
            text(
                "SELECT dish_name_snapshot, unit_price_paise "
                "FROM twiggy.order_items WHERE order_id = :oid"
            ),
            {"oid": order_id},
        )
        name_snap, price_snap = res.one()
        assert name_snap == "Original Dish Name"
        assert price_snap == 25000

    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            dish = await session.get(Dish, "D0001")
            await session.delete(dish)
            await session.flush()

    # Duplicate provider webhook event fails
    async with session_context(factory) as session:
        session.add(
            PaymentWebhookEvent(
                provider="razorpay",
                provider_event_id="evt_123",
                event_type="payment.captured",
                payload_sanitized={"id": "evt_123"},
            )
        )
        await session.commit()

    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                PaymentWebhookEvent(
                    provider="razorpay",
                    provider_event_id="evt_123",
                    event_type="payment.captured",
                    payload_sanitized={"id": "evt_123"},
                )
            )
            await session.flush()

    # Conflicting active delivery assignment fails
    rider_a = uuid.uuid4()
    rider_b = uuid.uuid4()
    async with session_context(factory) as session:
        session.add_all(
            [
                Rider(
                    id=rider_a,
                    display_name="Rider A",
                    city="Bengaluru",
                    availability="available",
                ),
                Rider(
                    id=rider_b,
                    display_name="Rider B",
                    city="Bengaluru",
                    availability="available",
                ),
            ]
        )
        await session.commit()

    async with session_context(factory) as session:
        session.add(
            DeliveryAssignment(
                order_id=order_id,
                rider_id=rider_a,
                status=DeliveryAssignmentStatus.ASSIGNED.value,
            )
        )
        await session.commit()

    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                DeliveryAssignment(
                    order_id=order_id,
                    rider_id=rider_b,
                    status=DeliveryAssignmentStatus.ASSIGNED.value,
                )
            )
            await session.flush()

    # Single default address per user partial unique index
    async with session_context(factory) as session:
        session.add(
            Address(
                user_id=user_a,
                label="Home",
                address_line_1="123 MG Road",
                city="Bengaluru",
                latitude=12.9716,
                longitude=77.5946,
                is_default=True,
            )
        )
        await session.commit()

    with pytest.raises(IntegrityError):
        async with session_context(factory) as session:
            session.add(
                Address(
                    user_id=user_a,
                    label="Work",
                    address_line_1="456 Indiranagar",
                    city="Bengaluru",
                    latitude=12.9784,
                    longitude=77.6408,
                    is_default=True,
                )
            )
            await session.flush()


@pytest.mark.integration
async def test_explain_analyze_core_query_plans(
    migrated_db: tuple[AsyncEngine, async_sessionmaker[AsyncSession], str],
) -> None:
    _, factory, _ = migrated_db

    user_id = uuid.uuid4()
    cart_id = uuid.uuid4()
    conf_id = uuid.uuid4()
    now = datetime.now(UTC)

    # Seed small disposable synthetic records for EXPLAIN ANALYZE
    async with session_context(factory) as session:
        session.add(User(id=user_id, account_type="evaluation", role="CUSTOMER"))
        for i in range(1, 21):
            rest_id = f"R{i:03d}"
            session.add(
                Restaurant(
                    id=rest_id,
                    name=f"Rest {i}",
                    city="Bengaluru" if i % 2 == 0 else "Mumbai",
                    cuisine="Indian",
                    rating=4.2,
                    latitude=12.97,
                    longitude=77.59,
                    is_open=(i % 3 != 0),
                    open_hours="10:00-23:00",
                    price_band=2,
                )
            )
            for j in range(1, 6):
                dish_id = f"D{i:03d}{j:02d}"
                session.add(
                    Dish(
                        id=dish_id,
                        restaurant_id=rest_id,
                        name=f"Dish {dish_id}",
                        dietary_category="veg" if j % 2 == 0 else "nonveg",
                        allergens=["peanut"] if j == 1 else [],
                        price_paise=10000 + j * 5000,
                        prep_time_minutes=20,
                        rating=4.3,
                        is_available=True,
                    )
                )
        await session.flush()
        session.add(
            Cart(id=cart_id, user_id=user_id, restaurant_id="R002", status="active", version=1)
        )
        session.add(
            OutboxEvent(
                aggregate_type="order",
                aggregate_id=str(uuid.uuid4()),
                event_type="ORDER_PLACED",
                payload={"ok": True},
                status=OutboxStatus.PENDING.value,
                available_at=now - timedelta(seconds=5),
            )
        )
        await session.commit()

        # Also add one checked-out cart + confirmation + order for order history & transition plans
        checked_cart = uuid.uuid4()
        session.add(
            Cart(
                id=checked_cart,
                user_id=user_id,
                restaurant_id="R002",
                status="checked_out",
                version=1,
            )
        )
        await session.flush()
        session.add(
            CheckoutConfirmation(
                id=conf_id,
                confirmation_digest="plan_conf_1",
                user_id=user_id,
                cart_id=checked_cart,
                restaurant_id="R002",
                cart_version=1,
                profile_version=1,
                constraint_version=1,
                delivery_snapshot={"city": "Bengaluru"},
                items_snapshot=[],
                total_paise=20000,
                approval_stage="consumed",
                expires_at=now + timedelta(minutes=10),
                consumed_at=now,
            )
        )
        await session.flush()
        session.add(
            Order(
                order_number="ORD-PLAN-1",
                user_id=user_id,
                restaurant_id="R002",
                cart_id=checked_cart,
                checkout_confirmation_id=conf_id,
                status=OrderStatus.PLACED.value,
                subtotal_paise=20000,
                delivery_fee_paise=0,
                total_paise=20000,
                delivery_snapshot={"city": "Bengaluru"},
                estimated_eta_minutes=25,
                next_transition_at=now - timedelta(seconds=1),
            )
        )
        await session.commit()

    queries = {
        "catalogue_candidates": (
            "EXPLAIN (ANALYZE, FORMAT TEXT) "
            "SELECT d.id, d.name, d.price_paise, r.id "
            "FROM twiggy.dishes d "
            "JOIN twiggy.restaurants r ON r.id = d.restaurant_id "
            "WHERE r.city = 'Bengaluru' AND r.is_open = true "
            "AND d.is_available = true AND d.dietary_category = 'veg' "
            "AND d.price_paise <= 30000 "
            "AND d.allergens IS NOT NULL "
            "AND NOT (d.allergens::text[] && ARRAY['peanut']::text[]) "
            "LIMIT 20",
            {},
        ),
        "active_cart_lookup": (
            "EXPLAIN (ANALYZE, FORMAT TEXT) "
            "SELECT id, restaurant_id, version FROM twiggy.carts "
            "WHERE user_id = :uid AND status = 'active'",
            {"uid": user_id},
        ),
        "user_order_history": (
            "EXPLAIN (ANALYZE, FORMAT TEXT) "
            "SELECT id, order_number, status, total_paise FROM twiggy.orders "
            "WHERE user_id = :uid ORDER BY created_at DESC LIMIT 20",
            {"uid": user_id},
        ),
        "due_order_transitions": (
            "EXPLAIN (ANALYZE, FORMAT TEXT) "
            "SELECT id, status FROM twiggy.orders "
            "WHERE status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY') "
            "AND next_transition_at IS NOT NULL AND next_transition_at <= now() "
            "ORDER BY next_transition_at ASC LIMIT 50",
            {},
        ),
        "pending_outbox_events": (
            "EXPLAIN (ANALYZE, FORMAT TEXT) "
            "SELECT id, event_type FROM twiggy.outbox_events "
            "WHERE status IN ('pending', 'retry') AND available_at <= now() "
            "ORDER BY available_at ASC, created_at ASC LIMIT 50",
            {},
        ),
    }

    async with session_context(factory) as session:
        for label, (sql, params) in queries.items():
            res = await session.execute(text(sql), params)
            plan_lines = [row[0] for row in res.fetchall()]
            assert plan_lines, f"Empty plan for {label}"
            print(f"\n--- EXPLAIN ANALYZE: {label} ---")
            for line in plan_lines:
                print(line)
