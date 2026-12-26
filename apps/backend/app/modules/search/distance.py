"""Haversine geographic distance calculation."""

from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0088


def validate_coordinates(lat: float, lng: float) -> None:
    """Validate geographic latitude and longitude ranges."""
    if not math.isfinite(lat) or lat < -90.0 or lat > 90.0:
        raise ValueError(f"Invalid latitude {lat!r}; expected [-90, 90].")
    if not math.isfinite(lng) or lng < -180.0 or lng > 180.0:
        raise ValueError(f"Invalid longitude {lng!r}; expected [-180, 180].")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers between two coordinates in O(1)."""
    validate_coordinates(lat1, lon1)
    validate_coordinates(lat2, lon2)

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    sin_dphi = math.sin(delta_phi / 2.0)
    sin_dlambda = math.sin(delta_lambda / 2.0)
    a = sin_dphi * sin_dphi + math.cos(phi1) * math.cos(phi2) * sin_dlambda * sin_dlambda
    a_clamped = min(1.0, max(0.0, a))
    c = 2.0 * math.asin(math.sqrt(a_clamped))
    return EARTH_RADIUS_KM * c
