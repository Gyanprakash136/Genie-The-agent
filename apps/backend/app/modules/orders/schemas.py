"""Typed Pydantic v2 schemas for orders, tracking, cancellation, and notifications."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class OrderItemResponse(BaseModel):
    item_id: uuid.UUID
    dish_id: str
    dish_name: str
    dietary_category: str
    is_jain_friendly: bool
    allergens: list[str] | None
    unit_price_paise: int
    quantity: int
    line_total_paise: int


class OrderPlacedResponse(BaseModel):
    order_id: uuid.UUID
    order_number: str
    status: str
    restaurant_id: str
    restaurant_name: str
    items: list[OrderItemResponse]
    subtotal_paise: int
    delivery_fee_paise: int
    total_paise: int
    currency: str = "INR"
    estimated_eta_minutes: int
    delivery_city: str
    delivery_location_source: str
    payment_mode: Literal["simulated"] = "simulated"
    created_at: datetime


class OrderStatusEventResponse(BaseModel):
    event_id: uuid.UUID
    sequence_number: int
    previous_status: str | None
    new_status: str
    event_source: str
    created_at: datetime
    metadata: dict[str, object] | None = None


class OrderTrackingResponse(BaseModel):
    order_id: uuid.UUID
    order_number: str
    restaurant_id: str
    restaurant_name: str
    items: list[OrderItemResponse]
    subtotal_paise: int
    delivery_fee_paise: int
    total_paise: int
    currency: str = "INR"
    status: str
    created_at: datetime
    updated_at: datetime
    estimated_eta_minutes: int
    delivered_at: datetime | None
    cancelled_at: datetime | None
    cancellation_reason: str | None
    is_cancellable: bool
    is_simulated: bool = True
    payment_mode: Literal["simulated"] = "simulated"
    status_history: list[OrderStatusEventResponse]


class OrderSummaryResponse(BaseModel):
    order_id: uuid.UUID
    order_number: str
    restaurant_id: str
    restaurant_name: str
    status: str
    total_paise: int
    currency: str = "INR"
    estimated_eta_minutes: int
    is_cancellable: bool
    created_at: datetime
    updated_at: datetime


class OrderHistoryResponse(BaseModel):
    orders: list[OrderSummaryResponse]
    total: int
    limit: int
    offset: int


class CancelOrderRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=255)


class CancelOrderResponse(BaseModel):
    order_id: uuid.UUID
    order_number: str
    status: str
    cancelled_at: datetime
    cancellation_reason: str | None
    already_cancelled: bool = False
    payment_mode: Literal["simulated"] = "simulated"
    message: str


class NotificationResponse(BaseModel):
    notification_id: uuid.UUID
    notification_type: str
    resource_type: str | None
    resource_id: str | None
    title: str
    body: str
    is_read: bool
    read_at: datetime | None
    created_at: datetime


class NotificationListResponse(BaseModel):
    notifications: list[NotificationResponse]
    total: int
    limit: int
    offset: int
