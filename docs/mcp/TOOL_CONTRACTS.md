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

## Complete generated schemas

The frontend developer portal renders full input/output JSON Schemas from the backend Pydantic v2 models in `app/mcp/schemas.py`. Regenerate its source-controlled reference after schema changes:

```bash
uv run --project apps/backend python scripts/generate_mcp_tool_docs.py
```

Typed tools use the outer MCP argument envelope `{ "params": { ... } }`; `view_cart` takes `{}`, and `preview_order` permits omitted params. The generated reference displays both each inner params model and the complete nested input envelope. Always check `tools/list` on the target server for the live contract.

Search supports the optional, backwards-compatible `quantity` (`1–50`, default `1`) and `sort_by` values `recommended`, `price_asc`, `rating_desc`, or `eta_asc`; default result limit is three. `max_price_inr` bounds the total amount for the requested quantity and `price_comparison` distinguishes strict `lt` from inclusive `lte`.

Tool failures use MCP `isError=true` with JSON content containing `error.code`, `error.message`, `error.retryable`, `error.details`, and `request_id`. Unexpected errors are sanitized and do not expose stack traces.
