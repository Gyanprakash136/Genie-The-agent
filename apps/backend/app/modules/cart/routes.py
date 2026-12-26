"""REST endpoints for persistent order constraints and cart management."""

from __future__ import annotations

from app.api.dependencies import get_app_settings, get_db_session
from app.core.config import Settings
from app.core.exceptions import get_request_id
from app.modules.cart.schemas import (
    AddToCartRequest,
    CartViewResponse,
    OrderConstraintsView,
    SetOrderConstraintsRequest,
    UpdateCartItemRequest,
)
from app.modules.cart.service import CartService
from app.modules.identity.authorization import require_scope
from app.modules.identity.schemas import AuthPrincipal
from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/cart", tags=["Cart & Constraints"])


def get_cart_service(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> CartService:
    return CartService(session=session, settings=settings)


@router.get("", response_model=CartViewResponse, summary="View active cart and eligibility")
async def view_cart(
    principal: AuthPrincipal = Depends(require_scope("cart:read")),
    service: CartService = Depends(get_cart_service),
) -> CartViewResponse:
    return await service.view_cart(principal)


@router.post("/items", response_model=CartViewResponse, summary="Add a dish to the active cart")
async def add_to_cart(
    payload: AddToCartRequest,
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: AuthPrincipal = Depends(require_scope("cart:write")),
    service: CartService = Depends(get_cart_service),
) -> CartViewResponse:
    if payload.idempotency_key is None and idempotency_key_header:
        payload = payload.model_copy(update={"idempotency_key": idempotency_key_header})
    return await service.add_to_cart(
        principal=principal,
        payload=payload,
        request_id=get_request_id(),
    )


@router.patch(
    "/items/{item_id}",
    response_model=CartViewResponse,
    summary="Update an active cart item's absolute quantity",
)
async def update_cart_item(
    item_id: str,
    payload: UpdateCartItemRequest,
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: AuthPrincipal = Depends(require_scope("cart:write")),
    service: CartService = Depends(get_cart_service),
) -> CartViewResponse:
    if payload.idempotency_key is None and idempotency_key_header:
        payload = payload.model_copy(update={"idempotency_key": idempotency_key_header})
    return await service.update_cart_item(
        principal=principal,
        item_or_dish_id=item_id,
        payload=payload,
        request_id=get_request_id(),
    )


@router.delete(
    "/items/{item_id}",
    response_model=CartViewResponse,
    summary="Remove an item from the active cart",
)
async def remove_from_cart(
    item_id: str,
    expected_cart_version: int | None = Query(default=None, ge=1),
    idempotency_key: str | None = Query(default=None, min_length=1, max_length=128),
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: AuthPrincipal = Depends(require_scope("cart:write")),
    service: CartService = Depends(get_cart_service),
) -> CartViewResponse:
    effective_key = idempotency_key or idempotency_key_header
    return await service.remove_from_cart(
        principal=principal,
        item_or_dish_id=item_id,
        expected_cart_version=expected_cart_version,
        idempotency_key=effective_key,
        request_id=get_request_id(),
    )


@router.get(
    "/constraints",
    response_model=OrderConstraintsView | None,
    summary="Get persistent order constraints for the active shopping context",
)
async def get_order_constraints(
    principal: AuthPrincipal = Depends(require_scope("cart:read")),
    service: CartService = Depends(get_cart_service),
) -> OrderConstraintsView | None:
    return await service.get_order_constraints(principal)


@router.patch(
    "/constraints",
    response_model=CartViewResponse,
    summary="Create or partially update persistent order constraints",
)
async def set_order_constraints(
    payload: SetOrderConstraintsRequest,
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: AuthPrincipal = Depends(require_scope("cart:write")),
    service: CartService = Depends(get_cart_service),
) -> CartViewResponse:
    if payload.idempotency_key is None and idempotency_key_header:
        payload = payload.model_copy(update={"idempotency_key": idempotency_key_header})
    return await service.set_order_constraints(
        principal=principal,
        payload=payload,
        request_id=get_request_id(),
    )
