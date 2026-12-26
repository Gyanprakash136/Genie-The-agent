"""SQL candidate retrieval repository for restaurant and dish search."""

from __future__ import annotations

from dataclasses import dataclass

from app.infrastructure.database.enums import DietType, DishDietaryCategory, PriceComparison
from app.modules.catalogue.models import Dish, Restaurant
from app.modules.catalogue.repository import escape_like_pattern, normalize_search_text
from app.modules.search.schemas import AmbiguousMatch, NoMatchCategory
from sqlalchemy import Text, func, not_, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class DishCandidateRow:
    dish_id: str
    dish_name: str
    dietary_category: str
    is_jain_friendly: bool
    spice_level: int | None
    allergens: list[str] | None
    price_paise: int
    prep_time_minutes: int
    dish_rating: float
    dish_is_available: bool
    restaurant_id: str
    restaurant_name: str
    city: str
    cuisine: str
    restaurant_rating: float
    restaurant_lat: float
    restaurant_lng: float
    restaurant_is_open: bool


@dataclass(frozen=True, slots=True)
class RestaurantCandidateRow:
    restaurant_id: str
    restaurant_name: str
    city: str
    cuisine: str
    rating: float
    latitude: float
    longitude: float
    is_open: bool
    open_hours: str
    price_band: int
    min_prep_minutes: int


class SearchRepository:
    """Indexed PostgreSQL candidate retrieval (excludes raw_description)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find_matching_restaurants(
        self,
        *,
        city: str,
        name_query: str,
    ) -> list[AmbiguousMatch]:
        norm = normalize_search_text(name_query)
        exact_stmt = (
            select(Restaurant.id, Restaurant.name, Restaurant.city)
            .where(Restaurant.city == city, func.lower(Restaurant.name) == norm.lower())
            .order_by(Restaurant.id.asc())
        )
        exact = (await self._session.execute(exact_stmt)).all()
        if exact:
            return [AmbiguousMatch(id=r.id, name=r.name, city=r.city) for r in exact]

        escaped = escape_like_pattern(norm)
        partial_stmt = (
            select(Restaurant.id, Restaurant.name, Restaurant.city)
            .where(Restaurant.city == city, Restaurant.name.ilike(f"%{escaped}%", escape="\\"))
            .order_by(Restaurant.rating.desc(), Restaurant.id.asc())
            .limit(10)
        )
        rows = (await self._session.execute(partial_stmt)).all()
        return [AmbiguousMatch(id=r.id, name=r.name, city=r.city) for r in rows]

    async def fetch_dish_candidates(
        self,
        *,
        city: str,
        effective_diet: DietType,
        restricted_allergens: frozenset[str],
        only_open: bool = True,
        restaurant_id: str | None = None,
        restaurant_name: str | None = None,
        dish_name: str | None = None,
        cuisine: str | None = None,
        min_price_paise: int | None = None,
        max_price_paise: int | None = None,
        price_comparison: PriceComparison = PriceComparison.LTE,
        min_rating: float | None = None,
    ) -> list[DishCandidateRow]:
        filters = [
            Restaurant.city == city,
            Dish.is_available.is_(True),
        ]
        if only_open:
            filters.append(Restaurant.is_open.is_(True))
        if restaurant_id is not None:
            filters.append(Restaurant.id == restaurant_id.strip())
        if restaurant_name:
            escaped_r = escape_like_pattern(normalize_search_text(restaurant_name))
            filters.append(Restaurant.name.ilike(f"%{escaped_r}%", escape="\\"))
        if dish_name:
            escaped_d = escape_like_pattern(normalize_search_text(dish_name))
            filters.append(Dish.name.ilike(f"%{escaped_d}%", escape="\\"))
        if cuisine:
            filters.append(func.lower(Restaurant.cuisine) == cuisine.strip().lower())

        if effective_diet == DietType.VEG:
            filters.append(Dish.dietary_category == DishDietaryCategory.VEG.value)
        elif effective_diet == DietType.JAIN:
            filters.append(Dish.dietary_category == DishDietaryCategory.VEG.value)
            filters.append(Dish.is_jain_friendly.is_(True))
        elif effective_diet == DietType.EGGETARIAN:
            filters.append(
                Dish.dietary_category.in_(
                    [DishDietaryCategory.VEG.value, DishDietaryCategory.EGG.value]
                )
            )

        if restricted_allergens:
            filters.append(Dish.allergens.is_not(None))
            filters.append(
                not_(Dish.allergens.cast(ARRAY(Text)).op("&&")(sorted(restricted_allergens)))
            )

        if min_price_paise is not None:
            filters.append(Dish.price_paise >= min_price_paise)
        if max_price_paise is not None:
            if price_comparison == PriceComparison.LT:
                filters.append(Dish.price_paise < max_price_paise)
            else:
                filters.append(Dish.price_paise <= max_price_paise)

        if min_rating is not None:
            filters.append(Dish.rating >= min_rating)

        stmt = (
            select(
                Dish.id.label("dish_id"),
                Dish.name.label("dish_name"),
                Dish.dietary_category,
                Dish.is_jain_friendly,
                Dish.spice_level,
                Dish.allergens,
                Dish.price_paise,
                Dish.prep_time_minutes,
                Dish.rating.label("dish_rating"),
                Dish.is_available.label("dish_is_available"),
                Restaurant.id.label("restaurant_id"),
                Restaurant.name.label("restaurant_name"),
                Restaurant.city,
                Restaurant.cuisine,
                Restaurant.rating.label("restaurant_rating"),
                Restaurant.latitude.label("restaurant_lat"),
                Restaurant.longitude.label("restaurant_lng"),
                Restaurant.is_open.label("restaurant_is_open"),
            )
            .join(Restaurant, Restaurant.id == Dish.restaurant_id)
            .where(*filters)
        )
        rows = (await self._session.execute(stmt)).all()
        return [
            DishCandidateRow(
                dish_id=r.dish_id,
                dish_name=r.dish_name,
                dietary_category=r.dietary_category,
                is_jain_friendly=bool(r.is_jain_friendly),
                spice_level=int(r.spice_level) if r.spice_level is not None else None,
                allergens=list(r.allergens) if r.allergens is not None else None,
                price_paise=int(r.price_paise),
                prep_time_minutes=int(r.prep_time_minutes),
                dish_rating=float(r.dish_rating),
                dish_is_available=bool(r.dish_is_available),
                restaurant_id=r.restaurant_id,
                restaurant_name=r.restaurant_name,
                city=r.city,
                cuisine=r.cuisine,
                restaurant_rating=float(r.restaurant_rating),
                restaurant_lat=float(r.restaurant_lat),
                restaurant_lng=float(r.restaurant_lng),
                restaurant_is_open=bool(r.restaurant_is_open),
            )
            for r in rows
        ]

    async def diagnose_empty_dish_search(
        self,
        *,
        city: str,
        restaurant_id: str | None,
        restaurant_name: str | None,
        dish_name: str | None,
        cuisine: str | None,
    ) -> tuple[NoMatchCategory, str]:
        """Identify the primary hard constraint excluding candidates."""
        if restaurant_id is not None:
            r_row = (
                await self._session.execute(
                    select(Restaurant.is_open, Restaurant.city).where(
                        Restaurant.id == restaurant_id.strip()
                    )
                )
            ).first()
            if r_row is None:
                return ("no_matching_restaurant", f"Restaurant {restaurant_id!r} does not exist.")
            if not r_row.is_open:
                return ("restaurant_closed", f"Restaurant {restaurant_id!r} is currently closed.")

        if restaurant_name:
            matches = await self.find_matching_restaurants(city=city, name_query=restaurant_name)
            if not matches:
                return (
                    "no_matching_restaurant",
                    f"No restaurant matching {restaurant_name!r} was found in {city}.",
                )

        if dish_name:
            escaped_d = escape_like_pattern(normalize_search_text(dish_name))
            d_cnt = int(
                (
                    await self._session.execute(
                        select(func.count())
                        .select_from(Dish)
                        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                        .where(
                            Restaurant.city == city,
                            Dish.name.ilike(f"%{escaped_d}%", escape="\\"),
                        )
                    )
                ).scalar_one()
            )
            if d_cnt == 0:
                return ("no_matching_dish", f"No dish matching {dish_name!r} found in {city}.")

        if cuisine:
            c_cnt = int(
                (
                    await self._session.execute(
                        select(func.count())
                        .select_from(Restaurant)
                        .where(
                            Restaurant.city == city,
                            Restaurant.is_open.is_(True),
                            func.lower(Restaurant.cuisine) == cuisine.strip().lower(),
                        )
                    )
                ).scalar_one()
            )
            if c_cnt == 0:
                return ("no_matching_restaurant", f"No open {cuisine} restaurants found in {city}.")

        return (
            "dietary_excluded",
            "No dishes matched the combined dietary, allergen, and price constraints.",
        )

    async def fetch_restaurant_candidates(
        self,
        *,
        city: str,
        only_open: bool = True,
        query: str | None = None,
        cuisine: str | None = None,
        min_rating: float | None = None,
    ) -> list[RestaurantCandidateRow]:
        filters = [Restaurant.city == city]
        if only_open:
            filters.append(Restaurant.is_open.is_(True))
        if query:
            escaped = escape_like_pattern(normalize_search_text(query))
            filters.append(Restaurant.name.ilike(f"%{escaped}%", escape="\\"))
        if cuisine:
            filters.append(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
        if min_rating is not None:
            filters.append(Restaurant.rating >= min_rating)

        min_prep_subq = (
            select(
                Dish.restaurant_id,
                func.coalesce(func.min(Dish.prep_time_minutes), 15).label("min_prep"),
            )
            .where(Dish.is_available.is_(True))
            .group_by(Dish.restaurant_id)
            .subquery()
        )

        stmt = (
            select(
                Restaurant.id.label("restaurant_id"),
                Restaurant.name.label("restaurant_name"),
                Restaurant.city,
                Restaurant.cuisine,
                Restaurant.rating,
                Restaurant.latitude,
                Restaurant.longitude,
                Restaurant.is_open,
                Restaurant.open_hours,
                Restaurant.price_band,
                func.coalesce(min_prep_subq.c.min_prep, 15).label("min_prep_minutes"),
            )
            .outerjoin(min_prep_subq, min_prep_subq.c.restaurant_id == Restaurant.id)
            .where(*filters)
        )
        rows = (await self._session.execute(stmt)).all()
        return [
            RestaurantCandidateRow(
                restaurant_id=r.restaurant_id,
                restaurant_name=r.restaurant_name,
                city=r.city,
                cuisine=r.cuisine,
                rating=float(r.rating),
                latitude=float(r.latitude),
                longitude=float(r.longitude),
                is_open=bool(r.is_open),
                open_hours=r.open_hours,
                price_band=int(r.price_band),
                min_prep_minutes=int(r.min_prep_minutes),
            )
            for r in rows
        ]
