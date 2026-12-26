# Twiggy Genie — Search & Catalogue Performance Report

## 1. Observed `EXPLAIN ANALYZE` (120 Restaurants, 3,000 Dishes)
Query: Bengaluru open restaurants, `veg`, `price_paise < 30000`, `NOT (allergens && {'peanut'})`:
- `Index Scan using ix_dishes_diet_price on dishes d` (`1,045` rows, `0.234 ms`)
- `Nested Loop` -> `Index Scan using ix_restaurants_city_cuisine on restaurants r`
- Total rows returned: `209`, **Planning Time:** `0.076 ms`, **Execution Time:** `2.916 ms`.

## 2. Redis Cache-Aside
- `GET /api/restaurants/{id}/menu` cold lookup: ~`10.94 ms`; warm cache hit (`cache_hit=true`): ~`1.84 ms`.
- Redis unavailability falls back seamlessly to PostgreSQL (`cache_hit=false`).

## 3. Concurrency Smoke Benchmark (`POST /api/search/dishes`, Isolated Local PG + Redis)
- `conc=1` (10 req): 10/10 ok, `p50=7.45 ms`, `p95=24.47 ms`
- `conc=10` (30 req): 30/30 ok, `p50=44.29 ms`, `p95=72.57 ms`
- `conc=25` (50 req): 50/50 ok, `p50=122.93 ms`, `p95=194.61 ms`
- `conc=50` (100 req): 100/100 ok, `p50=218.00 ms`, `p95=289.35 ms`
- 0 failed requests, 0 pool/timeout errors.
