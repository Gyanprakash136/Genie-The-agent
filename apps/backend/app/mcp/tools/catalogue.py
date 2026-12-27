"""MCP tools for restaurant search and menu retrieval."""

from __future__ import annotations

from decimal import Decimal

from app.core.exceptions import ValidationError
from app.mcp.context import MCPServiceContext, execute_mcp_tool
from app.mcp.schemas import (
    GetMenuInput,
    GetMenuOutput,
    McpDishMatch,
    McpMenuItem,
    SearchRestaurantsInput,
    SearchRestaurantsOutput,
)
from app.modules.catalogue.service import CatalogueService
from app.modules.identity.schemas import inr_to_paise
from app.modules.search.schemas import DishSearchRequest
from app.modules.search.service import SearchService
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations


def _to_paise(inr_amount: float | None) -> int | None:
    if inr_amount is None:
        return None
    try:
        return inr_to_paise(Decimal(str(inr_amount)))
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def register_catalogue_tools(mcp: MCPServer, ctx: MCPServiceContext) -> None:
    """Register search_restaurants and get_menu on the MCPServer."""

    @mcp.tool(
        name="search_restaurants",
        description=(
            "Search eligible open restaurants and dishes matching the customer's city, "
            "dietary profile, allergens, budget (in INR), and ETA constraints. "
            "Never overrides persistent profile safety restrictions."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    async def search_restaurants(
        params: SearchRestaurantsInput,
    ) -> SearchRestaurantsOutput:
        async def _run(principal, session):  # type: ignore[no-untyped-def]
            max_paise = _to_paise(params.max_price_inr)
            req = DishSearchRequest(
                city=params.city,
                restaurant_name=params.restaurant_name,
                cuisine=params.cuisine,
                dish_name=params.dish_name,
                diet=params.diet,
                restricted_allergens=params.allergens,
                max_price_paise=max_paise,
                price_comparison=params.price_comparison,
                max_eta_minutes=params.max_eta_minutes,
                min_rating=params.min_rating,
                spice_preference=params.spice_preference,
                quantity=params.quantity,
                sort_by=params.sort_by,
                only_open=True,
                limit=params.limit,
            )
            svc = SearchService(session=session, settings=ctx.settings)
            resp = await svc.search_dishes(principal=principal, request=req)
            warnings: list[str] = []
            if resp.diet_loosening_blocked:
                warnings.append("Requested diet was overridden by stricter profile diet.")
            if resp.no_match_detail:
                warnings.append(resp.no_match_detail)
            elif resp.no_match_reason:
                warnings.append(str(resp.no_match_reason))
            return SearchRestaurantsOutput(
                city=resp.location.city,
                total_matches=resp.total_eligible,
                results=[
                    McpDishMatch(
                        dish_id=item.dish_id,
                        dish_name=item.dish_name,
                        restaurant_id=item.restaurant_id,
                        restaurant_name=item.restaurant_name,
                        cuisine=item.cuisine,
                        is_open=True,
                        restaurant_rating=item.restaurant_rating,
                        dish_rating=item.rating,
                        price_paise=item.price_paise,
                        price_inr=round(item.price_paise / 100.0, 2),
                        dietary_category=item.dietary_category,
                        is_jain_friendly=item.is_jain_friendly,
                        declared_allergens=item.declared_allergens,
                        spice_level=item.spice_level if item.spice_level is not None else 1,
                        prep_time_minutes=item.prep_time_minutes,
                        estimated_eta_minutes=item.estimated_eta_minutes,
                        reasons=list(item.reasons),
                    )
                    for item in resp.items
                ],
                warnings=warnings,
            )

        return await execute_mcp_tool(
            ctx=ctx,
            tool_name="search_restaurants",
            required_scope="catalogue:read",
            handler=_run,
        )

    @mcp.tool(
        name="get_menu",
        description=(
            "Retrieve eligible menu items for a restaurant ID (e.g. R001), filtered by "
            "the customer's authoritative dietary and allergen restrictions. "
            "Closed restaurants are reported honestly with is_open=false."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
        structured_output=True,
    )
    async def get_menu(params: GetMenuInput) -> GetMenuOutput:
        async def _run(principal, session):  # type: ignore[no-untyped-def]
            svc = CatalogueService(
                session=session,
                redis_manager=ctx.redis_manager,
                settings=ctx.settings,
            )
            menu = await svc.get_menu(
                restaurant_id=params.restaurant_id,
                principal=principal,
                query=params.dish_name,
                limit=params.limit,
                offset=params.offset,
            )
            return GetMenuOutput(
                restaurant_id=menu.restaurant.id,
                restaurant_name=menu.restaurant.name,
                city=menu.restaurant.city,
                cuisine=menu.restaurant.cuisine,
                is_open=menu.restaurant.is_open,
                rating=menu.restaurant.rating,
                estimated_eta_minutes=None,
                total_items=menu.total,
                items=[
                    McpMenuItem(
                        dish_id=d.id,
                        name=d.name,
                        price_paise=d.price_paise,
                        price_inr=round(d.price_paise / 100.0, 2),
                        dietary_category=d.dietary_category,
                        is_jain_friendly=d.is_jain_friendly,
                        declared_allergens=d.allergens,
                        spice_level=d.spice_level if d.spice_level is not None else 1,
                        prep_time_minutes=d.prep_time_minutes,
                        rating=d.rating,
                        is_available=d.is_available,
                    )
                    for d in menu.items
                ],
            )

        return await execute_mcp_tool(
            ctx=ctx,
            tool_name="get_menu",
            required_scope="catalogue:read",
            handler=_run,
        )
