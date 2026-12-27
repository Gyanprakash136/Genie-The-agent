"""Pydantic v2 and dataclass schemas for Genie agent orchestration and chat API."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.mcp.schemas import SearchRestaurantsOutput


class ConversationCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ConversationResponse(BaseModel):
    conversation_id: uuid.UUID
    title: str | None
    status: str
    agent_state: str
    state_metadata: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class ConversationMessageResponse(BaseModel):
    message_id: uuid.UUID
    role: str
    content: str
    sequence_number: int
    created_at: datetime


class RecommendationSet(SearchRestaurantsOutput):
    reference_id: str
    quantity: int | None = Field(ge=1, le=50)


class ConversationDetailResponse(BaseModel):
    conversation: ConversationResponse
    messages: list[ConversationMessageResponse]
    recommendations: RecommendationSet | None = None


class DeliveryReviewResponse(BaseModel):
    source: str
    city: str
    is_approximate: bool
    label: str | None = None
    address_line_1: str | None = None
    address_line_2: str | None = None
    landmark: str | None = None
    postal_code: str | None = None


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    reference_id: str | None = Field(default=None, max_length=64)
    explicit_confirm: bool = False
    explicit_decline: bool = False


class AgentStreamEvent(BaseModel):
    event_id: str
    conversation_id: uuid.UUID
    turn_id: uuid.UUID
    sequence_number: int
    event_type: str
    payload: dict[str, Any]


@dataclass(slots=True)
class StoredConfirmationSecret:
    user_id: uuid.UUID
    conversation_id: uuid.UUID
    confirmation_id: str | None
    second_confirmation_id: str | None
    challenge_id: str | None
    cart_version: int | None
    total_paise: int
    requires_additional_approval: bool
    expires_at: datetime
