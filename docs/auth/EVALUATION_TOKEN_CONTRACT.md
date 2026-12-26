# Twiggy Genie — Evaluation Token Contract

## Endpoint
`POST /api/eval/token`

## Request
```json
{
  "diet": "veg",
  "allergens": ["peanut"],
  "city": "Bengaluru",
  "budget": 500
}
```
- `diet`: `veg` | `jain` | `eggetarian` | `nonveg`
- `allergens`: canonical list (`dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`; validated aliases normalized)
- `city`: `Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune`
- `budget`: INR amount (converted via `Decimal` to exact integer paise)

## Response (`201 Created`, `Cache-Control: no-store`)
```json
{
  "token": "twg_eval_..."
}
```

## Behavior
- Atomically creates a fresh isolated `evaluation` user, `user_profiles` row, `eval_bearer` token, and `eval_account_created` audit log.
- Rate-limited by client IP via Redis token bucket (`429 RATE_LIMIT_EXCEEDED` + `Retry-After`).
- Evaluation users pass through the exact same policy engine as registered customers.
