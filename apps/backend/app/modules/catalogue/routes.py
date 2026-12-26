"""REST endpoints for restaurant listing, lookup, and policy-filtered menus."""

from __future__ import annotations

from app.api.dependencies import get_app_settings, get_db_session, get_redis_manager
from app.core.config import Settings
from app.infrastructure.database.enums import DietType, PriceComparison
from app.infrastructure.redis.client import RedisClientManager
from app.modules.catalogue.schemas import MenuResponse, RestaurantListResponse, RestaurantPublic
from app.modules.catalogue.service import CatalogueService
from app.modules.identity.authorization import require_scope
from app.modules.identity.schemas import AuthPrincipal, normalize_allergens
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/restaurants", tags=["Catalogue"])


def get_catalogue_service(
    session: AsyncSession = Depends(get_db_session),
    redis_manager: RedisClientManager = Depends(get_redis_manager),
    settings: Settings = Depends(get_app_settings),
) -> CatalogueService:
    return CatalogueService(session=session, redis_manager=redis_manager, settings=settings)


@router.get("", response_model=RestaurantListResponse, summary="List restaurants")
async def list_restaurants(
    city: str | None = Query(default=None, max_length=64),
    cuisine: str | None = Query(default=None, max_length=64),
    is_open: bool | None = Query(default=None),
    query: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1000),
    _principal: AuthPrincipal = Depends(require_scope("catalogue:read")),
    service: CatalogueService = Depends(get_catalogue_service),
) -> RestaurantListResponse:
    return await service.list_restaurants(
        city=city,
        cuisine=cuisine,
        is_open=is_open,
        query=query,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{restaurant_id}",
    response_model=RestaurantPublic,
    summary="Get restaurant details by ID",
)
async def get_restaurant(
    restaurant_id: str,
    _principal: AuthPrincipal = Depends(require_scope("catalogue:read")),
    service: CatalogueService = Depends(get_catalogue_service),
) -> RestaurantPublic:
    restaurant, _ = await service.get_restaurant(restaurant_id)
    return restaurant


@router.get(
    "/{restaurant_id}/menu",
    response_model=MenuResponse,
    summary="Get policy-filtered menu for a restaurant",
)
async def get_restaurant_menu(
    restaurant_id: str,
    diet: DietType | None = Query(default=None),
    allergens: list[str] = Query(default=[]),
    max_price_paise: int | None = Query(default=None, ge=0, le=100_000_000),
    price_comparison: PriceComparison = Query(default=PriceComparison.LTE),
    min_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    spice_level: int | None = Query(default=None, ge=0, le=5),
    query: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=500),
    principal: AuthPrincipal = Depends(require_scope("catalogue:read")),
    service: CatalogueService = Depends(get_catalogue_service),
) -> MenuResponse:
    norm_allergens = normalize_allergens(allergens) if allergens else []
    return await service.get_menu(
        restaurant_id=restaurant_id,
        principal=principal,
        diet=diet,
        restricted_allergens=norm_allergens,
        max_price_paise=max_price_paise,
        price_comparison=price_comparison,
        min_rating=min_rating,
        spice_level=spice_level,
        query=query,
        limit=limit,
        offset=offset,
    )
