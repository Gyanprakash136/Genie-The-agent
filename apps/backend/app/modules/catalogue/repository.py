"""PostgreSQL catalogue repository using explicit column projections."""

from __future__ import annotations

from app.modules.catalogue.models import Dish, Restaurant
from app.modules.catalogue.schemas import DishPublic, RestaurantPublic
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


def escape_like_pattern(term: str) -> str:
    """Escape SQL LIKE wildcards so literal user text is matched safely."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def normalize_search_text(term: str) -> str:
    """Normalize whitespace and casing for deterministic text matching."""
    return " ".join(term.strip().split())


_RESTAURANT_COLS = (
    Restaurant.id,
    Restaurant.name,
    Restaurant.city,
    Restaurant.cuisine,
    Restaurant.rating,
    Restaurant.latitude,
    Restaurant.longitude,
    Restaurant.is_open,
    Restaurant.open_hours,
    Restaurant.price_band,
)

_DISH_COLS = (
    Dish.id,
    Dish.restaurant_id,
    Dish.name,
    Dish.dietary_category,
    Dish.is_jain_friendly,
    Dish.spice_level,
    Dish.allergens,
    Dish.price_paise,
    Dish.prep_time_minutes,
    Dish.rating,
    Dish.is_available,
)


def _row_to_restaurant(row: object) -> RestaurantPublic:
    r = row  # SQLAlchemy Row
    return RestaurantPublic(
        id=r.id,  # type: ignore[attr-defined]
        name=r.name,  # type: ignore[attr-defined]
        city=r.city,  # type: ignore[attr-defined]
        cuisine=r.cuisine,  # type: ignore[attr-defined]
        rating=float(r.rating),  # type: ignore[attr-defined]
        latitude=float(r.latitude),  # type: ignore[attr-defined]
        longitude=float(r.longitude),  # type: ignore[attr-defined]
        is_open=bool(r.is_open),  # type: ignore[attr-defined]
        open_hours=r.open_hours,  # type: ignore[attr-defined]
        price_band=int(r.price_band),  # type: ignore[attr-defined]
    )


def _row_to_dish(row: object) -> DishPublic:
    d = row
    return DishPublic(
        id=d.id,  # type: ignore[attr-defined]
        restaurant_id=d.restaurant_id,  # type: ignore[attr-defined]
        name=d.name,  # type: ignore[attr-defined]
        dietary_category=d.dietary_category,  # type: ignore[attr-defined]
        is_jain_friendly=bool(d.is_jain_friendly),  # type: ignore[attr-defined]
        spice_level=int(d.spice_level) if d.spice_level is not None else None,  # type: ignore[attr-defined]
        allergens=list(d.allergens) if d.allergens is not None else None,  # type: ignore[attr-defined]
        price_paise=int(d.price_paise),  # type: ignore[attr-defined]
        prep_time_minutes=int(d.prep_time_minutes),  # type: ignore[attr-defined]
        rating=float(d.rating),  # type: ignore[attr-defined]
        is_available=bool(d.is_available),  # type: ignore[attr-defined]
    )


class CatalogueRepository:
    """Read-only catalogue repository with explicit projections (excludes raw_description)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_restaurant_by_id(self, restaurant_id: str) -> RestaurantPublic | None:
        stmt = select(*_RESTAURANT_COLS).where(Restaurant.id == restaurant_id)
        row = (await self._session.execute(stmt)).first()
        return _row_to_restaurant(row) if row is not None else None

    async def get_dish_by_id(self, dish_id: str) -> DishPublic | None:
        stmt = select(*_DISH_COLS).where(Dish.id == dish_id)
        row = (await self._session.execute(stmt)).first()
        return _row_to_dish(row) if row is not None else None

    async def list_restaurants(
        self,
        *,
        city: str | None = None,
        cuisine: str | None = None,
        is_open: bool | None = None,
        query: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[RestaurantPublic], int]:
        filters = []
        if city is not None:
            filters.append(Restaurant.city == city)
        if cuisine is not None:
            filters.append(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
        if is_open is not None:
            filters.append(Restaurant.is_open.is_(is_open))
        if query:
            escaped = escape_like_pattern(normalize_search_text(query))
            filters.append(Restaurant.name.ilike(f"%{escaped}%", escape="\\"))

        count_stmt = select(func.count()).select_from(Restaurant).where(*filters)
        total = int((await self._session.execute(count_stmt)).scalar_one())

        stmt = (
            select(*_RESTAURANT_COLS)
            .where(*filters)
            .order_by(Restaurant.rating.desc(), Restaurant.id.asc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self._session.execute(stmt)).all()
        return [_row_to_restaurant(r) for r in rows], total

    async def get_raw_menu_dishes(self, restaurant_id: str) -> list[DishPublic]:
        stmt = (
            select(*_DISH_COLS).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id.asc())
        )
        rows = (await self._session.execute(stmt)).all()
        return [_row_to_dish(r) for r in rows]

    async def find_restaurants_by_name(
        self,
        name: str,
        *,
        city: str | None = None,
        limit: int = 10,
    ) -> list[RestaurantPublic]:
        norm = normalize_search_text(name)
        exact_stmt = select(*_RESTAURANT_COLS).where(func.lower(Restaurant.name) == norm.lower())
        if city is not None:
            exact_stmt = exact_stmt.where(Restaurant.city == city)
        exact_rows = (await self._session.execute(exact_stmt.limit(limit))).all()
        if exact_rows:
            return [_row_to_restaurant(r) for r in exact_rows]

        escaped = escape_like_pattern(norm)
        partial_stmt = select(*_RESTAURANT_COLS).where(
            Restaurant.name.ilike(f"%{escaped}%", escape="\\")
        )
        if city is not None:
            partial_stmt = partial_stmt.where(Restaurant.city == city)
        partial_rows = (
            await self._session.execute(
                partial_stmt.order_by(Restaurant.rating.desc(), Restaurant.id.asc()).limit(limit)
            )
        ).all()
        return [_row_to_restaurant(r) for r in partial_rows]
