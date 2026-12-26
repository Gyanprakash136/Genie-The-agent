"""Pydantic schemas for persistent order constraints and cart operations."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.infrastructure.database.enums import DietType, PriceComparison
from app.modules.identity.schemas import normalize_allergens
from pydantic import BaseModel, ConfigDict, Field, field_validator

HIGH_VALUE_THRESHOLD_PAISE = 200_000


class SetOrderConstraintsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required_diet: DietType | None = None
    additional_allergens: list[str] | None = Field(default=None, max_length=20)
    unsupported_allergens: list[str] | None = Field(default=None, max_length=20)
    max_budget_paise: int | None = Field(default=None, ge=0, le=100_000_000)
    price_comparison: PriceComparison | None = None
    max_eta_minutes: int | None = Field(default=None, ge=1, le=240)
    mandatory_restaurant_id: str | None = Field(default=None, max_length=32)
    spice_preference: str | None = Field(default=None, max_length=32)
    cuisine_preferences: list[str] | None = Field(default=None, max_length=10)
    allow_budget_loosening: bool = False
    allow_eta_loosening: bool = False
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("additional_allergens")
    @classmethod
    def _validate_allergens(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        return normalize_allergens(values)


class AddToCartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(min_length=1, max_length=32)
    quantity: int = Field(default=1, ge=1, le=50)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class UpdateCartItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(ge=0, le=50)
    expected_cart_version: int | None = Field(default=None, ge=1)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class OrderConstraintsView(BaseModel):
    constraint_id: uuid.UUID
    cart_id: uuid.UUID | None
    version: int
    effective_diet: DietType
    effective_allergens: list[str]
    max_budget_paise: int | None
    price_comparison: PriceComparison
    max_eta_minutes: int | None
    mandatory_restaurant_id: str | None
    spice_preference: str | None
    cuisine_preferences: list[str]
    diet_loosening_blocked: bool = False
    unverified_allergens: list[str] = Field(default_factory=list)
    updated_at: datetime


class CartItemView(BaseModel):
    item_id: uuid.UUID
    dish_id: str
    dish_name: str
    quantity: int
    cart_unit_price_paise: int
    current_unit_price_paise: int
    price_changed: bool
    line_total_paise: int
    prep_time_minutes: int
    is_eligible: bool
    rejection_code: str | None = None
    rejection_reason: str | None = None


class CartViewResponse(BaseModel):
    cart_id: uuid.UUID | None
    cart_version: int
    status: str
    restaurant_id: str | None
    restaurant_name: str | None
    restaurant_is_open: bool | None
    items: list[CartItemView]
    subtotal_paise: int
    total_paise: int
    requires_additional_approval: bool
    is_valid_for_checkout: bool
    invalid_item_ids: list[uuid.UUID]
    exceeds_default_budget: bool
    estimated_eta_minutes: int | None
    is_eta_approximate: bool | None
    location_source: str | None
    effective_constraints: OrderConstraintsView | None
    warnings: list[str]
