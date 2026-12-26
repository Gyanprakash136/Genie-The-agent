# Twiggy Genie — Search Architecture

## 1. Execution Pipeline
1. **Profile & Constraint Resolution (`policy/constraints.py`):** Loads the authenticated user's profile once, unions `restricted_allergens`, intersects `diet` (never loosening profile diet), and applies strictest explicit price/ETA bounds.
2. **Delivery Location Resolution (`search/eta.py`):** Resolves coordinates via 4-tier priority: (1) explicit `address_id`, (2) user's default address, (3) explicit `(lat, lng)` in request, (4) `city_centroids.json` fallback (`is_approximate=True`).
3. **SQL Candidate Retrieval (`search/repository.py`):** Joins `dishes` and `restaurants` in `twiggy`, applying city, `is_open`, `is_available`, dietary category, PostgreSQL `NOT (allergens && ...)` + `IS NOT NULL`, price (`<` / `<=`), and rating filters. Excludes `raw_description`.
4. **Haversine & ETA Filtering:** Computes straight-line distance **once per distinct restaurant**, then evaluates `estimate_eta` and `evaluate_dish_eligibility` (defense-in-depth).
5. **Multi-Objective Ranking & Top-K:** Scores eligible candidates, sorts deterministically with `(restaurant_id, dish_id)` tie-breaking, and returns bounded results with grounded reasons.

## 2. Empty Results & Ambiguity
Zero-result responses return structured `no_match_reason` (`no_matching_restaurant`, `no_matching_dish`, `restaurant_closed`, `dietary_excluded`, `allergen_excluded`, `price_excluded`, `eta_excluded`, `ambiguous_match`) without relaxing hard safety constraints.
