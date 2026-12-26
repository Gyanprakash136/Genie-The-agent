"""Strongly typed Pydantic schemas and LLM-safe projections for dataset ingestion."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Literal

from app.modules.identity.schemas import inr_to_paise, normalize_allergens, normalize_city
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_RESTAURANT_ID_RE = re.compile(r"^R\d{3}$")
_DISH_ID_RE = re.compile(r"^D\d{4}$")

DishVegType = Literal["veg", "egg", "nonveg"]


class RawRestaurantRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str = Field(min_length=1, max_length=200)
    city: str = Field(min_length=2, max_length=64)
    cuisine: str = Field(min_length=1, max_length=128)
    description: str | None = None
    lat: float = Field(ge=-90.0, le=90.0)
    lng: float = Field(ge=-180.0, le=180.0)
    rating: float = Field(ge=0.0, le=5.0)
    open_hours: str = Field(min_length=1, max_length=64)
    is_open: bool
    price_band: int = Field(ge=1, le=4)

    @field_validator("id")
    @classmethod
    def _validate_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not _RESTAURANT_ID_RE.match(cleaned):
            raise ValueError(f"Invalid restaurant ID {value!r}; expected R###.")
        return cleaned

    @field_validator("name", "cuisine", "open_hours")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("city")
    @classmethod
    def _validate_city(cls, value: str) -> str:
        return normalize_city(value)


class RawDishRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    restaurant_id: str
    name: str = Field(min_length=1, max_length=200)
    veg_type: DishVegType
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str] | None = None
    price: Decimal = Field(ge=0)
    prep_minutes: int = Field(ge=1, le=240)
    rating: float = Field(ge=0.0, le=5.0)

    @field_validator("id")
    @classmethod
    def _validate_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not _DISH_ID_RE.match(cleaned):
            raise ValueError(f"Invalid dish ID {value!r}; expected D####.")
        return cleaned

    @field_validator("restaurant_id")
    @classmethod
    def _validate_restaurant_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not _RESTAURANT_ID_RE.match(cleaned):
            raise ValueError(f"Invalid restaurant_id {value!r}; expected R###.")
        return cleaned

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Dish name cannot be blank.")
        return cleaned

    @field_validator("allergens")
    @classmethod
    def _validate_allergens(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        return normalize_allergens(values)

    @field_validator("price")
    @classmethod
    def _validate_price(cls, value: Decimal) -> Decimal:
        inr_to_paise(value)
        return value

    @model_validator(mode="after")
    def _validate_jain_consistency(self) -> RawDishRecord:
        if self.jain_friendly and self.veg_type != "veg":
            raise ValueError("jain_friendly=true requires veg_type='veg'.")
        return self

    @property
    def price_paise(self) -> int:
        return inr_to_paise(self.price)


class LLMSafeRestaurantProjection(BaseModel):
    """Allowlisted restaurant fields safe for LLM context (excludes raw_description)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int


class LLMSafeDishProjection(BaseModel):
    """Allowlisted dish fields safe for LLM context."""

    model_config = ConfigDict(extra="forbid")

    id: str
    restaurant_id: str
    name: str
    dietary_category: DishVegType
    is_jain_friendly: bool
    spice_level: int
    allergens: list[str] | None
    price_paise: int
    prep_time_minutes: int
    rating: float


class ValidationFinding(BaseModel):
    filename: str
    record_id: str | None
    field_name: str | None
    error_category: str
    message: str


def to_llm_safe_restaurant(record: RawRestaurantRecord) -> LLMSafeRestaurantProjection:
    """Project a validated restaurant record into the LLM-safe allowlisted schema."""
    return LLMSafeRestaurantProjection(
        id=record.id,
        name=record.name,
        city=record.city,
        cuisine=record.cuisine,
        lat=record.lat,
        lng=record.lng,
        rating=record.rating,
        open_hours=record.open_hours,
        is_open=record.is_open,
        price_band=record.price_band,
    )


def to_llm_safe_dish(record: RawDishRecord) -> LLMSafeDishProjection:
    """Project a validated dish record into the LLM-safe allowlisted schema."""
    return LLMSafeDishProjection(
        id=record.id,
        restaurant_id=record.restaurant_id,
        name=record.name,
        dietary_category=record.veg_type,
        is_jain_friendly=record.jain_friendly,
        spice_level=record.spice_level,
        allergens=record.allergens,
        price_paise=record.price_paise,
        prep_time_minutes=record.prep_minutes,
        rating=record.rating,
    )
