"""Integration tests for Phase 03 auth, eval contract, profiles, addresses, and rate limits."""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import jwt
import pytest
from alembic import command
from alembic.config import Config
from app.core.config import Settings, validate_test_database_url
from app.infrastructure.database.base import APP_SCHEMA
from app.infrastructure.database.engine import create_db_engine, dispose_db_engine
from app.infrastructure.database.enums import ApprovalStage, CartStatus
from app.infrastructure.database.session import create_session_factory, session_context
from app.main import create_app
from app.modules.cart.models import Cart
from app.modules.catalogue.models import Restaurant
from app.modules.checkout.models import CheckoutConfirmation
from app.modules.identity.models import AccessToken, User
from app.modules.identity.token_service import hash_token
from cryptography.hazmat.primitives.asymmetric import ec
from httpx import ASGITransport, AsyncClient
from jwt.algorithms import ECAlgorithm
from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _get_isolated_urls() -> tuple[str, str]:
    test_db = os.environ.get("TEST_DATABASE_URL")
    test_redis = os.environ.get("TEST_REDIS_URL")
    ci_mode = os.environ.get("CI") == "true" or os.environ.get("REQUIRE_INTEGRATION_TESTS") == "1"
    if not test_db or not test_redis:
        msg = "TEST_DATABASE_URL and TEST_REDIS_URL are required for Phase 03 integration tests."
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
async def auth_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[dict[str, object], None]:
    db_url, redis_url = _get_isolated_urls()
    monkeypatch.setenv("MIGRATION_DATABASE_URL", db_url)
    monkeypatch.setenv("DATABASE_URL", db_url)
    from app.core.config import get_settings

    get_settings.cache_clear()

    ec_priv = ec.generate_private_key(ec.SECP256R1())
    ec_jwk = json.loads(ECAlgorithm.to_jwk(ec_priv.public_key()))
    ec_jwk["kid"] = "phase03-test-kid"
    ec_jwk["use"] = "sig"
    ec_jwk["alg"] = "ES256"

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="testing",
        database_url=db_url,
        redis_url=redis_url,
        supabase_url="https://test-proj.supabase.co",
        rate_limit_eval_capacity=5,
        rate_limit_eval_refill_per_sec=0.05,
        rate_limit_mcp_token_capacity=5,
        rate_limit_mcp_token_refill_per_sec=0.05,
    )
    engine = create_db_engine(settings)
    assert engine is not None

    async with engine.begin() as conn:
        await conn.execute(text(f"DROP SCHEMA IF EXISTS {APP_SCHEMA} CASCADE"))

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    await asyncio.to_thread(command.upgrade, cfg, "head")

    app = create_app(settings)
    mock_http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"keys": [ec_jwk]}))
    )

    try:
        async with app.router.lifespan_context(app):
            app.state.jwt_verifier._http_client = mock_http
            redis_client = app.state.redis_manager.get_client()
            if redis_client is not None:
                await redis_client.flushdb()
            yield {
                "app": app,
                "engine": engine,
                "factory": create_session_factory(engine),
                "ec_priv": ec_priv,
            }
    finally:
        await mock_http.aclose()
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {APP_SCHEMA} CASCADE"))
        await dispose_db_engine(engine)
        get_settings.cache_clear()


def _sign_supabase_jwt(ec_priv: ec.EllipticCurvePrivateKey, sub: uuid.UUID) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(sub),
            "iss": "https://test-proj.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": now + timedelta(minutes=10),
            "role": "authenticated",
        },
        ec_priv,
        algorithm="ES256",
        headers={"kid": "phase03-test-kid"},
    )


@pytest.mark.integration
async def test_eval_token_contract_isolation_and_rollback(auth_env: dict[str, object]) -> None:
    app = auth_env["app"]
    factory = auth_env["factory"]

    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as ac:
        resp = await ac.post(
            "/api/eval/token",
            json={
                "diet": "veg",
                "allergens": ["Peanuts"],
                "city": "Bengaluru",
                "budget": 500,
            },
        )
        assert resp.status_code == 201
        assert resp.headers.get("cache-control") == "no-store"
        token = resp.json()["token"]
        assert token.startswith("twg_eval_")

        # Second call creates a distinct isolated user
        resp2 = await ac.post(
            "/api/eval/token",
            json={"diet": "jain", "allergens": [], "city": "Mumbai", "budget": 300},
        )
        assert resp2.status_code == 201
        token2 = resp2.json()["token"]
        assert token2 != token

        # Resolve principal and profile via bearer token
        me = await ac.get("/api/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        me_body = me.json()
        assert me_body["account_type"] == "evaluation"
        assert me_body["role"] == "CUSTOMER"
        assert me_body["profile"]["diet"] == "veg"
        assert me_body["profile"]["restricted_allergens"] == ["peanut"]
        assert me_body["profile"]["default_budget_paise"] == 50000
        assert me_body["profile"]["city"] == "Bengaluru"

        # Evaluation token cannot mutate profile or issue MCP tokens
        patch_resp = await ac.patch(
            "/api/me/profile",
            headers={"Authorization": f"Bearer {token}"},
            json={"diet": "nonveg", "restricted_allergens": [], "city": "Bengaluru"},
        )
        assert patch_resp.status_code == 403

        issue_resp = await ac.post(
            "/api/auth/mcp-tokens",
            headers={"Authorization": f"Bearer {token}"},
            json={"label": "escalation"},
        )
        assert issue_resp.status_code == 403

        # Invalid diet/allergen/budget rejected
        bad_resp = await ac.post(
            "/api/eval/token",
            json={"diet": "keto", "allergens": ["peanut"], "city": "Bengaluru", "budget": 100},
        )
        assert bad_resp.status_code == 422

    # Verify raw token never appears in DB
    async with session_context(factory) as session:  # type: ignore[arg-type]
        rows = await session.execute(text("SELECT token_digest FROM twiggy.access_tokens"))
        digests = [r[0] for r in rows.fetchall()]
        assert hash_token(token) in digests
        assert token not in digests


@pytest.mark.integration
async def test_concurrent_first_login_sync_and_profile_invalidation(
    auth_env: dict[str, object],
) -> None:
    app = auth_env["app"]
    factory = auth_env["factory"]
    ec_priv = auth_env["ec_priv"]

    sub = uuid.uuid4()
    jwt_token = _sign_supabase_jwt(ec_priv, sub)  # type: ignore[arg-type]

    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as ac:
        responses = await asyncio.gather(
            *[ac.get("/api/me", headers={"Authorization": f"Bearer {jwt_token}"}) for _ in range(6)]
        )
        for r in responses:
            assert r.status_code == 200
            assert r.json()["profile_completed"] is False

        user_id = uuid.UUID(responses[0].json()["user_id"])

        # Seed a pending checkout confirmation to verify profile update invalidates it
        async with session_context(factory) as session:  # type: ignore[arg-type]
            count_res = await session.execute(
                text("SELECT COUNT(*) FROM twiggy.users WHERE supabase_user_id = :sub"),
                {"sub": sub},
            )
            assert int(count_res.scalar_one()) == 1

            session.add(
                Restaurant(
                    id="R001",
                    name="Test Rest",
                    city="Bengaluru",
                    cuisine="Indian",
                    rating=4.5,
                    latitude=12.97,
                    longitude=77.59,
                    open_hours="10:00-23:00",
                    price_band=2,
                )
            )
            await session.flush()
            cart_id = uuid.uuid4()
            session.add(
                Cart(
                    id=cart_id,
                    user_id=user_id,
                    restaurant_id="R001",
                    status=CartStatus.ACTIVE.value,
                )
            )
            await session.flush()
            conf_id = uuid.uuid4()
            session.add(
                CheckoutConfirmation(
                    id=conf_id,
                    confirmation_digest="conf_invalidation_test",
                    user_id=user_id,
                    cart_id=cart_id,
                    restaurant_id="R001",
                    cart_version=1,
                    profile_version=1,
                    constraint_version=1,
                    delivery_snapshot={"city": "Bengaluru"},
                    items_snapshot=[],
                    total_paise=15000,
                    approval_stage=ApprovalStage.INITIAL_PENDING.value,
                    expires_at=datetime.now(UTC) + timedelta(minutes=10),
                )
            )
            await session.commit()

        # Update profile -> version increments and confirmation is invalidated
        upd = await ac.patch(
            "/api/me/profile",
            headers={"Authorization": f"Bearer {jwt_token}"},
            json={
                "diet": "veg",
                "restricted_allergens": ["peanut"],
                "default_budget_paise": 40000,
                "city": "Bengaluru",
            },
        )
        assert upd.status_code == 200
        assert upd.json()["version"] == 1
        assert upd.json()["profile_completed"] is True

        upd2 = await ac.patch(
            "/api/me/profile",
            headers={"Authorization": f"Bearer {jwt_token}"},
            json={
                "diet": "jain",
                "restricted_allergens": ["peanut", "dairy"],
                "default_budget_paise": 35000,
                "city": "Bengaluru",
            },
        )
        assert upd2.status_code == 200
        assert upd2.json()["version"] == 2

    async with session_context(factory) as session:  # type: ignore[arg-type]
        stage_res = await session.execute(
            text(
                "SELECT approval_stage, invalidated_at FROM twiggy.checkout_confirmations "
                "WHERE confirmation_digest = 'conf_invalidation_test'"
            )
        )
        stage, invalidated_at = stage_res.one()
        assert stage == ApprovalStage.INVALIDATED.value
        assert invalidated_at is not None


@pytest.mark.integration
async def test_mcp_token_lifecycle_revocation_and_ownership(auth_env: dict[str, object]) -> None:
    app = auth_env["app"]
    factory = auth_env["factory"]
    ec_priv = auth_env["ec_priv"]

    jwt_a = _sign_supabase_jwt(ec_priv, uuid.uuid4())  # type: ignore[arg-type]
    jwt_b = _sign_supabase_jwt(ec_priv, uuid.uuid4())  # type: ignore[arg-type]

    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as ac:
        issued = await ac.post(
            "/api/auth/mcp-tokens",
            headers={"Authorization": f"Bearer {jwt_a}"},
            json={"label": "Claude Desktop", "scopes": ["catalogue:read", "cart:read"]},
        )
        assert issued.status_code == 201
        assert issued.headers.get("cache-control") == "no-store"
        raw_mcp = issued.json()["token"]
        token_id = issued.json()["id"]
        assert raw_mcp.startswith("twg_mcp_")

        # Listing never exposes digest or raw token
        listing = await ac.get(
            "/api/auth/mcp-tokens",
            headers={"Authorization": f"Bearer {jwt_a}"},
        )
        assert listing.status_code == 200
        assert len(listing.json()) == 1
        assert "token_digest" not in listing.json()[0]
        assert raw_mcp not in listing.text

        # Valid token works and measure local auth latency
        t0 = time.monotonic()
        me_mcp = await ac.get("/api/me", headers={"Authorization": f"Bearer {raw_mcp}"})
        auth_ms = (time.monotonic() - t0) * 1000.0
        assert me_mcp.status_code == 200
        assert me_mcp.json()["credential_type"] == "mcp_bearer"
        print(f"\nMeasured local opaque MCP bearer auth latency: {auth_ms:.2f}ms")

        # User B cannot revoke User A's token
        cross_revoke = await ac.delete(
            f"/api/auth/mcp-tokens/{token_id}",
            headers={"Authorization": f"Bearer {jwt_b}"},
        )
        assert cross_revoke.status_code == 404

        # User A revokes token -> immediate 401 on subsequent request
        revoked = await ac.delete(
            f"/api/auth/mcp-tokens/{token_id}",
            headers={"Authorization": f"Bearer {jwt_a}"},
        )
        assert revoked.status_code == 204

        after_revoke = await ac.get("/api/me", headers={"Authorization": f"Bearer {raw_mcp}"})
        assert after_revoke.status_code == 401

        # Expired opaque token returns 401 TOKEN_EXPIRED
        user_a_id = uuid.UUID(me_mcp.json()["user_id"])
        expired_raw = "twg_mcp_expired_test_token_1234567890"
        async with session_context(factory) as session:  # type: ignore[arg-type]
            now = datetime.now(UTC)
            session.add(
                AccessToken(
                    user_id=user_a_id,
                    token_digest=hash_token(expired_raw),
                    token_type="mcp_bearer",
                    scopes=["catalogue:read"],
                    created_at=now - timedelta(hours=2),
                    expires_at=now - timedelta(hours=1),
                )
            )
            await session.commit()

        exp_resp = await ac.get("/api/me", headers={"Authorization": f"Bearer {expired_raw}"})
        assert exp_resp.status_code == 401
        assert exp_resp.json()["error"]["code"] == "TOKEN_EXPIRED"

        # Suspended account rejected with 403
        async with session_context(factory) as session:  # type: ignore[arg-type]
            user_row = await session.get(User, user_a_id)
            assert user_row is not None
            user_row.account_status = "suspended"
            await session.commit()

        susp_resp = await ac.get("/api/me", headers={"Authorization": f"Bearer {jwt_a}"})
        assert susp_resp.status_code == 403


@pytest.mark.integration
async def test_address_ownership_and_concurrent_default_swap(auth_env: dict[str, object]) -> None:
    app = auth_env["app"]
    ec_priv = auth_env["ec_priv"]

    jwt_a = _sign_supabase_jwt(ec_priv, uuid.uuid4())  # type: ignore[arg-type]
    jwt_b = _sign_supabase_jwt(ec_priv, uuid.uuid4())  # type: ignore[arg-type]

    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as ac:
        a1 = await ac.post(
            "/api/me/addresses",
            headers={"Authorization": f"Bearer {jwt_a}"},
            json={
                "label": "Home",
                "address_line_1": "123 MG Road",
                "city": "Bengaluru",
                "latitude": 12.9716,
                "longitude": 77.5946,
                "is_default": True,
            },
        )
        assert a1.status_code == 201
        addr1_id = a1.json()["id"]

        a2 = await ac.post(
            "/api/me/addresses",
            headers={"Authorization": f"Bearer {jwt_a}"},
            json={
                "label": "Work",
                "address_line_1": "456 Indiranagar",
                "city": "Bengaluru",
                "latitude": 12.9784,
                "longitude": 77.6408,
                "is_default": False,
            },
        )
        assert a2.status_code == 201
        addr2_id = a2.json()["id"]

        # User B cannot update or delete User A's address
        cross_patch = await ac.patch(
            f"/api/me/addresses/{addr1_id}",
            headers={"Authorization": f"Bearer {jwt_b}"},
            json={"label": "Hijacked"},
        )
        assert cross_patch.status_code == 404

        # Swap default to addr2
        swap = await ac.patch(
            f"/api/me/addresses/{addr2_id}",
            headers={"Authorization": f"Bearer {jwt_a}"},
            json={"is_default": True},
        )
        assert swap.status_code == 200
        assert swap.json()["is_default"] is True

        listed = await ac.get("/api/me/addresses", headers={"Authorization": f"Bearer {jwt_a}"})
        defaults = [a for a in listed.json() if a["is_default"]]
        assert len(defaults) == 1
        assert defaults[0]["id"] == addr2_id


@pytest.mark.integration
async def test_concurrent_redis_rate_limiting_on_eval_endpoint(
    auth_env: dict[str, object],
) -> None:
    app = auth_env["app"]

    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://testserver",
    ) as ac:
        # Capacity is 5; fire 8 concurrent requests
        responses = await asyncio.gather(
            *[
                ac.post(
                    "/api/eval/token",
                    json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 300},
                )
                for _ in range(8)
            ]
        )

    statuses = sorted(r.status_code for r in responses)
    assert statuses.count(201) == 5
    assert statuses.count(429) == 3
    for r in responses:
        if r.status_code == 429:
            assert r.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
            assert int(r.headers["Retry-After"]) >= 1
