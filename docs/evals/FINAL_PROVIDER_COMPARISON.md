# Release model comparison · 27 December 2026

Keep the existing NVIDIA Nemotron 3.5 Super VL configuration for release engineering. It has prior live checkout and tracking evidence. This run could not establish a winner. The local effective settings are `LLM_PROVIDER=nvidia` and `LLM_MODEL=nvidia/nemotron-3.5-super-vl-120b-a12b`. The shared environment has duplicate provider and model entries. Pydantic resolved the final entries. Free access confirmation was supplied only to the evaluation processes. The application factory requires `NVIDIA_FREE_TIER_CONFIRMED=true` for an authorized free account.

## Capability checks

Authenticated NVIDIA discovery returned HTTP 200 and listed both candidates. The probes used the NVIDIA Chat Completions endpoint, temperature 0.1, 2,048 output tokens, 45-second request timeout and zero retries. Each candidate had one sequential text, stream and harmless function probe. No provider returned a rate-limit response or usable quota information.

| Model | Text | Stream | Function | Result submission, multi-turn and usage |
| --- | --- | --- | --- | --- |
| Gemini 2.5 Flash | Blocked | Blocked | Blocked | Discovery returned HTTP 400 API_KEY_INVALID |
| minimaxai/minimax-m3.1-flash | 45.190 s timeout | 45.157 s timeout | 45.164 s timeout | Unverified |
| moonshotai/kimi-k3.1-pro | 45.169 s timeout | 45.163 s timeout | 45.166 s timeout | Unverified |

The initial probes used provider reasoning defaults. A separate MiniMax request with all 11 schemas, low reasoning effort and a read-only view_cart instruction timed out after 45.21 s. Kimi used its default reasoning settings. These are request timeouts. The cause and remaining free quota are unknown. [MiniMax model card](https://build.nvidia.com/minimaxai/minimax-m3.1-flash/modelcard)

[MiniMax checks](../../evals/reports/final_minimax_capability.json) · [Kimi checks](../../evals/reports/final_kimi_capability.json) · [MiniMax schema request](../../evals/reports/final_minimax_schema.json)

Seven focused NVIDIA tests passed. Mocked transport tests checked all eleven registered schemas for each approved model, the MiniMax setting, rejection of unapproved models, free access enforcement, reasoning isolation and bounded errors. Hosted schema acceptance remains unverified.

## Screening and formal evaluation

No model cleared the live capability gate. Zero screening cases and zero new formal cases ran. No customer identities, databases or orders were created. Task success, failures, unresolved outcomes, safety violations, relevance, multi-turn completion, latency percentiles, tool counts, tokens and cost are unavailable for both stages.

Resume with the same nine intents (1, 3, 5, 7, 8, 15, 21, 22, 24), intent 2 and the discovery and group journeys in `evals/phase15_2_journeys.py`. Verify provider identity, tool round trips and free quota first. Use separate disposable databases, Redis instances and fresh identities. Review transcripts and authoritative state before selecting candidates for the full 25.

The historical Nemotron review remains 15/25 confirmed, nine failed, one unresolved, with zero reviewed constraint violations. Its mean, p50 and p95 latencies were 8,589.32, 7,304 and 20,009 ms, with 1.64 tools per case and 189,231 input and 14,670 output tokens. Cost was unavailable. [Historical review](NVIDIA_FINAL_REVIEW.md)
