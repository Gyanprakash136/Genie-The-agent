"""Unit tests for Supabase JWT verification, JWKS caching, rotation, and failure modes."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableError
from app.modules.identity.exceptions import InvalidTokenError, TokenExpiredError
from app.modules.identity.supabase_auth import SupabaseJWTVerifier
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt.algorithms import ECAlgorithm, RSAAlgorithm


def _make_ec_keypair(kid: str) -> tuple[ec.EllipticCurvePrivateKey, dict[str, object]]:
    priv = ec.generate_private_key(ec.SECP256R1())
    jwk_dict = json.loads(ECAlgorithm.to_jwk(priv.public_key()))
    jwk_dict["kid"] = kid
    jwk_dict["use"] = "sig"
    jwk_dict["alg"] = "ES256"
    return priv, jwk_dict


def _make_rsa_keypair(kid: str) -> tuple[rsa.RSAPrivateKey, dict[str, object]]:
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk_dict = json.loads(RSAAlgorithm.to_jwk(priv.public_key()))
    jwk_dict["kid"] = kid
    jwk_dict["use"] = "sig"
    jwk_dict["alg"] = "RS256"
    return priv, jwk_dict


@pytest.mark.unit
async def test_es256_and_rs256_jwt_verification_and_caching() -> None:
    ec_priv, ec_jwk = _make_ec_keypair("ec-kid-1")
    rsa_priv, rsa_jwk = _make_rsa_keypair("rsa-kid-1")
    jwks_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal jwks_calls
        jwks_calls += 1
        assert str(request.url) == "https://proj.supabase.co/auth/v1/.well-known/jwks.json"
        return httpx.Response(200, json={"keys": [ec_jwk, rsa_jwk]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        supabase_url="https://proj.supabase.co",
        supabase_jwks_cache_ttl_seconds=300,
    )
    verifier = SupabaseJWTVerifier(settings, http_client=client)

    sub = str(uuid.uuid4())
    now = datetime.now(UTC)
    es_token = jwt.encode(
        {
            "sub": sub,
            "iss": "https://proj.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": now + timedelta(minutes=5),
            "role": "authenticated",
        },
        ec_priv,
        algorithm="ES256",
        headers={"kid": "ec-kid-1"},
    )
    rs_token = jwt.encode(
        {
            "sub": sub,
            "iss": "https://proj.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": now + timedelta(minutes=5),
            "role": "authenticated",
        },
        rsa_priv,
        algorithm="RS256",
        headers={"kid": "rsa-kid-1"},
    )

    claims_es = await verifier.verify_token(es_token)
    claims_rs = await verifier.verify_token(rs_token)
    assert claims_es.subject == uuid.UUID(sub)
    assert claims_rs.subject == uuid.UUID(sub)
    # Second verification used cached JWKS
    assert jwks_calls == 1
    await client.aclose()


@pytest.mark.unit
async def test_jwks_key_rotation_refreshes_once() -> None:
    ec_priv_1, ec_jwk_1 = _make_ec_keypair("kid-1")
    ec_priv_2, ec_jwk_2 = _make_ec_keypair("kid-2")
    call_count = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        keys = [ec_jwk_1] if call_count == 1 else [ec_jwk_1, ec_jwk_2]
        return httpx.Response(200, json={"keys": keys})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        supabase_url="https://proj.supabase.co",
    )
    verifier = SupabaseJWTVerifier(settings, http_client=client)
    now = datetime.now(UTC)
    sub = str(uuid.uuid4())

    t1 = jwt.encode(
        {
            "sub": sub,
            "iss": "https://proj.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": now + timedelta(minutes=5),
        },
        ec_priv_1,
        algorithm="ES256",
        headers={"kid": "kid-1"},
    )
    t2 = jwt.encode(
        {
            "sub": sub,
            "iss": "https://proj.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": now + timedelta(minutes=5),
        },
        ec_priv_2,
        algorithm="ES256",
        headers={"kid": "kid-2"},
    )

    await verifier.verify_token(t1)
    claims2 = await verifier.verify_token(t2)
    assert claims2.subject == uuid.UUID(sub)
    assert call_count == 2
    await client.aclose()


@pytest.mark.unit
async def test_jwt_rejects_invalid_claims_and_attacks() -> None:
    ec_priv, ec_jwk = _make_ec_keypair("kid-1")
    other_priv, _ = _make_ec_keypair("kid-1")

    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"keys": [ec_jwk]}))
    )
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        supabase_url="https://proj.supabase.co",
    )
    verifier = SupabaseJWTVerifier(settings, http_client=client)
    now = datetime.now(UTC)
    sub = str(uuid.uuid4())
    iss = "https://proj.supabase.co/auth/v1"

    # Invalid signature
    bad_sig = jwt.encode(
        {"sub": sub, "iss": iss, "aud": "authenticated", "exp": now + timedelta(minutes=5)},
        other_priv,
        algorithm="ES256",
        headers={"kid": "kid-1"},
    )
    with pytest.raises(InvalidTokenError):
        await verifier.verify_token(bad_sig)

    # Expired token
    expired = jwt.encode(
        {"sub": sub, "iss": iss, "aud": "authenticated", "exp": now - timedelta(seconds=10)},
        ec_priv,
        algorithm="ES256",
        headers={"kid": "kid-1"},
    )
    with pytest.raises(TokenExpiredError):
        await verifier.verify_token(expired)

    # Wrong issuer (cross-project token)
    wrong_iss = jwt.encode(
        {
            "sub": sub,
            "iss": "https://other.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": now + timedelta(minutes=5),
        },
        ec_priv,
        algorithm="ES256",
        headers={"kid": "kid-1"},
    )
    with pytest.raises(InvalidTokenError):
        await verifier.verify_token(wrong_iss)

    # Wrong audience
    wrong_aud = jwt.encode(
        {"sub": sub, "iss": iss, "aud": "other", "exp": now + timedelta(minutes=5)},
        ec_priv,
        algorithm="ES256",
        headers={"kid": "kid-1"},
    )
    with pytest.raises(InvalidTokenError):
        await verifier.verify_token(wrong_aud)

    # Missing subject
    no_sub = jwt.encode(
        {"iss": iss, "aud": "authenticated", "exp": now + timedelta(minutes=5)},
        ec_priv,
        algorithm="ES256",
        headers={"kid": "kid-1"},
    )
    with pytest.raises(InvalidTokenError):
        await verifier.verify_token(no_sub)

    # API key role=anon rejected
    anon_key = jwt.encode(
        {
            "sub": sub,
            "iss": iss,
            "aud": "authenticated",
            "role": "anon",
            "exp": now + timedelta(minutes=5),
        },
        ec_priv,
        algorithm="ES256",
        headers={"kid": "kid-1"},
    )
    with pytest.raises(InvalidTokenError):
        await verifier.verify_token(anon_key)

    # Unsigned alg=none rejected
    unsigned = jwt.encode(
        {"sub": sub, "iss": iss, "aud": "authenticated", "exp": now + timedelta(minutes=5)},
        None,
        algorithm="none",
    )
    with pytest.raises(InvalidTokenError):
        await verifier.verify_token(unsigned)

    await client.aclose()


@pytest.mark.unit
async def test_jwks_timeout_fails_safely_with_503() -> None:
    def timeout_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("JWKS timeout")

    client = httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler))
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        supabase_url="https://proj.supabase.co",
    )
    verifier = SupabaseJWTVerifier(settings, http_client=client)
    ec_priv, _ = _make_ec_keypair("kid-1")
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iss": "https://proj.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        ec_priv,
        algorithm="ES256",
        headers={"kid": "kid-1"},
    )
    with pytest.raises(ServiceUnavailableError):
        await verifier.verify_token(token)
    await client.aclose()
