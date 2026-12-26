"""Confirmation credential generation, digest hashing, and snapshot fingerprinting."""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from typing import Any, Final

HIGH_VALUE_THRESHOLD_PAISE: Final[int] = 200_000
CONFIRMATION_PREFIX: Final[str] = "twg_chk_"


def requires_additional_approval(total_paise: int) -> bool:
    """Return True strictly when total_paise > 200000 (INR 2,000.00)."""
    return total_paise > HIGH_VALUE_THRESHOLD_PAISE


def generate_confirmation_secret() -> str:
    """Generate a CSPRNG opaque confirmation credential with 256 bits of entropy."""
    return f"{CONFIRMATION_PREFIX}{secrets.token_urlsafe(32)}"


def hash_confirmation_secret(raw_secret: str) -> str:
    """Compute an irreversible SHA-256 hex digest of a confirmation credential."""
    return hashlib.sha256(raw_secret.encode("utf-8")).hexdigest()


def compute_snapshot_fingerprint(
    *,
    user_id: uuid.UUID,
    cart_id: uuid.UUID,
    cart_version: int,
    restaurant_id: str,
    profile_version: int,
    constraint_version: int,
    items: list[dict[str, Any]],
    total_paise: int,
    currency: str,
    delivery_location: dict[str, Any],
    effective_restrictions: dict[str, Any],
) -> str:
    """Compute a deterministic SHA-256 fingerprint binding all checkout-relevant state."""
    sorted_items = sorted(
        [
            {
                "dish_id": str(item["dish_id"]),
                "quantity": int(item["quantity"]),
                "unit_price_paise": int(item["unit_price_paise"]),
                "line_total_paise": int(item["line_total_paise"]),
            }
            for item in items
        ],
        key=lambda x: str(x["dish_id"]),
    )
    canonical_payload = {
        "user_id": str(user_id),
        "cart_id": str(cart_id),
        "cart_version": int(cart_version),
        "restaurant_id": restaurant_id,
        "profile_version": int(profile_version),
        "constraint_version": int(constraint_version),
        "items": sorted_items,
        "total_paise": int(total_paise),
        "currency": currency,
        "delivery_location": {
            "city": delivery_location.get("city"),
            "latitude": delivery_location.get("latitude"),
            "longitude": delivery_location.get("longitude"),
            "source": delivery_location.get("source"),
            "address_id": str(delivery_location["address_id"])
            if delivery_location.get("address_id")
            else None,
        },
        "effective_restrictions": {
            "effective_diet": effective_restrictions.get("effective_diet"),
            "restricted_allergens": sorted(effective_restrictions.get("restricted_allergens", [])),
            "max_price_paise": effective_restrictions.get("max_price_paise"),
            "price_comparison": effective_restrictions.get("price_comparison"),
            "max_eta_minutes": effective_restrictions.get("max_eta_minutes"),
            "mandatory_restaurant_id": effective_restrictions.get("mandatory_restaurant_id"),
        },
    }
    serialized = json.dumps(canonical_payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()
