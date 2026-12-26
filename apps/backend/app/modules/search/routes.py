"""REST endpoints for structured restaurant and dish search."""

from __future__ import annotations

from app.api.dependencies import get_app_settings, get_db_session
from app.core.config import Settings
from app.modules.identity.authorization import require_scope
from app.modules.identity.schemas import AuthPrincipal
from app.modules.search.schemas import (
    DishSearchRequest,
    RestaurantSearchRequest,
    SearchDishesResponse,
    SearchRestaurantsResponse,
)
from app.modules.search.service import SearchService
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/search", tags=["Search & Recommendations"])


def get_search_service(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> SearchService:
    return SearchService(session=session, settings=settings)


@router.post(
    "/restaurants",
    response_model=SearchRestaurantsResponse,
    summary="Search restaurants with ETA estimation",
)
async def search_restaurants(
    payload: RestaurantSearchRequest,
    principal: AuthPrincipal = Depends(require_scope("catalogue:read")),
    service: SearchService = Depends(get_search_service),
) -> SearchRestaurantsResponse:
    return await service.search_restaurants(principal=principal, request=payload)


@router.post(
    "/dishes",
    response_model=SearchDishesResponse,
    summary="Search and rank eligible dishes with policy and ETA enforcement",
)
async def search_dishes(
    payload: DishSearchRequest,
    principal: AuthPrincipal = Depends(require_scope("catalogue:read")),
    service: SearchService = Depends(get_search_service),
) -> SearchDishesResponse:
    return await service.search_dishes(principal=principal, request=payload)
