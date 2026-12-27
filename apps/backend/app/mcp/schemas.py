"""Typed Pydantic v2 input and output schemas for all 11 Twiggy MCP tools."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.infrastructure.database.enums import DietType, PriceComparison


class SearchRestaurantsInput(BaseModel):
    city: str | None = Field(default=None, description="City name (defaults to profile city).")
    restaurant_name: str | None = Field(default=None, description="Filter by restaurant name.")
    cuisine: str | None = Field(default=None, description="Filter by cuisine.")
    dish_name: str | None = Field(default=None, description="Filter by dish name.")
    diet: DietType | None = Field(
        default=None, description="Dietary preference (cannot loosen profile diet)."
    )
    allergens: list[str] = Field(
        default_factory=list, description="Additional allergens to exclude."
    )
    max_price_inr: float | None = Field(
        default=None, ge=0, description="Maximum total price in INR for the requested portions."
    )
    price_comparison: PriceComparison = Field(
        default=PriceComparison.LTE, description="'lt' (under) or 'lte' (up to)."
    )
    max_eta_minutes: int | None = Field(
        default=None, ge=1, le=360, description="Maximum delivery ETA in minutes."
    )
    min_rating: float | None = Field(default=None, ge=0, le=5, description="Minimum rating.")
    spice_preference: int | None = Field(
        default=None, ge=1, le=5, description="Preferred spice level (1-5)."
    )
    quantity: int = Field(
        default=1,
        ge=1,
        le=50,
        description="Explicit number of portions; do not infer portions from group size.",
    )
    sort_by: Literal["recommended", "price_asc", "rating_desc", "eta_asc"] = Field(
        default="recommended",
        description="Requested ranking: recommended, cheapest, highest rated, or fastest.",
    )
    limit: int = Field(default=3, ge=1, le=25, description="Maximum results to return.")


class McpDishMatch(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_id: str
    restaurant_name: str
    cuisine: str
    is_open: bool
    restaurant_rating: float
    dish_rating: float
    price_paise: int
    price_inr: float
    dietary_category: str
    is_jain_friendly: bool
    declared_allergens: list[str] | None
    spice_level: int
    prep_time_minutes: int
    estimated_eta_minutes: int
    reasons: list[str]


class SearchRestaurantsOutput(BaseModel):
    city: str
    total_matches: int
    results: list[McpDishMatch]
    warnings: list[str]


class GetMenuInput(BaseModel):
    restaurant_id: str = Field(
        min_length=1, max_length=32, description="Restaurant ID (e.g. R001)."
    )
    dish_name: str | None = Field(default=None, description="Optional dish name filter.")
    limit: int = Field(default=25, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class McpMenuItem(BaseModel):
    dish_id: str
    name: str
    price_paise: int
    price_inr: float
    dietary_category: str
    is_jain_friendly: bool
    declared_allergens: list[str] | None
    spice_level: int
    prep_time_minutes: int
    rating: float
    is_available: bool


class GetMenuOutput(BaseModel):
    restaurant_id: str
    restaurant_name: str
    city: str
    cuisine: str
    is_open: bool
    rating: float
    estimated_eta_minutes: int | None
    total_items: int
    items: list[McpMenuItem]


class SetOrderConstraintsInput(BaseModel):
    additional_allergens: list[str] | None = Field(
        default=None, description="Additional allergens to exclude."
    )
    unsupported_allergens: list[str] | None = Field(
        default=None,
        description="Unsupported allergen exclusions (e.g. sesame) that cannot be verified.",
    )
    diet: DietType | None = Field(default=None, description="Stricter dietary constraint.")
    max_budget_inr: float | None = Field(
        default=None, ge=0, description="Explicit order spending limit in INR."
    )
    price_comparison: PriceComparison | None = Field(
        default=None, description="'lt' (under) or 'lte' (up to)."
    )
    max_eta_minutes: int | None = Field(
        default=None, ge=1, le=360, description="Maximum delivery ETA in minutes."
    )
    cuisine_preferences: list[str] | None = None
    spice_preference: int | None = Field(default=None, ge=1, le=5)


class SetOrderConstraintsOutput(BaseModel):
    constraint_version: int
    cart_version: int | None
    effective_diet: str
    effective_allergens: list[str]
    max_budget_paise: int | None
    price_comparison: str
    max_eta_minutes: int | None
    invalid_item_ids: list[uuid.UUID]
    warnings: list[str]


class AddToCartInput(BaseModel):
    dish_id: str = Field(min_length=1, max_length=32, description="Dish ID (e.g. D0001).")
    quantity: int = Field(default=1, ge=1, le=50, description="Additive quantity (default 1).")
    expected_cart_version: int | None = Field(default=None, ge=1)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class UpdateCartItemInput(BaseModel):
    item_or_dish_id: str = Field(
        min_length=1, max_length=64, description="Cart item UUID or dish ID (e.g. D0001)."
    )
    quantity: int = Field(ge=0, le=50, description="New absolute quantity (0 removes the item).")
    expected_cart_version: int | None = Field(default=None, ge=1)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class RemoveFromCartInput(BaseModel):
    item_or_dish_id: str = Field(
        min_length=1, max_length=64, description="Cart item UUID or dish ID (e.g. D0001)."
    )
    expected_cart_version: int | None = Field(default=None, ge=1)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class McpCartItem(BaseModel):
    item_id: uuid.UUID
    dish_id: str
    dish_name: str
    quantity: int
    unit_price_paise: int
    line_total_paise: int
    is_eligible: bool


class CartViewOutput(BaseModel):
    cart_id: uuid.UUID | None
    cart_version: int
    status: str
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[McpCartItem]
    subtotal_paise: int
    total_paise: int
    currency: str = "INR"
    estimated_eta_minutes: int | None
    is_valid_for_checkout: bool
    invalid_item_ids: list[uuid.UUID]
    requires_additional_approval: bool
    effective_diet: str
    effective_allergens: list[str]
    max_budget_paise: int | None
    warnings: list[str]


class PreviewOrderInput(BaseModel):
    address_id: uuid.UUID | None = None


class PreviewOrderOutput(BaseModel):
    cart_id: uuid.UUID
    cart_version: int
    restaurant_id: str
    restaurant_name: str
    items: list[McpCartItem]
    subtotal_paise: int
    total_paise: int
    currency: str = "INR"
    estimated_eta_minutes: int
    confirmation_id: str
    confirmation_expires_at: datetime
    requires_additional_approval: bool
    approval_stage: str
    payment_mode: Literal["simulated"] = "simulated"
    warnings: list[str]


class PlaceOrderInput(BaseModel):
    confirmation_id: str = Field(
        min_length=16, max_length=256, description="Confirmation ID from preview_order."
    )
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class PlaceOrderOutput(BaseModel):
    status: str
    order_id: uuid.UUID | None = None
    order_number: str | None = None
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    total_paise: int
    currency: str = "INR"
    estimated_eta_minutes: int | None = None
    payment_mode: Literal["simulated"] = "simulated"
    requires_additional_approval: bool = False
    challenge_id: str | None = None
    second_confirmation_id: str | None = None
    second_confirmation_expires_at: str | None = None
    approval_review_url: str | None = None
    message: str


class TrackOrderInput(BaseModel):
    order_id: uuid.UUID = Field(description="Order UUID returned by place_order.")


class McpOrderStatusEvent(BaseModel):
    sequence_number: int
    previous_status: str | None
    new_status: str
    created_at: datetime


class TrackOrderOutput(BaseModel):
    order_id: uuid.UUID
    order_number: str
    restaurant_id: str
    restaurant_name: str
    status: str
    total_paise: int
    currency: str = "INR"
    estimated_eta_minutes: int
    is_cancellable: bool
    is_simulated: bool = True
    status_history: list[McpOrderStatusEvent]


class CancelOrderInput(BaseModel):
    order_id: uuid.UUID = Field(description="Order UUID to cancel.")
    reason: str | None = Field(default=None, max_length=255)


class CancelOrderOutput(BaseModel):
    order_id: uuid.UUID
    order_number: str
    status: str
    cancelled_at: datetime
    already_cancelled: bool
    payment_mode: Literal["simulated"] = "simulated"
    message: str
