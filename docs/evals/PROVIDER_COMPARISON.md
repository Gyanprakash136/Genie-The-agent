# Provider comparison — blocked, 2026-12-26

A controlled comparison has **not been run**. No inference was performed for this report. The model listing request with the locally configured Gemini key returned HTTP 400 `INVALID_ARGUMENT`; this does not establish that any model or free-tier quota is available. `NUMES_API_KEY` was not configured. Although Groq credentials are present, comparing only Groq would not satisfy the common-fixture three-provider comparison, and the account's current free quota was not verified. No provider is recommended as best on performance, safety or cost. Retain the existing Groq default provisionally; this is continuity, not a benchmark-based recommendation.

The [machine-readable status](../../evals/reports/provider_comparison.json) lists 10 planned scenarios and uses null metrics for all unrun measurements. No scenario result, token count, latency, rate-limit count, extraction accuracy or task-success score has been invented. The historical formal evaluation remains unchanged.

## Integration and pricing safeguards

Gemini and Numes are configured through the existing provider protocol using the OpenAI-compatible transport. Manual selection requires `LLM_PROVIDER`, an explicit `LLM_MODEL`, and the corresponding environment-only key. For Gemini, the factory additionally requires `GEMINI_FREE_TIER_CONFIRMED=true`; this is an operator assertion, **not an automated billing guarantee**. Verify the actual project billing tier, model availability and free quota in Google AI Studio before setting it. Gemini's [compatibility documentation](https://ai.google.dev/gemini-api/docs/openai) describes chat, function calling and streaming; its [pricing documentation](https://ai.google.dev/gemini-api/docs/pricing) distinguishes free and paid tiers. Model visibility alone does not establish free usage.

For Numes, the adapter accepts only `deepseek/deepseek-v4.1-flash:free` and sends zero prompt and completion price ceilings, plus `require_parameters` when tools are supplied. [Numes documents](https://numes.ai/docs/routing/provider-routing) these ceilings and tool parameter routing, and its [catalogue](https://numes.ai/models) listed the specified model as free when consulted. This is not evidence that the account can use it or that a live tool call succeeded. The gateway may route requests among same-model endpoints; this is not application-level model failover.

Provider mocks verify request serialization, structured tool calls, streaming fragments, token usage, and opaque Gemini-compatible tool metadata round-tripping. They do not prove real model interoperability. Usage cost is marked unknown rather than inferred from token counts. No provider is switched automatically during a transaction or conversation.

## Next controlled run

After obtaining a Numes key and resolving Gemini's model-list failure, independently verify free-tier eligibility and cost controls for each account. Use isolated PostgreSQL/Redis and fresh evaluation identities. Run the same scenarios, system prompt, tool schemas and profile fixtures against each manually selected provider, with semantic extraction scored separately from policy-enforced responses. Record tool selection, grounding, clarification, multi-turn outcome, latency, usage and rate-limit errors, including invalid suggestions rejected before tool execution. Review all unscored semantic results rather than treating mock or endpoint availability as success. A comparable runner and the requested 8–12 live scenarios have not yet been implemented or executed.

The existing agent correctness P1 remains open: explicit sesame restrictions are not supported by the dataset's canonical allergen set, semantic constraint recognition is incomplete, and conversational grounding has not been validated live. Do not weaken backend policy or treat unsupported sesame metadata as proof of safety.

## Verification in this pass

Backend Ruff lint and formatting, mypy, and consolidated pytest passed: **121 tests**, including isolated PostgreSQL/Redis integration tests. Provider-specific calls in these tests use `httpx.MockTransport`. The frontend was unchanged and was not rerun. The model-list HTTP 400 result is an actual read-only request; it is not a live inference or tool-calling test.

## Live verification update — 2026-12-26

The previous report incorrectly treated the Numes credential as missing: the local dotenv file uses `LUME_API_KEY` and `LUME_LLM_MODEL`. The application now accepts these names. `NUMES_API_KEY` remains supported; if both key variables are nonempty and different, configuration fails without printing either value. For `LLM_PROVIDER=numes`, `LUME_LLM_MODEL` takes precedence over the generic `LLM_MODEL`; other providers continue using `LLM_MODEL`. The Numes endpoint remains `https://api.numes.ai/api/v1/chat/completions`, restricted to `deepseek/deepseek-v4.1-flash:free` and zero prompt/completion routing ceilings. The existing `.env` was not changed.

Authenticated Numes model discovery returned HTTP 200 and listed the requested free model with `tools` among its advertised parameters. Live tests under zero-price routing produced:

- A direct non-streaming completion: HTTP 200 and nonempty text ([record](../../evals/reports/numes_direct_completion.json)); token usage and latency were not recorded for that request.
- One successful streamed text completion. The initial non-streaming adapter request received HTTP 429 ([record](../../evals/reports/numes_capability.json)).
- One structured tool call with parseable arguments; its subsequent function-result request received HTTP 429 ([record](../../evals/reports/numes_capability_tool_retry.json)). Additional paced tool attempts also hit 429 ([record](../../evals/reports/numes_capability_tool_paced.json), [record](../../evals/reports/numes_capability_tool_final.json)). Function-result submission and multi-turn tool calling therefore remain unverified. The recorded `rate_limit_behavior: not_tested` means no deliberate synthetic rate-limit test was performed; real HTTP 429 responses were observed and mapped to `LLMRateLimitError`.

Gemini model discovery was tested directly using the process environment key. Both documented API versions returned HTTP 400 with structured reason `API_KEY_INVALID` when using the API-key header. A bearer-header attempt returned HTTP 401. The key had no surrounding whitespace. The adapter's Google OpenAI-compatible endpoint matches [Google's documented endpoint](https://ai.google.dev/gemini-api/docs/openai); no adapter defect was demonstrated. No Gemini inference was attempted, and account free-tier eligibility and model availability remain unverified. Check or replace the process environment key in the local configuration without sharing it.

Because Numes did not pass the full function-result and multi-turn capability gate, the five Genie scenarios were **not run**. No comparable live results exist for Groq, Gemini and Numes, so no best provider is recommended. The historical Groq benchmark is not comparable to these isolated capability probes and was preserved unchanged. The agent correctness P1 remains open.

A comparison runner is now available as `evals/compare_providers.py`. It requires a manually configured local Genie backend, explicit provider/model, `--confirm-isolated-backend` and `--confirm-free-tier`. These flags are operator assertions, not automatic verification of database or billing configuration. The runner creates fresh evaluation identities, never approves checkout, records observed provider/model usage, and leaves unverified semantic scores null. It stops on provider mismatch or quota errors. Do not run it against Supabase or any paid provider account.

Example after the capability gate passes and a disposable backend is running:

```sh
PYTHONPATH=apps/backend uv run --project apps/backend python evals/compare_providers.py \
  --provider numes --model deepseek/deepseek-v4.1-flash:free \
  --base-url http://127.0.0.1:8000 --confirm-isolated-backend --confirm-free-tier \
  --output evals/reports/numes_genie_smoke.json
```

Verification after the alias and runner changes: backend Ruff and formatting, mypy, and **126 consolidated tests passed** using isolated PostgreSQL and Redis. Alias, conflict-redaction and comparison-runner tests are mocked. The runner's `--provider` and `--model` describe the manually configured backend and are checked against observed usage **after** a model response; they do not configure or pre-verify that backend. No live Genie scenarios were executed. Frontend checks were not rerun because the frontend was unchanged.

## Provider checkpoint — 2026-12-26

One additional zero-price Numes tool-capability attempt returned `LLMRateLimitError` before a tool call; see [checkpoint result](../../evals/reports/numes_capability_checkpoint.json). Function-result submission and sequential multi-turn tool use remain unverified. Gemini's previously configured process key returned `API_KEY_INVALID`; a corrected local key has been requested. Groq free-tier billing and quota have not been independently confirmed for this checkpoint, so no paid inference was attempted. No provider comparison or 25-intent rerun was performed. Groq remains the provisional existing default, not a comparative recommendation.

## Acceptance checkpoint — 2026-12-26

No new 25-intent benchmark or live LLM ordering run was performed in this checkpoint. The configured Groq project’s Free-plan status was not independently established, and paid inference was not authorized. The existing six-case GPT-OSS record has no recorded turn failures but is not a validated 6/6 success score: its clarification-labelled case produced recommendations. The historical 25-intent Qwen assessment remains separate and unchanged. Direct, simulated API/MCP acceptance results are recorded in [acceptance_checkpoint.json](../../evals/reports/acceptance_checkpoint.json); they do not establish natural-language task success.

## Fresh GPT-OSS evaluation — user-requested stop

A separate 25-intent Groq `openai/gpt-oss-20b` run completed against an isolated local database after the developer confirmed the Free plan. The raw runner classified all 25 as `completed_requires_review`, with zero recorded provider errors and zero violations in its limited observable checks. It cannot establish semantic success, recommendation-level violation rates, or actual cost. Mean/p50/p95 end-to-end latency: 1,778.2/1,549/2,391 ms; mean tool calls 1.28; input/output tokens 51,529/8,202. Local timings are not directly comparable with the historical managed-database benchmark.

Partial manual review found #1, #4, #13 and #20 failed their tasks; #5 did not reach high-value checkout and is unresolved. The remaining 20 are unreviewed, so overall and decidable success rates remain unknown. The dessert recommendations in #13 and #20 were savory items despite matching catalogue identities and prices. The preserved historical Qwen results were not overwritten. See `evals/reports/formal_gpt_oss_current.jsonl`, `evals/reports/formal_gpt_oss_current.summary.json`, and `evals/reports/formal_gpt_oss_targeted_review.json`.
