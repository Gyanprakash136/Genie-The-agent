# MCP Security Integration Verification

Verified over real local HTTP (`/mcp`) using `mcp==2.4.1` `streamable_http_client` in `tests/integration/test_phase09_mcp_integration.py`:
- Missing, malformed, invalid, and revoked bearer tokens rejected with `401`.
- Vegetarian user attempting to add a `nonveg` dish rejected (`is_error=True`); `cart_items` count verified `0` in PostgreSQL.
- Closed restaurant dish addition rejected (`is_error=True`); `cart_items` count verified `0`.
- Fabricated `confirmation_id` rejected (`is_error=True`).
- Raw restaurant `description` fields excluded from both `search_restaurants` and `get_menu` outputs.
- High-value (`200001` paise) first `place_order` returns `SECOND_APPROVAL_REQUIRED` with `0` orders created; second `place_order` with `second_confirmation_id` succeeds.
- `ToolExecutionLog` records verified present with no raw bearer token leakage.
