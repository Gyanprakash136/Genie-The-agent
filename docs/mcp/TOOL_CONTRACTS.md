# MCP Tool Contracts

All 11 tools are exposed on `/mcp` with typed Pydantic v2 input/output schemas and `structured_output=True`:

| Tool Name | Required Scope | Annotations | Backend Service |
| :--- | :--- | :--- | :--- |
| `search_restaurants` | `catalogue:read` | `read_only_hint=True` | `SearchService.search_dishes` |
| `get_menu` | `catalogue:read` | `read_only_hint=True` | `CatalogueService.get_menu` |
| `set_order_constraints` | `cart:write` | `read_only_hint=False` | `CartService.set_order_constraints` |
| `add_to_cart` | `cart:write` | `read_only_hint=False` | `CartService.add_to_cart` |
| `view_cart` | `cart:read` | `read_only_hint=True` | `CartService.view_cart` |
| `update_cart_item` | `cart:write` | `read_only_hint=False` | `CartService.update_cart_item` |
| `remove_from_cart` | `cart:write` | `destructive_hint=True` | `CartService.remove_from_cart` |
| `preview_order` | `order:preview` | `read_only_hint=False` | `CheckoutService.preview_order` |
| `place_order` | `order:place` | `read_only_hint=False` | `CheckoutService.place_order` |
| `track_order` | `order:read` | `read_only_hint=True` | `OrderService.track_order` |
| `cancel_order` | `order:cancel` | `destructive_hint=True` | `OrderService.cancel_order` |

- **Monetary Units:** Inputs (`max_price_inr`, `max_budget_inr`) accept INR and convert to exact integer paise via `inr_to_paise`. Outputs report `price_paise` / `total_paise` (and `price_inr` where helpful).
- **High-Value Orders (`total_paise > 200000`):** `place_order` returns `status="SECOND_APPROVAL_REQUIRED"` with `second_confirmation_id`, `challenge_id`, and `approval_review_url` on the first submission; the client must obtain explicit re-confirmation and call `place_order` with `second_confirmation_id`.
