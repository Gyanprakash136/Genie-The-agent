# Inference Usage & Cost Accounting

- Every LLM call records an `InferenceUsage` row (`app/modules/conversations/models.py`) with `model_provider`, `model_identifier`, `input_tokens`, `output_tokens`, `duration_ms`, and `cost_paise_exact` (`None` when free-tier / unknown; never fabricated).
- Deterministic confirmation/decline turns skip LLM inference completely (`0` inference calls, `0` tokens).
