"""REST endpoints for checkout preview, hybrid approval, and atomic order placement."""

from __future__ import annotations

import uuid

from app.api.dependencies import get_app_settings, get_db_session
from app.core.config import Settings
from app.core.exceptions import get_request_id
from app.modules.checkout.schemas import (
    ApprovalChallengeResponse,
    ApprovalDecisionResponse,
    CheckoutPreviewRequest,
    CheckoutPreviewResponse,
    CheckoutReconcileRequest,
    CheckoutReconcileResponse,
    PlaceOrderRequest,
)
from app.modules.checkout.service import CheckoutService
from app.modules.identity.authorization import require_registered_customer, require_scope
from app.modules.identity.schemas import AuthPrincipal
from app.modules.orders.schemas import OrderPlacedResponse
from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/checkout", tags=["Checkout & Orders"])


def get_checkout_service(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> CheckoutService:
    return CheckoutService(session=session, settings=settings)


@router.post(
    "/preview",
    response_model=CheckoutPreviewResponse,
    summary="Validate cart, calculate authoritative totals, and issue confirmation credential",
)
async def preview_order(
    response: Response,
    payload: CheckoutPreviewRequest | None = None,
    principal: AuthPrincipal = Depends(require_scope("order:preview")),
    service: CheckoutService = Depends(get_checkout_service),
) -> CheckoutPreviewResponse:
    response.headers["Cache-Control"] = "no-store"
    return await service.preview_order(
        principal=principal,
        payload=payload or CheckoutPreviewRequest(),
        request_id=get_request_id(),
    )


@router.post(
    "/place",
    response_model=OrderPlacedResponse,
    summary="Atomically place an order using a valid confirmation credential",
)
async def place_order(
    response: Response,
    payload: PlaceOrderRequest,
    principal: AuthPrincipal = Depends(require_scope("order:place")),
    service: CheckoutService = Depends(get_checkout_service),
) -> OrderPlacedResponse:
    response.headers["Cache-Control"] = "no-store"
    return await service.place_order(
        principal=principal,
        payload=payload,
        request_id=get_request_id(),
    )


@router.post(
    "/reconcile",
    response_model=CheckoutReconcileResponse,
    summary="Reconcile whether an order was committed for a confirmation credential",
)
async def reconcile_checkout(
    response: Response,
    payload: CheckoutReconcileRequest,
    principal: AuthPrincipal = Depends(require_scope("order:place")),
    service: CheckoutService = Depends(get_checkout_service),
) -> CheckoutReconcileResponse:
    response.headers["Cache-Control"] = "no-store"
    return await service.reconcile_confirmation(
        principal=principal,
        confirmation_id=payload.confirmation_id,
    )


@router.get(
    "/approvals/{challenge_id}",
    response_model=ApprovalChallengeResponse,
    summary="Inspect a high-value approval challenge (never approves on GET)",
)
async def get_approval_challenge(
    challenge_id: uuid.UUID,
    principal: AuthPrincipal = Depends(require_registered_customer),
    service: CheckoutService = Depends(get_checkout_service),
) -> ApprovalChallengeResponse:
    return await service.get_approval_challenge(
        principal=principal,
        challenge_id=challenge_id,
    )


@router.post(
    "/approvals/{challenge_id}/approve",
    response_model=ApprovalDecisionResponse,
    summary="Explicitly approve a high-value order challenge as the registered customer",
)
async def approve_challenge(
    challenge_id: uuid.UUID,
    principal: AuthPrincipal = Depends(require_registered_customer),
    service: CheckoutService = Depends(get_checkout_service),
) -> ApprovalDecisionResponse:
    return await service.approve_challenge(
        principal=principal,
        challenge_id=challenge_id,
        request_id=get_request_id(),
    )


@router.post(
    "/approvals/{challenge_id}/decline",
    response_model=ApprovalDecisionResponse,
    summary="Decline a high-value order challenge as the registered customer",
)
async def decline_challenge(
    challenge_id: uuid.UUID,
    principal: AuthPrincipal = Depends(require_registered_customer),
    service: CheckoutService = Depends(get_checkout_service),
) -> ApprovalDecisionResponse:
    return await service.decline_challenge(
        principal=principal,
        challenge_id=challenge_id,
        request_id=get_request_id(),
    )
