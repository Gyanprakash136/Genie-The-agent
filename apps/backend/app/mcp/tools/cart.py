"""MCP tools for persistent order constraints and transactional cart management."""

from __future__ import annotations

from decimal import Decimal

from app.core.exceptions import ValidationError, get_request_id
from app.mcp.context import MCPServiceContext, execute_mcp_tool
from app.mcp.schemas import (
    AddToCartInput,
    CartViewOutput,
    McpCartItem,
    RemoveFromCartInput,
    SetOrderConstraintsInput,
    SetOrderConstraintsOutput,
    UpdateCartItemInput,
)
from app.modules.cart.schemas import (
    AddToCartRequest,
    CartViewResponse,
    SetOrderConstraintsRequest,
    UpdateCartItemRequest,
)
from app.modules.cart.service import CartService
from app.modules.identity.schemas import inr_to_paise
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations


def _map_cart_view(view: CartViewResponse) -> CartViewOutput:
    eff = view.effective_constraints
    return CartViewOutput(
        cart_id=view.cart_id,
        cart_version=view.cart_version,
        status=view.status,
        restaurant_id=view.restaurant_id,
        restaurant_name=view.restaurant_name,
        items=[
            McpCartItem(
                item_id=item.item_id,
                dish_id=item.dish_id,
                dish_name=item.dish_name,
                quantity=item.quantity,
                unit_price_paise=item.current_unit_price_paise,
                line_total_paise=item.line_total_paise,
                is_eligible=item.is_eligible,
            )
            for item in view.items
        ],
        subtotal_paise=view.subtotal_paise,
        total_paise=view.total_paise,
        estimated_eta_minutes=view.estimated_eta_minutes,
        is_valid_for_checkout=view.is_valid_for_checkout,
        invalid_item_ids=list(view.invalid_item_ids),
        requires_additional_approval=view.requires_additional_approval,
        effective_diet=eff.effective_diet.value if eff is not None else "veg",
        effective_allergens=list(eff.effective_allergens) if eff is not None else [],
        max_budget_paise=eff.max_budget_paise if eff is not None else None,
        warnings=list(view.warnings),
    )


def register_cart_tools(mcp: MCPServer, ctx: MCPServiceContext) -> None:
    """Register constraint and cart MCP tools on the server."""

    @mcp.tool(
        name="set_order_constraints",
        description=(
            "Persist structured order restrictions (allergens, diet, budget in INR, max ETA) "
            "using partial-update semantics. Works before restaurant selection and never "
            "loosens persistent profile safety restrictions."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    async def set_order_constraints(
        params: SetOrderConstraintsInput,
    ) -> SetOrderConstraintsOutput:
        async def _run(principal, session):  # type: ignore[no-untyped-def]
            max_paise: int | None = None
            if params.max_budget_inr is not None:
                try:
                    max_paise = inr_to_paise(Decimal(str(params.max_budget_inr)))
                except ValueError as exc:
                    raise ValidationError(str(exc)) from exc
            req = SetOrderConstraintsRequest(
                required_diet=params.diet,
                additional_allergens=params.additional_allergens,
                unsupported_allergens=params.unsupported_allergens,
                max_budget_paise=max_paise,
                price_comparison=params.price_comparison,
                max_eta_minutes=params.max_eta_minutes,
                spice_preference=str(params.spice_preference)
                if params.spice_preference is not None
                else None,
                cuisine_preferences=params.cuisine_preferences,
            )
            svc = CartService(session=session, settings=ctx.settings)
            view = await svc.set_order_constraints(
                principal=principal,
                payload=req,
                request_id=get_request_id(),
            )
            eff = view.effective_constraints
            return SetOrderConstraintsOutput(
                constraint_version=eff.version if eff is not None else 1,
                cart_version=view.cart_version if view.cart_id is not None else None,
                effective_diet=eff.effective_diet.value if eff is not None else "veg",
                effective_allergens=list(eff.effective_allergens) if eff is not None else [],
                max_budget_paise=eff.max_budget_paise if eff is not None else None,
                price_comparison=eff.price_comparison.value if eff is not None else "lte",
                max_eta_minutes=eff.max_eta_minutes if eff is not None else None,
                invalid_item_ids=list(view.invalid_item_ids),
                warnings=list(view.warnings),
            )

        return await execute_mcp_tool(
            ctx=ctx,
            tool_name="set_order_constraints",
            required_scope="cart:write",
            handler=_run,
        )

    @mcp.tool(
        name="add_to_cart",
        description=(
            "Add a dish (e.g. D0001) to the customer's active cart using additive quantity "
            "semantics (default quantity=1). Enforces single-restaurant consistency, restaurant "
            "availability, diet, allergens, budget, and ETA."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    async def add_to_cart(params: AddToCartInput) -> CartViewOutput:
        async def _run(principal, session):  # type: ignore[no-untyped-def]
            svc = CartService(session=session, settings=ctx.settings)
            req = AddToCartRequest(
                dish_id=params.dish_id,
                quantity=params.quantity,
                idempotency_key=params.idempotency_key,
            )
            view = await svc.add_to_cart(
                principal=principal,
                payload=req,
                request_id=get_request_id(),
            )
            return _map_cart_view(view)

        return await execute_mcp_tool(
            ctx=ctx,
            tool_name="add_to_cart",
            required_scope="cart:write",
            handler=_run,
        )

    @mcp.tool(
        name="view_cart",
        description=(
            "View the authenticated customer's active cart, authoritative prices in paise, "
            "effective constraints, ETA, eligibility violations, and high-value approval flag."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    async def view_cart() -> CartViewOutput:
        async def _run(principal, session):  # type: ignore[no-untyped-def]
            svc = CartService(session=session, settings=ctx.settings)
            view = await svc.view_cart(principal)
            return _map_cart_view(view)

        return await execute_mcp_tool(
            ctx=ctx,
            tool_name="view_cart",
            required_scope="cart:read",
            handler=_run,
        )

    @mcp.tool(
        name="update_cart_item",
        description=(
            "Set an absolute quantity for an existing cart item (by item UUID or dish ID). "
            "Setting quantity=0 removes the item."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    async def update_cart_item(params: UpdateCartItemInput) -> CartViewOutput:
        async def _run(principal, session):  # type: ignore[no-untyped-def]
            svc = CartService(session=session, settings=ctx.settings)
            req = UpdateCartItemRequest(
                quantity=params.quantity,
                expected_cart_version=params.expected_cart_version,
                idempotency_key=params.idempotency_key,
            )
            view = await svc.update_cart_item(
                principal=principal,
                item_or_dish_id=params.item_or_dish_id,
                payload=req,
                request_id=get_request_id(),
            )
            return _map_cart_view(view)

        return await execute_mcp_tool(
            ctx=ctx,
            tool_name="update_cart_item",
            required_scope="cart:write",
            handler=_run,
        )

    @mcp.tool(
        name="remove_from_cart",
        description=(
            "Remove an item from the active cart (by item UUID or dish ID), while preserving "
            "persistent order constraints."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=False,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    async def remove_from_cart(params: RemoveFromCartInput) -> CartViewOutput:
        async def _run(principal, session):  # type: ignore[no-untyped-def]
            svc = CartService(session=session, settings=ctx.settings)
            view = await svc.remove_from_cart(
                principal=principal,
                item_or_dish_id=params.item_or_dish_id,
                expected_cart_version=params.expected_cart_version,
                idempotency_key=params.idempotency_key,
                request_id=get_request_id(),
            )
            return _map_cart_view(view)

        return await execute_mcp_tool(
            ctx=ctx,
            tool_name="remove_from_cart",
            required_scope="cart:write",
            handler=_run,
        )
