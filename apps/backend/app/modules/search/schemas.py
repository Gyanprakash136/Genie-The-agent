"""Typed search request and response schemas."""

from __future__ import annotations

import uuid
from typing import Literal

from app.infrastructure.database.enums import DietType, PriceComparison
from app.modules.identity.schemas import normalize_allergens, normalize_city
from app.modules.policy.schemas import ALLERGEN_SAFETY_CAVEAT
from app.modules.search.eta import LocationSourceType
from pydantic import BaseModel, ConfigDict, Field, field_validator

SortPreference = Literal["recommended", "price_asc", "rating_desc", "eta_asc"]

NoMatchCategory = Literal[
    "no_matching_restaurant",
    "no_matching_dish",
    "restaurant_closed",
    "dietary_excluded",
    "allergen_excluded",
    "price_excluded",
    "eta_excluded",
    "ambiguous_match",
]


class DishSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    city: str | None = Field(default=None, max_length=64)
    address_id: uuid.UUID | None = None
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)

    restaurant_id: str | None = Field(default=None, max_length=32)
    restaurant_name: str | None = Field(default=None, max_length=120)
    dish_name: str | None = Field(default=None, max_length=120)
    cuisine: str | None = Field(default=None, max_length=64)

    diet: DietType | None = None
    restricted_allergens: list[str] = Field(default_factory=list, max_length=20)

    min_price_paise: int | None = Field(default=None, ge=0, le=100_000_000)
    max_price_paise: int | None = Field(default=None, ge=0, le=100_000_000)
    price_comparison: PriceComparison = PriceComparison.LTE

    min_rating: float | None = Field(default=None, ge=0.0, le=5.0)
    spice_preference: int | None = Field(default=None, ge=0, le=5)
    max_eta_minutes: int | None = Field(default=None, ge=1, le=240)
    quantity: int = Field(default=1, ge=1, le=50)
    only_open: bool = True

    limit: int = Field(default=5, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=500)
    sort_by: SortPreference = "recommended"

    @field_validator("city")
    @classmethod
    def _validate_city(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return normalize_city(value)

    @field_validator("restricted_allergens")
    @classmethod
    def _validate_allergens(cls, values: list[str]) -> list[str]:
        return normalize_allergens(values)


class RestaurantSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    city: str | None = Field(default=None, max_length=64)
    address_id: uuid.UUID | None = None
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)

    query: str | None = Field(default=None, max_length=120)
    cuisine: str | None = Field(default=None, max_length=64)
    min_rating: float | None = Field(default=None, ge=0.0, le=5.0)
    max_eta_minutes: int | None = Field(default=None, ge=1, le=240)
    only_open: bool = True

    limit: int = Field(default=10, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=500)


class LocationContext(BaseModel):
    city: str
    latitude: float
    longitude: float
    source: LocationSourceType
    is_approximate: bool


class AmbiguousMatch(BaseModel):
    id: str
    name: str
    city: str


class RecommendedDish(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_id: str
    restaurant_name: str
    cuisine: str
    price_paise: int
    rating: float
    restaurant_rating: float
    spice_level: int | None
    dietary_category: str
    is_jain_friendly: bool
    declared_allergens: list[str] | None
    allergen_caveat: str = ALLERGEN_SAFETY_CAVEAT
    prep_time_minutes: int
    distance_km: float
    estimated_route_km: float
    estimated_travel_minutes: float
    estimated_eta_minutes: int
    is_eta_approximate: bool
    exceeds_default_budget: bool
    recommendation_score: float
    reasons: list[str]


class RecommendedRestaurant(BaseModel):
    restaurant_id: str
    restaurant_name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str
    price_band: int
    distance_km: float
    estimated_eta_minutes: int
    is_eta_approximate: bool


class SearchDishesResponse(BaseModel):
    items: list[RecommendedDish]
    total_eligible: int
    limit: int
    offset: int
    location: LocationContext
    diet_loosening_blocked: bool = False
    no_match_reason: NoMatchCategory | None = None
    no_match_detail: str | None = None
    ambiguous_restaurants: list[AmbiguousMatch] = Field(default_factory=list)


class SearchRestaurantsResponse(BaseModel):
    items: list[RecommendedRestaurant]
    total_eligible: int
    limit: int
    offset: int
    location: LocationContext
    no_match_reason: NoMatchCategory | None = None
    no_match_detail: str | None = None
    ambiguous_restaurants: list[AmbiguousMatch] = Field(default_factory=list)
