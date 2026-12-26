"""Catalogue service with versioned Redis cache-aside and policy-filtered menus."""

from __future__ import annotations

import json

import structlog
from app.core.config import Settings
from app.core.exceptions import ResourceNotFoundError
from app.infrastructure.database.enums import DietType, PriceComparison
from app.infrastructure.redis.client import RedisClientManager
from app.modules.cart.repository import CartRepository
from app.modules.catalogue.repository import CatalogueRepository, normalize_search_text
from app.modules.catalogue.schemas import (
    DishPublic,
    MenuResponse,
    RestaurantListResponse,
    RestaurantPublic,
)
from app.modules.identity.repository import IdentityRepository
from app.modules.identity.schemas import AuthPrincipal, normalize_city
from app.modules.policy.constraints import resolve_effective_constraints
from app.modules.policy.eligibility import evaluate_dish_eligibility
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)

_CACHE_VERSION = "v1"


def restaurant_cache_key(restaurant_id: str) -> str:
    return f"twiggy:catalogue:{_CACHE_VERSION}:restaurant:{restaurant_id}"


def menu_cache_key(restaurant_id: str) -> str:
    return f"twiggy:catalogue:{_CACHE_VERSION}:menu:{restaurant_id}"


class CatalogueService:
    """Provides safe, cache-aside restaurant and policy-filtered menu retrieval."""

    def __init__(
        self,
        session: AsyncSession,
        redis_manager: RedisClientManager,
        settings: Settings,
    ) -> None:
        self._session = session
        self._repo = CatalogueRepository(session)
        self._identity_repo = IdentityRepository(session)
        self._cart_repo = CartRepository(session)
        self._redis_manager = redis_manager
        self._settings = settings

    async def _cache_get(self, key: str) -> str | None:
        client = self._redis_manager.get_client()
        if client is None:
            return None
        try:
            val: str | None = await client.get(key)
            return val
        except Exception as exc:
            logger.warning("catalogue_cache_get_failed", error_type=type(exc).__name__)
            return None

    async def _cache_set(self, key: str, payload: str) -> None:
        client = self._redis_manager.get_client()
        if client is None:
            return
        try:
            await client.set(key, payload, ex=self._settings.catalogue_cache_ttl_seconds)
        except Exception as exc:
            logger.warning("catalogue_cache_set_failed", error_type=type(exc).__name__)

    async def list_restaurants(
        self,
        *,
        city: str | None = None,
        cuisine: str | None = None,
        is_open: bool | None = None,
        query: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> RestaurantListResponse:
        norm_city = normalize_city(city) if city else None
        items, total = await self._repo.list_restaurants(
            city=norm_city,
            cuisine=cuisine,
            is_open=is_open,
            query=query,
            limit=limit,
            offset=offset,
        )
        return RestaurantListResponse(items=items, total=total, limit=limit, offset=offset)

    async def get_restaurant(self, restaurant_id: str) -> tuple[RestaurantPublic, bool]:
        key = restaurant_cache_key(restaurant_id)
        cached = await self._cache_get(key)
        if cached is not None:
            return RestaurantPublic.model_validate_json(cached), True

        restaurant = await self._repo.get_restaurant_by_id(restaurant_id)
        if restaurant is None:
            raise ResourceNotFoundError(f"Restaurant {restaurant_id!r} was not found.")

        await self._cache_set(key, restaurant.model_dump_json())
        return restaurant, False

    async def get_menu(
        self,
        *,
        restaurant_id: str,
        principal: AuthPrincipal,
        diet: DietType | None = None,
        restricted_allergens: list[str] = (),  # type: ignore[assignment]
        max_price_paise: int | None = None,
        price_comparison: PriceComparison = PriceComparison.LTE,
        min_rating: float | None = None,
        spice_level: int | None = None,
        query: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> MenuResponse:
        restaurant, rest_hit = await self.get_restaurant(restaurant_id)

        m_key = menu_cache_key(restaurant_id)
        cached_menu = await self._cache_get(m_key)
        menu_hit = False
        if cached_menu is not None:
            raw_dishes = [DishPublic.model_validate(item) for item in json.loads(cached_menu)]
            menu_hit = True
        else:
            raw_dishes = await self._repo.get_raw_menu_dishes(restaurant_id)
            await self._cache_set(
                m_key,
                json.dumps([d.model_dump() for d in raw_dishes]),
            )

        profile = await self._identity_repo.get_profile(principal.user_id)
        active_cart = await self._cart_repo.get_active_cart(principal.user_id, for_update=False)
        order_constraint = (
            await self._cart_repo.get_order_constraint(
                user_id=principal.user_id,
                cart_id=active_cart.id,
                for_update=False,
            )
            if active_cart is not None
            else None
        )
        constraints = resolve_effective_constraints(
            profile=profile,
            order_constraint=order_constraint,
            request_diet=diet,
            request_allergens=restricted_allergens,
            request_max_price_paise=max_price_paise,
            request_price_comparison=price_comparison,
        )

        norm_query = normalize_search_text(query).lower() if query else None
        eligible: list[DishPublic] = []
        for dish in raw_dishes:
            # For generic menu browsing, pass restaurant_is_open=True so closed restaurants
            # still display their eligible dishes with restaurant.is_open=False on the header.
            res = evaluate_dish_eligibility(
                restaurant_is_open=True,
                dish_is_available=dish.is_available,
                dish_dietary_category=dish.dietary_category,
                dish_is_jain_friendly=dish.is_jain_friendly,
                dish_allergens=dish.allergens,
                dish_price_paise=dish.price_paise,
                eta_minutes=None,
                constraints=constraints,
            )
            if not res.is_eligible:
                continue
            if min_rating is not None and dish.rating < min_rating:
                continue
            if spice_level is not None and dish.spice_level != spice_level:
                continue
            if norm_query and norm_query not in dish.name.lower():
                continue
            eligible.append(dish)

        total = len(eligible)
        paged = eligible[offset : offset + limit]
        return MenuResponse(
            restaurant=restaurant,
            items=paged,
            total=total,
            limit=limit,
            offset=offset,
            cache_hit=(rest_hit and menu_hit),
            diet_loosening_blocked=constraints.diet_loosening_blocked,
        )
