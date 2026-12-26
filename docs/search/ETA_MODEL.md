# Twiggy Genie — Delivery ETA & Haversine Model

## 1. Haversine Distance (`O(1)`)
Uses mean Earth radius `6371.0088 km`, clamps intermediate `a` to `[0.0, 1.0]` for numerical stability, and caches distance per distinct `restaurant_id` within each search request.

## 2. ETA Estimation Formula
```text
estimated_route_km = haversine_distance_km * ETA_ROUTE_MULTIPLIER   (default: 1.25)
estimated_travel_minutes = (estimated_route_km / ETA_AVERAGE_SPEED_KMH) * 60   (default: 25.0 km/h)
delivery_eta_minutes = ceil(prep_time_minutes + estimated_travel_minutes)
```

## 3. Limitations
These are deterministic planning assumptions—not live traffic, road-network routing, or rider dispatch predictions. Results always include `is_eta_approximate` to indicate when city-centroid fallback coordinates were used.
