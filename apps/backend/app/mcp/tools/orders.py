"""MCP tools for order tracking and cancellation."""

from __future__ import annotations

from app.core.exceptions import get_request_id
from app.mcp.context import MCPServiceContext, execute_mcp_tool
from app.mcp.schemas import (
    CancelOrderInput,
    CancelOrderOutput,
    McpOrderStatusEvent,
    TrackOrderInput,
    TrackOrderOutput,
)
from app.modules.orders.service import OrderService
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations


def register_order_tools(mcp: MCPServer, ctx: MCPServiceContext) -> None:
    """Register track_order and cancel_order on the MCPServer."""

    @mcp.tool(
        name="track_order",
        description=(
            "Retrieve the authenticated customer's order status, estimated delivery time, "
            "cancellation eligibility, and chronological simulated status history."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    async def track_order(params: TrackOrderInput) -> TrackOrderOutput:
        async def _run(principal, session):  # type: ignore[no-untyped-def]
            svc = OrderService(session=session, settings=ctx.settings)
            resp = await svc.track_order(principal=principal, order_id=params.order_id)
            return TrackOrderOutput(
                order_id=resp.order_id,
                order_number=resp.order_number,
                restaurant_id=resp.restaurant_id,
                restaurant_name=resp.restaurant_name,
                status=resp.status,
                total_paise=resp.total_paise,
                estimated_eta_minutes=resp.estimated_eta_minutes,
                is_cancellable=resp.is_cancellable,
                is_simulated=resp.is_simulated,
                status_history=[
                    McpOrderStatusEvent(
                        sequence_number=ev.sequence_number,
                        previous_status=ev.previous_status,
                        new_status=ev.new_status,
                        created_at=ev.created_at,
                    )
                    for ev in resp.status_history
                ],
            )

        return await execute_mcp_tool(
            ctx=ctx,
            tool_name="track_order",
            required_scope="order:read",
            handler=_run,
        )

    @mcp.tool(
        name="cancel_order",
        description=(
            "Cancel an owned simulated order while it is in PLACED or ACCEPTED status. "
            "Cannot cancel once preparation has started (PREPARING or later)."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=False,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    async def cancel_order(params: CancelOrderInput) -> CancelOrderOutput:
        async def _run(principal, session):  # type: ignore[no-untyped-def]
            svc = OrderService(session=session, settings=ctx.settings)
            resp = await svc.cancel_order(
                principal=principal,
                order_id=params.order_id,
                reason=params.reason,
                request_id=get_request_id(),
            )
            return CancelOrderOutput(
                order_id=resp.order_id,
                order_number=resp.order_number,
                status=resp.status,
                cancelled_at=resp.cancelled_at,
                already_cancelled=resp.already_cancelled,
                message=resp.message,
            )

        return await execute_mcp_tool(
            ctx=ctx,
            tool_name="cancel_order",
            required_scope="order:cancel",
            handler=_run,
        )
