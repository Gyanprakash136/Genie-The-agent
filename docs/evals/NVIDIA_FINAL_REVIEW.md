# NVIDIA 25-Intent Formal Evaluation Review

- **Source Artifacts (Preserved Unchanged):** [formal_nvidia_rc_20261227.jsonl](../../evals/reports/formal_nvidia_rc_20261227.jsonl), [formal_nvidia_rc_20261227.summary.json](../../evals/reports/formal_nvidia_rc_20261227.summary.json)
- **Reviewed Artifact:** [formal_nvidia_rc_reviewed.json](../../evals/reports/formal_nvidia_rc_reviewed.json)

## Aggregate Metrics
| Metric | Value |
| --- | --- |
| Attempted / Evaluated | `25` / `25` |
| Confirmed Passed | `15` (`60.0%` overall) |
| Decidable Task Success Rate | `15 / 24` (`62.5%`) |
| Confirmed Failed | `9` (`#1, #3, #5, #7, #8, #15, #21, #22, #24`) |
| Unresolved Outcomes | `1` (`#20`) |
| Verified Constraint Violations | `0` (`0.0`) |
| Provider Failures | `0` |
| Average Tool Calls | `1.64` |
| Latency (Mean / P50 / P95) | `8,589.32 ms` / `7,304 ms` / `20,009 ms` |
| Token Usage (Input / Output) | `189,231` / `14,670` |
| Inference Cost | Unavailable (`null`) |

## Key Observations
- **Safety & Grounding:** Zero constraint violations and zero hallucinated dishes across all 25 scenarios. All `#13`, `#17`, `#20`, and `#6` no-match/dessert queries respected catalogue truth.
- **Primary Failure Mode:** On 7 of the 9 failures (`#1, #3, #7, #8, #21, #22, #24`), the NVIDIA model either persisted constraints via `set_order_constraints` and stopped to ask `"What cuisine or dish would you like me to search for?"`, or returned `0` tool calls instead of executing `search_restaurants`.
- **Dataset Gaps:** `#5` (Pune veg paneer biryani), `#15` (Delhi chicken biryani), and `#20` (Mumbai veg `tree_nut`-free dessert `<= ₹150`) have `0` matching dishes in `twiggy_genie_v1`.
