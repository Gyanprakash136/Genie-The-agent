# Twiggy Genie — Ranking Algorithm

## 1. Weighted Multi-Objective Formula
For each eligible candidate:
- `rating_score = (0.6 * dish_rating + 0.4 * restaurant_rating) / 5.0`
- `price_score = clamp(1.0 - price_paise / (max_ref_price * 1.2), 0, 1)`
- `eta_score = clamp(1.0 - eta_minutes / (max_ref_eta * 1.5), 0, 1)`
- `taste_score = 1.0 - abs(dish_spice - spice_preference) / 5.0` *(active only when `spice_preference` is set)*
- `cuisine_score = 1.0 if exact_match else 0.0` *(active only when `cuisine` is set)*

Default weights: `taste=0.30`, `rating=0.25`, `price=0.20`, `eta=0.15`, `cuisine=0.10`.
Active weights are normalized to sum to `1.0` so absent optional preferences do not distort scores.

## 2. Determinism & Tie-Breaking
Ties are broken deterministically by `(-score, estimated_eta_minutes, price_paise, restaurant_id, dish_id)`.
All recommendation reasons are constructed strictly from verified candidate fields and score components.
