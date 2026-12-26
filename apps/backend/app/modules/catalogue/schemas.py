"""Pydantic schemas for public catalogue and menu responses (raw_description excluded)."""

from __future__ import annotations

from app.modules.policy.schemas import ALLERGEN_SAFETY_CAVEAT
from pydantic import BaseModel, ConfigDict


class RestaurantPublic(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    latitude: float
    longitude: float
    is_open: bool
    open_hours: str
    price_band: int


class DishPublic(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    restaurant_id: str
    name: str
    dietary_category: str
    is_jain_friendly: bool
    spice_level: int | None
    allergens: list[str] | None
    price_paise: int
    prep_time_minutes: int
    rating: float
    is_available: bool
    allergen_caveat: str = ALLERGEN_SAFETY_CAVEAT


class RestaurantListResponse(BaseModel):
    items: list[RestaurantPublic]
    total: int
    limit: int
    offset: int


class MenuResponse(BaseModel):
    restaurant: RestaurantPublic
    items: list[DishPublic]
    total: int
    limit: int
    offset: int
    cache_hit: bool = False
    diet_loosening_blocked: bool = False
