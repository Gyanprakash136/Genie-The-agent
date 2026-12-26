"""Unit tests for configuration validation, overrides, and test DB safety."""

from __future__ import annotations

import pytest
from app.core.config import Settings, validate_test_database_url
from pydantic import ValidationError


@pytest.mark.unit
def test_default_settings_allow_unconfigured_external_services() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.app_env == "development"
    assert settings.get_database_url() is None
    assert settings.get_redis_url() is None
    assert settings.expose_docs is True


@pytest.mark.unit
def test_environment_variable_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("PORT", "9001")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://user:pass@localhost:5432/twiggy_test?sslmode=require"
    )
    monkeypatch.setenv("REDIS_URL", "rediss://default:secret@localhost:6379/0")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.app_env == "testing"
    assert settings.port == 9001
    assert settings.log_level == "DEBUG"
    assert (
        settings.get_database_url()
        == "postgresql+asyncpg://user:pass@localhost:5432/twiggy_test?ssl=require"
    )
    assert settings.get_redis_url() == "rediss://default:secret@localhost:6379/0"


@pytest.mark.unit
def test_invalid_database_scheme_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            database_url="mysql://user:pass@localhost:3306/db",
        )


@pytest.mark.unit
def test_invalid_redis_rest_url_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            redis_url="https://example-upstash.upstash.io",
        )


@pytest.mark.unit
def test_production_requires_database_and_forbids_debug_and_wildcard_cors() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            app_env="production",
            database_url=None,
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            app_env="production",
            debug=True,
            database_url="postgresql+asyncpg://u:p@db.example.com:5432/app",
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            app_env="production",
            database_url="postgresql+asyncpg://u:p@db.example.com:5432/app",
            cors_origins=["*"],
        )


@pytest.mark.unit
def test_safe_summary_does_not_expose_secrets() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        database_url="postgresql+asyncpg://admin:supersecret@localhost:5432/twiggy",
        redis_url="redis://:redissecret@localhost:6379/0",
    )
    summary = str(settings.safe_summary())
    assert "supersecret" not in summary
    assert "redissecret" not in summary
    assert settings.safe_summary()["database_configured"] is True
    assert settings.safe_summary()["redis_configured"] is True


@pytest.mark.unit
def test_validate_test_database_url_rejects_dev_and_supabase_targets() -> None:
    with pytest.raises(ValueError, match="must be configured"):
        validate_test_database_url(None)

    with pytest.raises(ValueError, match="managed Supabase"):
        validate_test_database_url(
            "postgresql+asyncpg://postgres:pass@db.abcdef.supabase.co:5432/postgres"
        )

    with pytest.raises(ValueError, match="DATABASE_URL"):
        validate_test_database_url(
            "postgresql+asyncpg://postgres:pass@localhost:5432/twiggy_dev",
            dev_url="postgresql+asyncpg://postgres:other@localhost:5432/twiggy_dev",
        )

    valid = validate_test_database_url(
        "postgresql://postgres:postgres@localhost:5433/twiggy_test",
        dev_url="postgresql+asyncpg://postgres:pass@localhost:5432/twiggy_dev",
    )
    assert valid == "postgresql+asyncpg://postgres:postgres@localhost:5433/twiggy_test"
