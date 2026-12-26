"""Typed principals, scopes, normalization helpers, and API schemas for identity."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from app.infrastructure.database.enums import AccountStatus, AccountType, DietType, UserRole
from pydantic import BaseModel, ConfigDict, Field, field_validator

CredentialType = Literal["supabase_jwt", "mcp_bearer", "eval_bearer"]

COMMERCE_CUSTOMER_SCOPES: tuple[str, ...] = (
    "catalogue:read",
    "cart:read",
    "cart:write",
    "order:preview",
    "order:place",
    "order:read",
    "order:cancel",
)

WEB_CUSTOMER_EXTRA_SCOPES: tuple[str, ...] = (
    "profile:read",
    "profile:write",
    "token:manage",
)

SUPPORTED_CITIES: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "chennai": "Chennai",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "hyderabad": "Hyderabad",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "pune": "Pune",
}

ALLERGEN_ALIASES: dict[str, str] = {
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "nuts": "tree_nut",
    "egg": "egg",
    "eggs": "egg",
    "shellfish": "shellfish",
}


def normalize_city(value: str) -> str:
    cleaned = " ".join(value.strip().lower().split())
    canonical = SUPPORTED_CITIES.get(cleaned)
    if canonical is None:
        supported = ", ".join(sorted(set(SUPPORTED_CITIES.values())))
        raise ValueError(f"Unsupported city {value!r}. Supported cities: {supported}.")
    return canonical


def normalize_allergens(values: list[str]) -> list[str]:
    seen: set[str] = set()
    normalized: list[str] = []
    for raw in values:
        key = raw.strip().lower().replace("-", "_")
        canonical = ALLERGEN_ALIASES.get(key)
        if canonical is None:
            raise ValueError(f"Unsupported allergen {raw!r}.")
        if canonical not in seen:
            seen.add(canonical)
            normalized.append(canonical)
    return normalized


def inr_to_paise(amount_inr: int | float | Decimal | str) -> int:
    """Convert an INR amount to exact integer paise without binary float drift."""
    try:
        dec = Decimal(str(amount_inr))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Budget must be a valid numeric amount.") from exc
    if not dec.is_finite() or dec < 0:
        raise ValueError("Budget must be a non-negative finite number.")
    paise_dec = dec * Decimal("100")
    if paise_dec != paise_dec.to_integral_value():
        raise ValueError("Budget precision cannot exceed two decimal places (paise).")
    return int(paise_dec)


@dataclass(frozen=True, slots=True)
class AuthPrincipal:
    """Immutable authenticated principal derived from verified DB + credential state."""

    user_id: uuid.UUID
    supabase_user_id: uuid.UUID | None
    account_type: AccountType
    account_status: AccountStatus
    role: UserRole
    credential_type: CredentialType
    scopes: frozenset[str]
    token_id: uuid.UUID | None = None

    @property
    def is_evaluation(self) -> bool:
        return self.account_type == AccountType.EVALUATION

    @property
    def is_registered(self) -> bool:
        return self.account_type == AccountType.REGISTERED

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes


class EvalTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: DietType
    allergens: list[str] = Field(default_factory=list, max_length=20)
    city: str = Field(min_length=2, max_length=64)
    budget: Decimal | None = Field(default=None, ge=0, le=1_000_000)

    @field_validator("allergens")
    @classmethod
    def _validate_allergens(cls, values: list[str]) -> list[str]:
        return normalize_allergens(values)

    @field_validator("city")
    @classmethod
    def _validate_city(cls, value: str) -> str:
        return normalize_city(value)

    @field_validator("budget")
    @classmethod
    def _validate_budget(cls, value: Decimal | None) -> Decimal | None:
        if value is not None:
            inr_to_paise(value)
        return value


class EvalTokenResponse(BaseModel):
    token: str


class ProfileResponse(BaseModel):
    user_id: uuid.UUID
    diet: DietType
    restricted_allergens: list[str]
    unverified_allergens: list[str] = Field(default_factory=list)
    default_budget_paise: int | None
    city: str
    version: int
    profile_completed: bool
    updated_at: datetime


class ResolveUnverifiedAllergensRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allergens: list[str] | None = Field(default=None, max_length=20)
    confirm_clear: bool = False


class ProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: DietType
    restricted_allergens: list[str] = Field(default_factory=list, max_length=20)
    default_budget_paise: int | None = Field(default=None, ge=0, le=100_000_000)
    city: str = Field(min_length=2, max_length=64)

    @field_validator("restricted_allergens")
    @classmethod
    def _validate_allergens(cls, values: list[str]) -> list[str]:
        return normalize_allergens(values)

    @field_validator("city")
    @classmethod
    def _validate_city(cls, value: str) -> str:
        return normalize_city(value)


class MeResponse(BaseModel):
    user_id: uuid.UUID
    account_type: AccountType
    account_status: AccountStatus
    role: UserRole
    credential_type: CredentialType
    scopes: list[str]
    profile_completed: bool
    profile: ProfileResponse | None


class AddressCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=64)
    address_line_1: str = Field(min_length=3, max_length=255)
    address_line_2: str | None = Field(default=None, max_length=255)
    landmark: str | None = Field(default=None, max_length=128)
    city: str = Field(min_length=2, max_length=64)
    postal_code: str | None = Field(default=None, max_length=16)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    is_default: bool = False

    @field_validator("city")
    @classmethod
    def _validate_city(cls, value: str) -> str:
        return normalize_city(value)


class AddressUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, min_length=1, max_length=64)
    address_line_1: str | None = Field(default=None, min_length=3, max_length=255)
    address_line_2: str | None = Field(default=None, max_length=255)
    landmark: str | None = Field(default=None, max_length=128)
    city: str | None = Field(default=None, min_length=2, max_length=64)
    postal_code: str | None = Field(default=None, max_length=16)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    is_default: bool | None = None

    @field_validator("city")
    @classmethod
    def _validate_city(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_city(value)


class AddressResponse(BaseModel):
    id: uuid.UUID
    label: str
    address_line_1: str
    address_line_2: str | None
    landmark: str | None
    city: str
    postal_code: str | None
    latitude: float
    longitude: float
    is_default: bool
    created_at: datetime
    updated_at: datetime


class McpTokenCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, min_length=1, max_length=100)
    scopes: list[str] | None = Field(default=None, max_length=20)

    @field_validator("scopes")
    @classmethod
    def _validate_scopes(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        allowed = set(COMMERCE_CUSTOMER_SCOPES)
        cleaned: list[str] = []
        for s in values:
            if s not in allowed:
                raise ValueError(f"Unsupported MCP scope: {s!r}")
            if s not in cleaned:
                cleaned.append(s)
        if not cleaned:
            raise ValueError("At least one valid scope is required.")
        return cleaned


class McpTokenCreateResponse(BaseModel):
    id: uuid.UUID
    label: str | None
    scopes: list[str]
    expires_at: datetime
    created_at: datetime
    token: str


class McpTokenMetadataResponse(BaseModel):
    id: uuid.UUID
    label: str | None
    token_type: str
    scopes: list[str]
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime
