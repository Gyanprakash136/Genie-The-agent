"""Reusable FastAPI and service-level authentication and authorization primitives."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Coroutine
from typing import Any

import structlog
from app.api.dependencies import get_app_settings, get_db_session
from app.core.config import Settings
from app.core.exceptions import AuthenticationError, AuthorizationError, get_request_id
from app.infrastructure.database.enums import AccountType, TokenType, UserRole
from app.modules.identity.exceptions import InsufficientScopeError, InvalidTokenError
from app.modules.identity.repository import IdentityRepository
from app.modules.identity.schemas import AuthPrincipal
from app.modules.identity.service import IdentityService
from app.modules.identity.supabase_auth import SupabaseJWTVerifier
from app.modules.identity.token_service import is_opaque_twiggy_token
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


def get_jwt_verifier(request: Request) -> SupabaseJWTVerifier:
    """Return the shared SupabaseJWTVerifier from app state."""
    return request.app.state.jwt_verifier  # type: ignore[no-any-return]


def get_identity_service(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    jwt_verifier: SupabaseJWTVerifier = Depends(get_jwt_verifier),
) -> IdentityService:
    """Construct an IdentityService scoped to the current request session."""
    return IdentityService(session=session, settings=settings, jwt_verifier=jwt_verifier)


def extract_bearer_token(request: Request) -> str:
    """Extract and validate a Bearer token from the Authorization header."""
    auth_header = request.headers.get("authorization")
    if not auth_header:
        raise AuthenticationError("Missing Authorization header.")
    parts = auth_header.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise InvalidTokenError("Authorization header must use Bearer scheme.")
    return parts[1].strip()


async def require_authenticated_principal(
    request: Request,
    identity_service: IdentityService = Depends(get_identity_service),
) -> AuthPrincipal:
    """Authenticate either a Twiggy opaque bearer token or a Supabase JWT."""
    raw_token = extract_bearer_token(request)
    request_id = get_request_id()

    if is_opaque_twiggy_token(raw_token):
        return await identity_service.authenticate_opaque_token(raw_token)
    return await identity_service.authenticate_supabase_jwt(raw_token, request_id=request_id)


async def require_mcp_principal(
    request: Request,
    identity_service: IdentityService = Depends(get_identity_service),
) -> AuthPrincipal:
    """Authenticate strictly an opaque Twiggy MCP or evaluation bearer token."""
    raw_token = extract_bearer_token(request)
    if not is_opaque_twiggy_token(raw_token):
        raise InvalidTokenError("MCP endpoint requires a Twiggy MCP bearer token.")
    return await identity_service.authenticate_opaque_token(
        raw_token,
        allowed_types=(TokenType.MCP_BEARER, TokenType.EVAL_BEARER),
    )


async def require_registered_customer(
    principal: AuthPrincipal = Depends(require_authenticated_principal),
) -> AuthPrincipal:
    """Ensure the caller is a registered (non-evaluation) customer."""
    if principal.account_type != AccountType.REGISTERED:
        raise AuthorizationError("Evaluation accounts cannot perform this operation.")
    if principal.credential_type != "supabase_jwt":
        raise AuthorizationError("This operation requires a registered web session.")
    return principal


def require_role(
    *allowed_roles: UserRole,
) -> Callable[[AuthPrincipal], Coroutine[Any, Any, AuthPrincipal]]:
    """Dependency factory enforcing that the principal holds one of the allowed roles."""
    allowed_set = frozenset(allowed_roles)

    async def _dependency(
        principal: AuthPrincipal = Depends(require_authenticated_principal),
    ) -> AuthPrincipal:
        if principal.role not in allowed_set:
            raise AuthorizationError("You do not have the required role for this resource.")
        return principal

    return _dependency


def require_scope(
    scope: str,
) -> Callable[[AuthPrincipal], Coroutine[Any, Any, AuthPrincipal]]:
    """Dependency factory enforcing that the principal holds the required scope."""

    async def _dependency(
        principal: AuthPrincipal = Depends(require_authenticated_principal),
    ) -> AuthPrincipal:
        if not principal.has_scope(scope):
            raise InsufficientScopeError()
        return principal

    return _dependency


def require_resource_owner(resource_user_id: uuid.UUID, principal: AuthPrincipal) -> None:
    """Verify that a resource belongs to the authenticated principal."""
    if resource_user_id != principal.user_id:
        raise AuthorizationError("You do not have permission to access this resource.")


async def require_restaurant_membership(
    restaurant_id: str,
    principal: AuthPrincipal,
    session: AsyncSession,
) -> None:
    """Verify active restaurant membership for operator-scoped actions."""
    if principal.role == UserRole.ADMIN:
        return
    if principal.role != UserRole.RESTAURANT_OPERATOR:
        raise AuthorizationError("Restaurant operator privileges are required.")
    repo = IdentityRepository(session)
    membership = await repo.get_active_restaurant_membership(
        user_id=principal.user_id,
        restaurant_id=restaurant_id,
    )
    if membership is None:
        raise AuthorizationError("You are not authorized for this restaurant.")
