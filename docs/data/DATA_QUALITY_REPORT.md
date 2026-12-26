# Twiggy Genie — Data Quality Report (`twiggy_genie_v1`)

Machine-readable report: [twiggy_genie_v1_quality_report.json](file:///Users/gyanprakash09/Developer/Twiggy-genie/data/reports/twiggy_genie_v1_quality_report.json)

## 1. Summary Findings
- **Restaurants:** 120 unique (`R001`–`R120`), 20 per city across Bengaluru, Chennai, Delhi, Hyderabad, Mumbai, and Pune; 111 open, 9 closed; ratings `3.2`–`4.8` (avg `3.96`); price bands `1` (29), `2` (56), `3` (35).
- **Dishes:** 3,000 unique (`D0001`–`D3000`), exactly 25 per restaurant, 0 orphans.
  - **Dietary (`veg_type`):** `veg` = 2,032, `nonveg` = 775, `egg` = 193; `jain_friendly` = 768.
  - **Spice Level:** `0` = 430, `1` = 535, `2` = 648, `3` = 698, `4` = 502, `5` = 187. *(Note: `README.md` states `1..5`, but 430 dishes in the source file have `spice_level=0`; schema allows `0..5` to preserve source data faithfully.)*
  - **Allergens:** `dairy` = 860, `gluten` = 732, `soy` = 375, `peanut` = 372, `tree_nut` = 348, `egg` = 255, `shellfish` = 191; empty `[]` = 875; unknown `NULL` = 0.
  - **Prices (paise):** min `9200` (₹92), median `27700` (₹277), max `70600` (₹706).
  - **Prep Time (minutes):** min `10`, avg `18.55`, max `30`.
- **JSON vs CSV Reconciliation:** 0 mismatches across all 120 restaurants and 3,000 dishes.
- **Evaluation Intents:** 40 intents (`veg`: 22, `nonveg`: 12, `jain`: 6), 0 missing restaurant/dish references.
- **Security Diagnostics:** 3 restaurant descriptions (`R023`, `R058`, `R118`) matched deterministic prompt-injection patterns; all descriptions remain isolated in `raw_description`.
