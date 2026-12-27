"""Delivery location resolution and deterministic ETA estimation."""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from app.core.config import REPO_ROOT
from app.core.exceptions import ResourceNotFoundError, ValidationError
from app.modules.identity.models import Address, UserProfile
from app.modules.identity.schemas import AuthPrincipal, normalize_city
from app.modules.search.distance import validate_coordinates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

LocationSourceType = Literal[
    "explicit_address",
    "default_address",
    "request_coordinates",
    "city_centroid_fallback",
]


@dataclass(frozen=True, slots=True)
class ResolvedLocation:
    city: str
    latitude: float
    longitude: float
    source: LocationSourceType
    is_approximate: bool
    address_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class EtaEstimate:
    straight_line_distance_km: float
    estimated_route_km: float
    prep_time_minutes: int
    estimated_travel_minutes: float
    delivery_eta_minutes: int
    is_approximate: bool


@lru_cache(maxsize=1)
def load_city_centroids() -> dict[str, tuple[float, float]]:
    """Load deterministic city fallback coordinates from data/processed/city_centroids.json."""
    centroids_path = REPO_ROOT / "data" / "processed" / "city_centroids.json"
    if not centroids_path.is_file():
        centroids_path = Path(__file__).resolve().with_name("city_centroids.json")
    if not centroids_path.is_file():
        raise RuntimeError(f"City centroids artifact missing: {centroids_path}")
    raw = json.loads(centroids_path.read_text(encoding="utf-8"))
    return {
        city: (float(entry["latitude"]), float(entry["longitude"])) for city, entry in raw.items()
    }


async def resolve_delivery_location(
    *,
    session: AsyncSession,
    principal: AuthPrincipal,
    profile: UserProfile | None,
    requested_city: str | None = None,
    address_id: uuid.UUID | None = None,
    request_lat: float | None = None,
    request_lng: float | None = None,
) -> ResolvedLocation:
    """Resolve delivery coordinates using the 4-tier priority hierarchy."""
    # Priority 1: Explicit validated address owned by the authenticated user
    if address_id is not None:
        stmt = select(Address).where(
            Address.id == address_id,
            Address.user_id == principal.user_id,
        )
        addr = (await session.execute(stmt)).scalar_one_or_none()
        if addr is None:
            raise ResourceNotFoundError("Delivery address not found.")
        return ResolvedLocation(
            city=addr.city,
            latitude=float(addr.latitude),
            longitude=float(addr.longitude),
            source="explicit_address",
            is_approximate=False,
            address_id=addr.id,
        )

    # Priority 2: Customer's default validated address (if city matches or unspecified)
    if request_lat is None and request_lng is None:
        default_stmt = select(Address).where(
            Address.user_id == principal.user_id,
            Address.is_default.is_(True),
        )
        default_addr = (await session.execute(default_stmt)).scalar_one_or_none()
        if default_addr is not None:
            target_city = normalize_city(requested_city) if requested_city else None
            if target_city is None or default_addr.city == target_city:
                return ResolvedLocation(
                    city=default_addr.city,
                    latitude=float(default_addr.latitude),
                    longitude=float(default_addr.longitude),
                    source="default_address",
                    is_approximate=False,
                    address_id=default_addr.id,
                )

    # Resolve target city from request -> profile
    raw_city = requested_city or (profile.city if profile is not None else None)
    if not raw_city:
        raise ValidationError("A city or delivery address is required for search.")
    try:
        city = normalize_city(raw_city)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    # Priority 3: Validated coordinates supplied in the search request
    if request_lat is not None and request_lng is not None:
        validate_coordinates(request_lat, request_lng)
        return ResolvedLocation(
            city=city,
            latitude=request_lat,
            longitude=request_lng,
            source="request_coordinates",
            is_approximate=False,
        )
    if request_lat is not None or request_lng is not None:
        raise ValidationError("Both latitude and longitude must be supplied together.")

    # Priority 4: Representative city fallback coordinates
    centroids = load_city_centroids()
    coords = centroids.get(city)
    if coords is None:
        raise ValidationError(f"No fallback coordinates available for city {city!r}.")
    return ResolvedLocation(
        city=city,
        latitude=coords[0],
        longitude=coords[1],
        source="city_centroid_fallback",
        is_approximate=True,
    )


def estimate_eta(
    *,
    straight_line_distance_km: float,
    prep_time_minutes: int,
    average_speed_kmh: float,
    route_multiplier: float,
    is_approximate: bool,
) -> EtaEstimate:
    """Compute deterministic delivery ETA = ceil(prep_time + route_distance / speed * 60)."""
    estimated_route_km = straight_line_distance_km * route_multiplier
    estimated_travel_minutes = (estimated_route_km / average_speed_kmh) * 60.0
    delivery_eta_minutes = math.ceil(prep_time_minutes + estimated_travel_minutes)
    return EtaEstimate(
        straight_line_distance_km=round(straight_line_distance_km, 3),
        estimated_route_km=round(estimated_route_km, 3),
        prep_time_minutes=prep_time_minutes,
        estimated_travel_minutes=round(estimated_travel_minutes, 2),
        delivery_eta_minutes=delivery_eta_minutes,
        is_approximate=is_approximate,
    )
