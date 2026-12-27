# NVIDIA Nemotron provider verification

## Configuration and billing

The optional `nvidia` adapter uses NVIDIA's Chat Completions endpoint at `https://integrate.api.nvidia.com/v1/chat/completions`, pinned to `nvidia/nemotron-3.5-super-vl-120b-a12b`. Configure `NVIDIA_API_KEY`, `LLM_PROVIDER=nvidia` and `LLM_MODEL` to that exact identifier. `NVIDIA_FREE_TIER_CONFIRMED=true` is also required, and should be set only after confirming that the specific account's usage cannot incur charges. The flag records an operator assertion; it does not enforce a server-side spending limit. No automatic provider switching occurs.

NVIDIA describes a free prototype endpoint, while its model page also lists paid serverless pricing. An authenticated `GET /v1/models` returned HTTP 200 and listed the requested model. Discovery did not perform inference or establish free-only billing. Account-specific entitlement, remaining quota, request rate limits and hosted context limit have not been verified. The model card describes a shared input/output context of up to 1M tokens; that is a model maximum and is not proof of this hosted account's actual limit. Sources: [NVIDIA endpoint reference](https://docs.api.nvidia.com/nim/reference/nvidia-nemotron-3_5-super-vl-120b-a12b-infer), [model page and pricing](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b/build), [model card](https://docs.api.nvidia.com/nim/reference/nvidia-nemotron-3_5-super-vl-120b-a12b).

## Results and comparison

| Evidence | Gemini 2.5 Flash | NVIDIA Nemotron |
| --- | --- | --- |
| Previous live evaluation | 21/25 confirmed passed in the existing separately reviewed report | Not run |
| Current matched local scenarios | Seven attempted; five model-dependent scenarios returned provider HTTP 400; two deterministic guards responded without inference | Seven attempted; manual observations below, not a formal pass rate |
| Authenticated completion, streaming, and tool-result exchange | Previously exercised in the application; current model discovery returned HTTP 400 INVALID_ARGUMENT | Live text, streaming, structured arguments, tool result and a second tool call passed |
| 11 MCP schemas | Existing application behavior | All 11 serialize in a mocked request; hosted acceptance unknown |
| Latency, tokens, available quota, actual cost and rate limits | No matched current measurement | Unknown |

Mocked tests verify multiple tool calls, tool-result message serialization, streaming response and usage parsing, rejection of unsupported model identifiers, rate-limit and timeout mapping, and exclusion of `reasoning_content` and NVIDIA tool metadata from normalized output. The shared non-streaming transport has bounded retries; streaming errors are surfaced without retrying an interrupted stream. Live provider reports are `evals/reports/nvidia_capability_20261227.json`, `nvidia_concierge_20261227.json`, `gemini_concierge_20261227.json` and `nvidia_cart_reply_postfix_20261227.json`. The developer confirmed NVIDIA free access; account quota and actual cost were not exposed by these checks.

NVIDIA returned grounded dessert choices, an honest under-₹1 no-match, and a successful select-first/add/change-to-two cart flow. Initially the cart mutation succeeded but the reply was unrelated; after a targeted fix, the fresh rerun reported the verified quantity and ₹184 total. A peanut-and-budget request instead produced an unnecessary restriction clarification, and a group-order follow-up lost context. The sesame and initial clarification responses came from deterministic application guards, not NVIDIA inference. No order was placed, and checkout, tracking and high-value approval were not tested in this comparison. The Gemini HTTP 400 failures prevent a fair provider comparison; do not infer that NVIDIA is superior.

Keep Gemini as the previously verified baseline; there is insufficient evidence to recommend NVIDIA over it. Run harmless capability tests first after confirming the account's free-only billing status, then evaluate both providers against identical isolated profiles, catalogue and fixtures. Do not use real orders or bypass approval. Preserve existing historical evaluation artifacts.

After confirming the account is free-only, set `NVIDIA_FREE_TIER_CONFIRMED=true` in the local environment and run from `apps/backend`:

```sh
PYTHONPATH=. uv run python ../../evals/provider_capability.py --provider nvidia --output ../../evals/reports/nvidia_capability.json
```

Choose a fresh output filename for each run. The capability runner does not exercise the full MCP tool set or establish customer journey success.
