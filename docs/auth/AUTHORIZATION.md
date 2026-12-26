# Twiggy Genie — Authorization & Ownership Design

## 1. Roles
- `CUSTOMER`: Standard registered or evaluation customer. Evaluation users are DB-constrained to `CUSTOMER` only (`eval_user_customer_only`).
- `RESTAURANT_OPERATOR`: Scoped via `twiggy.restaurant_memberships` (`require_restaurant_membership`).
- `DELIVERY_PARTNER`: Future logistics role.
- `ADMIN`: Internal administrative role (never assignable via public or self-service endpoints).

## 2. Scopes
- **Commerce Customer Scopes (`COMMERCE_CUSTOMER_SCOPES`):** `catalogue:read`, `cart:read`, `cart:write`, `order:preview`, `order:place`, `order:read`, `order:cancel`.
- **Web Customer Extra Scopes:** `profile:read`, `profile:write`, `token:manage`.
- Evaluation tokens receive only `COMMERCE_CUSTOMER_SCOPES` and are blocked from `PATCH /api/me/profile` and `/api/auth/mcp-tokens`.

## 3. Resource Ownership
- All customer-owned queries filter directly by `(resource_id, principal.user_id)` in SQL (`get_address_for_user`, `get_token_for_user`), returning non-disclosing `404` when absent or owned by another user.
- `require_resource_owner` provides defense-in-depth at the service layer.
