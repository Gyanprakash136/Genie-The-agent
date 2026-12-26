# Twiggy Genie — Dataset Schema & Field Mapping

## 1. Restaurants (`restaurants.json` / `restaurants.csv` -> `twiggy.restaurants`)

| Source Field | Source Type | DB Column | DB Type | Validation / Normalization |
| --- | --- | --- | --- | --- |
| `id` | `str` | `id` | `VARCHAR(32)` PK | `^R\d{3}$`, `R001`–`R120`, preserved verbatim |
| `name` | `str` | `name` | `VARCHAR(200)` | Non-empty, trimmed |
| `city` | `str` | `city` | `VARCHAR(64)` | Official 6 cities (`Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune`) |
| `cuisine` | `str` | `cuisine` | `VARCHAR(128)` | Non-empty, trimmed |
| `description` | `str` | `raw_description` | `TEXT` | Retained as untrusted data; excluded from LLM projections |
| `lat` | `float` | `latitude` | `NUMERIC(9,6)` | `[-90, 90]` |
| `lng` | `float` | `longitude` | `NUMERIC(9,6)` | `[-180, 180]` |
| `rating` | `float` | `rating` | `NUMERIC(3,2)` | `[0, 5]` |
| `open_hours` | `str` | `open_hours` | `VARCHAR(64)` | Non-empty string (e.g. `10:00-23:00`) |
| `is_open` | `bool` | `is_open` | `BOOLEAN` | Preserved verbatim; CSV booleans normalized |
| `price_band` | `int` | `price_band` | `INTEGER` | `[1, 4]` |

## 2. Dishes (`dishes.json` / `dishes.csv` -> `twiggy.dishes`)

| Source Field | Source Type | DB Column | DB Type | Validation / Normalization |
| --- | --- | --- | --- | --- |
| `id` | `str` | `id` | `VARCHAR(32)` PK | `^D\d{4}$`, `D0001`–`D3000`, preserved verbatim |
| `restaurant_id` | `str` | `restaurant_id` | `VARCHAR(32)` FK | Must exist in `restaurants.id` |
| `name` | `str` | `name` | `VARCHAR(200)` | Non-empty, trimmed |
| `veg_type` | `str` | `dietary_category` | `VARCHAR(16)` | `veg` \| `egg` \| `nonveg` |
| `jain_friendly` | `bool` | `is_jain_friendly` | `BOOLEAN` | `jain_friendly=true` requires `veg_type='veg'` |
| `spice_level` | `int` | `spice_level` | `INTEGER` | `[0, 5]` (observed `0` in dataset alongside `1..5`) |
| `allergens` | `list[str]` / `;`-sep | `allergens` | `VARCHAR(32)[]` | Canonical 7 allergens; `NULL` = unknown, `{}` = declared empty |
| `price` | `Decimal` (INR) | `price_paise` | `BIGINT` | `Decimal(price) * 100` integer paise (`>= 0`) |
| `prep_minutes` | `int` | `prep_time_minutes` | `INTEGER` | `[1, 240]` |
| `rating` | `float` | `rating` | `NUMERIC(3,2)` | `[0, 5]` |
