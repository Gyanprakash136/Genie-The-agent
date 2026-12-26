"""Unit tests for opaque tokens, normalization, authorization, and rate limiting."""

from __future__ import annotations

import uuid

import pytest
from app.core.config import Settings
from app.core.exceptions import AuthorizationError
from app.infrastructure.database.enums import AccountStatus, AccountType, TokenType, UserRole
from app.infrastructure.redis.client import RedisClientManager
from app.infrastructure.redis.rate_limiter import RateLimiter, extract_client_ip
from app.modules.identity.authorization import (
    require_resource_owner,
    require_role,
    require_scope,
)
from app.modules.identity.exceptions import InsufficientScopeError
from app.modules.identity.schemas import (
    AuthPrincipal,
    inr_to_paise,
    normalize_allergens,
    normalize_city,
)
from app.modules.identity.token_service import (
    generate_opaque_token,
    hash_token,
    is_opaque_twiggy_token,
)
from starlette.requests import Request


@pytest.mark.unit
def test_opaque_token_entropy_prefix_and_digest() -> None:
    mcp_tok = generate_opaque_token(TokenType.MCP_BEARER)
    eval_tok = generate_opaque_token(TokenType.EVAL_BEARER)
    assert mcp_tok.startswith("twg_mcp_")
    assert eval_tok.startswith("twg_eval_")
    assert len(mcp_tok) >= 50
    assert is_opaque_twiggy_token(mcp_tok)
    assert is_opaque_twiggy_token(eval_tok)
    assert not is_opaque_twiggy_token("eyJhbGciOiJFUzI1NiJ9.a.b")

    d1 = hash_token(mcp_tok)
    d2 = hash_token(mcp_tok)
    assert d1 == d2
    assert len(d1) == 64
    assert mcp_tok not in d1


@pytest.mark.unit
def test_normalization_and_paise_conversion() -> None:
    assert inr_to_paise(300) == 30000
    assert inr_to_paise("1999.99") == 199999
    assert inr_to_paise(0) == 0

    with pytest.raises(ValueError):
        inr_to_paise(-1)
    with pytest.raises(ValueError):
        inr_to_paise("12.345")

    assert normalize_city("  bangalore ") == "Bengaluru"
    assert normalize_city("New Delhi") == "Delhi"
    with pytest.raises(ValueError):
        normalize_city("Atlantis")

    assert normalize_allergens(["Peanuts", "peanut", "Tree Nuts", "Milk"]) == [
        "peanut",
        "tree_nut",
        "dairy",
    ]
    with pytest.raises(ValueError):
        normalize_allergens(["kryptonite"])


@pytest.mark.unit
async def test_authorization_primitives() -> None:
    uid = uuid.uuid4()
    other_uid = uuid.uuid4()
    principal = AuthPrincipal(
        user_id=uid,
        supabase_user_id=None,
        account_type=AccountType.EVALUATION,
        account_status=AccountStatus.ACTIVE,
        role=UserRole.CUSTOMER,
        credential_type="eval_bearer",
        scopes=frozenset({"catalogue:read", "cart:read"}),
    )

    require_resource_owner(uid, principal)
    with pytest.raises(AuthorizationError):
        require_resource_owner(other_uid, principal)

    role_dep = require_role(UserRole.ADMIN)
    with pytest.raises(AuthorizationError):
        await role_dep(principal)

    scope_ok = require_scope("catalogue:read")
    assert await scope_ok(principal) == principal

    scope_bad = require_scope("profile:write")
    with pytest.raises(InsufficientScopeError):
        await scope_bad(principal)


@pytest.mark.unit
async def test_rate_limiter_fallback_and_trusted_proxy_ip(base_settings: Settings) -> None:
    limiter = RateLimiter(RedisClientManager(base_settings))

    for _ in range(3):
        allowed, _ = await limiter.check_limit(
            key="test:bucket",
            capacity=3,
            refill_per_sec=0.1,
        )
        assert allowed is True

    blocked, retry_after = await limiter.check_limit(
        key="test:bucket",
        capacity=3,
        refill_per_sec=0.1,
    )
    assert blocked is False
    assert retry_after >= 1

    scope_untrusted = {
        "type": "http",
        "client": ("198.51.100.10", 12345),
        "headers": [(b"x-forwarded-for", b"1.2.3.4")],
    }
    req_untrusted = Request(scope_untrusted)
    assert extract_client_ip(req_untrusted, ["10.0.0.1"]) == "198.51.100.10"

    scope_trusted = {
        "type": "http",
        "client": ("10.0.0.1", 12345),
        "headers": [(b"x-forwarded-for", b"203.0.113.50, 10.0.0.1")],
    }
    req_trusted = Request(scope_trusted)
    assert extract_client_ip(req_trusted, ["10.0.0.1"]) == "203.0.113.50"
