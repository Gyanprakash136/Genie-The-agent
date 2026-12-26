# High-Value Approval Architecture

## Strict Threshold
- Condition: `total_paise > 200_000` (strictly above INR 2,000.00).
- `199999` paise and `200000` paise use standard single-stage confirmation.
- `200001` paise triggers additional approval.

## Hybrid Paths
| Component | Native Genie Web | External MCP Client |
| :--- | :--- | :--- |
| Preview | `POST /api/checkout/preview` | `preview_order` service |
| First Approval | Customer confirms in UI -> `POST /api/checkout/place` | Assistant obtains approval -> `place_order` |
| Challenge Issued | `AuthorizationChallenge` + `Notification` (`/checkout/approvals/{id}`) | `SECOND_APPROVAL_REQUIRED` with `challenge_id` & `second_confirmation_id` |
| Second Approval | `GET /api/checkout/approvals/{id}` (read-only) -> `POST .../approve` or `.../decline` (registered web JWT required) | Assistant asks customer again -> `place_order(second_confirmation_id)` |
| Final Placement | Atomic PostgreSQL transaction | Same atomic PostgreSQL transaction |

## Consent & Security Boundaries
- `GET /api/checkout/approvals/{challenge_id}` never approves or mutates state.
- Native approval endpoints require `require_registered_customer` (`supabase_jwt`), blocking evaluation/MCP bearer tokens from impersonating web users.
- Retrying first-stage `place_order` on a `second_approval_required` confirmation never creates an order and never re-issues or leaks `second_confirmation_id`.
- External MCP tool calls alone cannot independently prove a human clicked "yes" outside the assistant; this boundary is documented without evaluator bypasses.
