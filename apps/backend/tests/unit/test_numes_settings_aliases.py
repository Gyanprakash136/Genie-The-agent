"""Numes configuration aliases never expose credential values."""

import httpx
import pytest
from app.core.config import Settings
from app.infrastructure.llm.compatible_provider import NUMES_FREE_MODEL
from app.infrastructure.llm.factory import create_llm_provider
from pydantic import ValidationError


@pytest.mark.asyncio
async def test_lume_environment_supplies_numes_key_and_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("NUMES_API_KEY", raising=False)
    monkeypatch.setenv("LUME_API_KEY", "test-lume-key")
    monkeypatch.setenv("LUME_LLM_MODEL", NUMES_FREE_MODEL)
    settings = Settings(_env_file=None, llm_provider="numes", llm_model="unrelated-groq-model")
    assert settings.selected_llm_model == NUMES_FREE_MODEL
    async with httpx.AsyncClient() as client:
        provider = create_llm_provider(settings, http_client=client)
    assert provider.provider_name == "numes"


def test_alias_conflicts_rejected_without_exposing_secret() -> None:
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None, numes_api_key="first-secret", lume_api_key="second-secret")
    assert "conflict" in str(exc.value)
    assert "first-secret" not in str(exc.value)
    assert "second-secret" not in str(exc.value)


def test_canonical_numes_key_and_non_numes_model_remain_compatible() -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="groq",
        llm_model="groq-model",
        lume_llm_model=NUMES_FREE_MODEL,
        numes_api_key="same",
        lume_api_key="same",
    )
    assert settings.selected_llm_model == "groq-model"
