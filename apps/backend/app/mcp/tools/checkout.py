"""MCP tools for checkout preview and atomic order placement."""

from __future__ import annotations

import uuid

from app.core.exceptions import get_request_id
from app.mcp.context import MCPServiceContext, execute_mcp_tool
from app.mcp.schemas import (
    McpCartItem,
    PlaceOrderInput,
    PlaceOrderOutput,
    PreviewOrderInput,
    PreviewOrderOutput,
)
from app.modules.checkout.exceptions import SecondApprovalRequiredError
from app.modules.checkout.schemas import CheckoutPreviewRequest, PlaceOrderRequest
from app.modules.checkout.service import CheckoutService
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations


def register_checkout_tools(mcp: MCPServer, ctx: MCPServiceContext) -> None:
    """Register preview_order and place_order on the MCPServer."""

    @mcp.tool(
        name="preview_order",
        description=(
            "Revalidate cart, policies, ETA, and prices, then generate an expiring "
            "confirmation_id required for place_order. Does not create an order."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    async def preview_order(
        params: PreviewOrderInput | None = None,
    ) -> PreviewOrderOutput:
        async def _run(principal, session):  # type: ignore[no-untyped-def]
            svc = CheckoutService(session=session, settings=ctx.settings)
            req = CheckoutPreviewRequest(
                address_id=params.address_id if params is not None else None
            )
            resp = await svc.preview_order(
                principal=principal,
                payload=req,
                request_id=get_request_id(),
            )
            return PreviewOrderOutput(
                cart_id=resp.cart_id,
                cart_version=resp.cart_version,
                restaurant_id=resp.restaurant_id,
                restaurant_name=resp.restaurant_name,
                items=[
                    McpCartItem(
                        item_id=uuid.uuid5(uuid.NAMESPACE_DNS, f"{resp.cart_id}:{item.dish_id}"),
                        dish_id=item.dish_id,
                        dish_name=item.dish_name,
                        quantity=item.quantity,
                        unit_price_paise=item.unit_price_paise,
                        line_total_paise=item.line_total_paise,
                        is_eligible=True,
                    )
                    for item in resp.items
                ],
                subtotal_paise=resp.subtotal_paise,
                total_paise=resp.total_paise,
                estimated_eta_minutes=resp.estimated_eta_minutes,
                confirmation_id=resp.confirmation_id,
                confirmation_expires_at=resp.confirmation_expires_at,
                requires_additional_approval=resp.requires_additional_approval,
                approval_stage=resp.approval_stage,
                warnings=list(resp.warnings),
            )

        return await execute_mcp_tool(
            ctx=ctx,
            tool_name="preview_order",
            required_scope="order:preview",
            handler=_run,
        )

    @mcp.tool(
        name="place_order",
        description=(
            "Atomically place a simulated order using confirmation_id from preview_order. "
            "Orders exceeding INR 2,000 (200000 paise) return SECOND_APPROVAL_REQUIRED on "
            "first submission with a second_confirmation_id for explicit customer re-approval."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    async def place_order(params: PlaceOrderInput) -> PlaceOrderOutput:
        async def _run(principal, session):  # type: ignore[no-untyped-def]
            svc = CheckoutService(session=session, settings=ctx.settings)
            req = PlaceOrderRequest(
                confirmation_id=params.confirmation_id,
                idempotency_key=params.idempotency_key,
            )
            try:
                order = await svc.place_order(
                    principal=principal,
                    payload=req,
                    request_id=get_request_id(),
                )
            except SecondApprovalRequiredError as exc:
                details = exc.details or {}
                raw_total = details.get("total_paise", 0)
                total_paise = int(str(raw_total))
                return PlaceOrderOutput(
                    status="SECOND_APPROVAL_REQUIRED",
                    total_paise=total_paise,
                    requires_additional_approval=True,
                    challenge_id=str(details["challenge_id"])
                    if details.get("challenge_id")
                    else None,
                    second_confirmation_id=str(details["second_confirmation_id"])
                    if details.get("second_confirmation_id")
                    else None,
                    second_confirmation_expires_at=str(details["second_confirmation_expires_at"])
                    if details.get("second_confirmation_expires_at")
                    else None,
                    approval_review_url=str(details["approval_review_url"])
                    if details.get("approval_review_url")
                    else None,
                    message=exc.message,
                )

            return PlaceOrderOutput(
                status=order.status,
                order_id=order.order_id,
                order_number=order.order_number,
                restaurant_id=order.restaurant_id,
                restaurant_name=order.restaurant_name,
                total_paise=order.total_paise,
                estimated_eta_minutes=order.estimated_eta_minutes,
                requires_additional_approval=False,
                message="Simulated order placed successfully.",
            )

        return await execute_mcp_tool(
            ctx=ctx,
            tool_name="place_order",
            required_scope="order:place",
            handler=_run,
        )
