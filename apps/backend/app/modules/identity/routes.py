"""REST endpoints for evaluation tokens, user profiles, addresses, and MCP tokens."""

from __future__ import annotations

import uuid

from app.api.dependencies import get_app_settings
from app.core.config import Settings
from app.core.exceptions import RateLimitExceededError, get_request_id
from app.infrastructure.redis.rate_limiter import RateLimiter, extract_client_ip
from app.modules.identity.authorization import (
    get_identity_service,
    require_authenticated_principal,
    require_registered_customer,
    require_scope,
)
from app.modules.identity.schemas import (
    AddressCreateRequest,
    AddressResponse,
    AddressUpdateRequest,
    AuthPrincipal,
    EvalTokenRequest,
    EvalTokenResponse,
    McpTokenCreateRequest,
    McpTokenCreateResponse,
    McpTokenMetadataResponse,
    MeResponse,
    ProfileResponse,
    ProfileUpdateRequest,
    ResolveUnverifiedAllergensRequest,
)
from app.modules.identity.service import IdentityService
from fastapi import APIRouter, Depends, Request, Response, status

router = APIRouter(prefix="/api", tags=["Identity & Auth"])


def _get_rate_limiter(request: Request) -> RateLimiter:
    return request.app.state.rate_limiter  # type: ignore[no-any-return]


@router.post(
    "/eval/token",
    response_model=EvalTokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create isolated evaluation user and MCP bearer token",
)
async def create_eval_token(
    payload: EvalTokenRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
    rate_limiter: RateLimiter = Depends(_get_rate_limiter),
    identity_service: IdentityService = Depends(get_identity_service),
) -> EvalTokenResponse:
    client_ip = extract_client_ip(request, settings.trusted_proxy_ips)
    allowed, retry_after = await rate_limiter.check_limit(
        key=f"twiggy:rate:eval:{client_ip}",
        capacity=settings.rate_limit_eval_capacity,
        refill_per_sec=settings.rate_limit_eval_refill_per_sec,
    )
    if not allowed:
        raise RateLimitExceededError(
            "Evaluation token rate limit exceeded.",
            retry_after_seconds=retry_after,
        )

    raw_token = await identity_service.create_evaluation_session(
        payload,
        request_id=get_request_id(),
    )
    response.headers["Cache-Control"] = "no-store"
    return EvalTokenResponse(token=raw_token)


@router.get(
    "/me",
    response_model=MeResponse,
    summary="Return current authenticated principal and profile summary",
)
async def get_me(
    principal: AuthPrincipal = Depends(require_authenticated_principal),
    identity_service: IdentityService = Depends(get_identity_service),
) -> MeResponse:
    return await identity_service.get_me(principal)


@router.get(
    "/me/profile",
    response_model=ProfileResponse,
    summary="Return authenticated customer's dietary profile",
)
async def get_my_profile(
    principal: AuthPrincipal = Depends(require_authenticated_principal),
    identity_service: IdentityService = Depends(get_identity_service),
) -> ProfileResponse:
    return await identity_service.get_profile(principal)


@router.patch(
    "/me/profile",
    response_model=ProfileResponse,
    summary="Create or update authenticated customer's dietary profile",
)
async def update_my_profile(
    payload: ProfileUpdateRequest,
    principal: AuthPrincipal = Depends(require_scope("profile:write")),
    identity_service: IdentityService = Depends(get_identity_service),
) -> ProfileResponse:
    return await identity_service.update_profile(
        principal,
        payload,
        request_id=get_request_id(),
    )


@router.post(
    "/me/profile/unverified-allergens/resolve",
    response_model=ProfileResponse,
    summary="Explicitly resolve or clear unverified allergen safety blocks",
)
async def resolve_my_unverified_allergens(
    payload: ResolveUnverifiedAllergensRequest,
    principal: AuthPrincipal = Depends(require_scope("profile:write")),
    identity_service: IdentityService = Depends(get_identity_service),
) -> ProfileResponse:
    return await identity_service.resolve_unverified_allergens(
        principal,
        payload,
        request_id=get_request_id(),
    )


@router.get(
    "/me/addresses",
    response_model=list[AddressResponse],
    summary="List authenticated customer's delivery addresses",
)
async def list_my_addresses(
    principal: AuthPrincipal = Depends(require_authenticated_principal),
    identity_service: IdentityService = Depends(get_identity_service),
) -> list[AddressResponse]:
    return await identity_service.list_addresses(principal)


@router.post(
    "/me/addresses",
    response_model=AddressResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a delivery address for the authenticated customer",
)
async def create_my_address(
    payload: AddressCreateRequest,
    principal: AuthPrincipal = Depends(require_scope("profile:write")),
    identity_service: IdentityService = Depends(get_identity_service),
) -> AddressResponse:
    return await identity_service.create_address(
        principal,
        payload,
        request_id=get_request_id(),
    )


@router.patch(
    "/me/addresses/{address_id}",
    response_model=AddressResponse,
    summary="Update a delivery address owned by the authenticated customer",
)
async def update_my_address(
    address_id: uuid.UUID,
    payload: AddressUpdateRequest,
    principal: AuthPrincipal = Depends(require_scope("profile:write")),
    identity_service: IdentityService = Depends(get_identity_service),
) -> AddressResponse:
    return await identity_service.update_address(
        principal,
        address_id,
        payload,
        request_id=get_request_id(),
    )


@router.delete(
    "/me/addresses/{address_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a delivery address owned by the authenticated customer",
)
async def delete_my_address(
    address_id: uuid.UUID,
    principal: AuthPrincipal = Depends(require_scope("profile:write")),
    identity_service: IdentityService = Depends(get_identity_service),
) -> Response:
    await identity_service.delete_address(
        principal,
        address_id,
        request_id=get_request_id(),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/auth/mcp-tokens",
    response_model=McpTokenCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Issue a scoped, revocable MCP bearer token for a registered customer",
)
async def create_mcp_token(
    payload: McpTokenCreateRequest,
    response: Response,
    principal: AuthPrincipal = Depends(require_registered_customer),
    _scope: AuthPrincipal = Depends(require_scope("token:manage")),
    settings: Settings = Depends(get_app_settings),
    rate_limiter: RateLimiter = Depends(_get_rate_limiter),
    identity_service: IdentityService = Depends(get_identity_service),
) -> McpTokenCreateResponse:
    allowed, retry_after = await rate_limiter.check_limit(
        key=f"twiggy:rate:mcp_token:{principal.user_id}",
        capacity=settings.rate_limit_mcp_token_capacity,
        refill_per_sec=settings.rate_limit_mcp_token_refill_per_sec,
    )
    if not allowed:
        raise RateLimitExceededError(
            "MCP token issuance rate limit exceeded.",
            retry_after_seconds=retry_after,
        )

    created = await identity_service.create_mcp_token(
        principal,
        payload,
        request_id=get_request_id(),
    )
    response.headers["Cache-Control"] = "no-store"
    return created


@router.get(
    "/auth/mcp-tokens",
    response_model=list[McpTokenMetadataResponse],
    summary="List non-sensitive metadata for the registered customer's MCP tokens",
)
async def list_mcp_tokens(
    principal: AuthPrincipal = Depends(require_registered_customer),
    _scope: AuthPrincipal = Depends(require_scope("token:manage")),
    identity_service: IdentityService = Depends(get_identity_service),
) -> list[McpTokenMetadataResponse]:
    return await identity_service.list_mcp_tokens(principal)


@router.delete(
    "/auth/mcp-tokens/{token_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke an MCP bearer token owned by the registered customer",
)
async def revoke_mcp_token(
    token_id: uuid.UUID,
    principal: AuthPrincipal = Depends(require_registered_customer),
    _scope: AuthPrincipal = Depends(require_scope("token:manage")),
    identity_service: IdentityService = Depends(get_identity_service),
) -> Response:
    await identity_service.revoke_mcp_token(
        principal,
        token_id,
        request_id=get_request_id(),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
