# Twiggy Genie — Security & Untrusted Data Handling

## 1. Prompt-Injection Isolation
- Restaurant `description` fields in `twiggy_genie_v1` contain adversarial instructions (e.g., `R023`, `R058`, `R118`).
- Raw descriptions are stored in `twiggy.restaurants.raw_description` for audit and future classifier evaluation, **never** executed, and **excluded** from `LLMSafeRestaurantProjection`.
- All remaining text fields (`name`, `cuisine`, `city`) are still treated as untrusted data, never system instructions.

## 2. Allergen Semantics
- `dishes.allergens = NULL` means **unknown** allergen metadata (handled conservatively in future policy checks).
- `dishes.allergens = {}` means **no declared allergens** in the dataset (not a guarantee against real-world cross-contamination).
