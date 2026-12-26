"""Supabase Auth JWT verification using trusted JWKS with bounded caching."""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
import structlog
from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableError
from app.modules.identity.exceptions import InvalidTokenError, TokenExpiredError
from jwt import PyJWK

logger = structlog.get_logger(__name__)

_ALLOWED_ASYMMETRIC_ALGS = ("ES256", "RS256")
_MIN_KEY_ROTATION_REFRESH_INTERVAL_SECONDS = 10.0


@dataclass(frozen=True, slots=True)
class VerifiedSupabaseClaims:
    """Verified identity claims extracted from a Supabase access token."""

    subject: uuid.UUID
    issuer: str
    audience: str


class SupabaseJWTVerifier:
    """Verifies Supabase Auth access tokens against trusted project endpoints."""

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._http_client = http_client
        self._jwks_by_kid: dict[str, PyJWK] = {}
        self._jwks_fetched_at: float = 0.0
        self._last_rotation_refresh_at: float = 0.0
        self._lock = asyncio.Lock()

    @property
    def is_configured(self) -> bool:
        return bool(self._settings.supabase_url)

    def _trusted_issuer(self) -> str:
        if not self._settings.supabase_url:
            raise ServiceUnavailableError(
                "Supabase authentication is not configured.",
                error_code="AUTH_UNAVAILABLE",
            )
        return f"{self._settings.supabase_url.rstrip('/')}/auth/v1"

    def _trusted_jwks_url(self) -> str:
        return f"{self._trusted_issuer()}/.well-known/jwks.json"

    async def _fetch_jwks(self, *, force_rotation: bool = False) -> dict[str, PyJWK]:
        now = time.monotonic()
        ttl = float(self._settings.supabase_jwks_cache_ttl_seconds)

        if self._jwks_by_kid and not force_rotation and (now - self._jwks_fetched_at) < ttl:
            return self._jwks_by_kid

        async with self._lock:
            now = time.monotonic()
            if self._jwks_by_kid and not force_rotation and (now - self._jwks_fetched_at) < ttl:
                return self._jwks_by_kid
            if (
                force_rotation
                and (now - self._last_rotation_refresh_at)
                < _MIN_KEY_ROTATION_REFRESH_INTERVAL_SECONDS
            ):
                return self._jwks_by_kid

            jwks_url = self._trusted_jwks_url()
            timeout = self._settings.supabase_jwks_timeout_seconds

            try:
                if self._http_client is not None:
                    resp = await self._http_client.get(jwks_url, timeout=timeout)
                else:
                    async with httpx.AsyncClient(timeout=timeout) as client:
                        resp = await client.get(jwks_url)
                resp.raise_for_status()
                payload = resp.json()
            except (httpx.TimeoutException, httpx.HTTPError, ValueError) as exc:
                logger.warning("supabase_jwks_fetch_failed", error_type=type(exc).__name__)
                raise ServiceUnavailableError(
                    "Authentication key service is temporarily unavailable.",
                    error_code="AUTH_UNAVAILABLE",
                ) from exc

            keys_raw = payload.get("keys")
            if not isinstance(keys_raw, list):
                raise ServiceUnavailableError(
                    "Invalid signing key response from authentication provider.",
                    error_code="AUTH_UNAVAILABLE",
                )

            parsed: dict[str, PyJWK] = {}
            for key_data in keys_raw:
                if isinstance(key_data, dict) and isinstance(key_data.get("kid"), str):
                    parsed[key_data["kid"]] = PyJWK.from_dict(key_data)

            self._jwks_by_kid = parsed
            self._jwks_fetched_at = time.monotonic()
            if force_rotation:
                self._last_rotation_refresh_at = self._jwks_fetched_at
            return self._jwks_by_kid

    async def verify_token(self, token: str) -> VerifiedSupabaseClaims:
        """Verify JWT signature, issuer, audience, expiry, and subject."""
        if not token or token.count(".") != 2:
            raise InvalidTokenError("Malformed bearer token.")

        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise InvalidTokenError("Invalid token header.") from exc

        alg = header.get("alg")
        if not isinstance(alg, str) or alg == "none":
            raise InvalidTokenError("Unsupported token signing algorithm.")

        issuer = self._trusted_issuer()
        audience = self._settings.supabase_jwt_audience

        if alg in _ALLOWED_ASYMMETRIC_ALGS:
            kid = header.get("kid")
            if not isinstance(kid, str) or not kid:
                raise InvalidTokenError("Token header missing key identifier.")

            jwks = await self._fetch_jwks(force_rotation=False)
            jwk = jwks.get(kid)
            if jwk is None:
                jwks = await self._fetch_jwks(force_rotation=True)
                jwk = jwks.get(kid)
            if jwk is None:
                raise InvalidTokenError("Signing key not recognized.")

            signing_key: Any = jwk.key
            allowed_algs = [alg]
        elif alg == "HS256" and self._settings.supabase_jwt_secret is not None:
            signing_key = self._settings.supabase_jwt_secret.get_secret_value()
            allowed_algs = ["HS256"]
        else:
            raise InvalidTokenError("Unsupported token signing algorithm.")

        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                key=signing_key,
                algorithms=allowed_algs,
                issuer=issuer,
                audience=audience,
                options={
                    "require": ["exp", "sub", "iss", "aud"],
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_nbf": True,
                    "verify_iss": True,
                    "verify_aud": True,
                },
            )
        except jwt.ExpiredSignatureError as exc:
            raise TokenExpiredError() from exc
        except jwt.PyJWTError as exc:
            raise InvalidTokenError("Token verification failed.") from exc

        # Reject Supabase anon/service_role API keys if mistakenly passed as user JWTs
        role_claim = claims.get("role")
        if role_claim in {"anon", "service_role"}:
            raise InvalidTokenError("API keys cannot be used as customer access tokens.")

        sub_raw = claims.get("sub")
        if not isinstance(sub_raw, str):
            raise InvalidTokenError("Token missing valid subject.")
        try:
            subject_uuid = uuid.UUID(sub_raw)
        except ValueError as exc:
            raise InvalidTokenError("Token subject is not a valid UUID.") from exc

        return VerifiedSupabaseClaims(
            subject=subject_uuid,
            issuer=str(claims["iss"]),
            audience=str(claims["aud"]),
        )
