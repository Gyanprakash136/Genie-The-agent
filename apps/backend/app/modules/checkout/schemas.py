"""Typed Pydantic v2 request and response schemas for checkout and approvals."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class CheckoutPreviewRequest(BaseModel):
    address_id: uuid.UUID | None = None
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)


class CheckoutItemSnapshot(BaseModel):
    dish_id: str
    dish_name: str
    dietary_category: str
    is_jain_friendly: bool
    allergens: list[str] | None
    quantity: int
    unit_price_paise: int
    line_total_paise: int


class CheckoutEffectiveConstraints(BaseModel):
    effective_diet: str
    restricted_allergens: list[str]
    max_budget_paise: int | None
    price_comparison: str
    max_eta_minutes: int | None
    mandatory_restaurant_id: str | None


class CheckoutPreviewResponse(BaseModel):
    cart_id: uuid.UUID
    cart_version: int
    restaurant_id: str
    restaurant_name: str
    items: list[CheckoutItemSnapshot]
    subtotal_paise: int
    total_paise: int
    currency: str = "INR"
    estimated_eta_minutes: int
    is_eta_approximate: bool
    delivery_location_source: str
    delivery_city: str
    delivery_address_id: uuid.UUID | None = None
    effective_constraints: CheckoutEffectiveConstraints
    warnings: list[str]
    confirmation_id: str
    confirmation_expires_at: datetime
    requires_additional_approval: bool
    approval_stage: str
    payment_mode: Literal["simulated"] = "simulated"
    snapshot_fingerprint: str


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=16, max_length=256)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class CheckoutReconcileRequest(BaseModel):
    confirmation_id: str = Field(min_length=16, max_length=256)


class CheckoutReconcileResponse(BaseModel):
    status: Literal["placed", "not_placed"]
    order_id: uuid.UUID | None = None
    order_number: str | None = None


class ApprovalChallengeResponse(BaseModel):
    challenge_id: uuid.UUID
    confirmation_id: uuid.UUID
    restaurant_id: str
    restaurant_name: str
    items: list[CheckoutItemSnapshot]
    total_paise: int
    currency: str = "INR"
    status: str
    approval_stage: str
    expires_at: datetime
    resolved_at: datetime | None
    created_at: datetime


class ApprovalDecisionResponse(BaseModel):
    challenge_id: uuid.UUID
    confirmation_id: uuid.UUID
    status: str
    approval_stage: str
    resolved_at: datetime
    message: str
