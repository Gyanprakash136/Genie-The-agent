"""Centralized, strongly typed application configuration."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnvironment = Literal["development", "testing", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

_CONFIG_PATH = Path(__file__).resolve()
REPO_ROOT = _CONFIG_PATH.parents[4] if len(_CONFIG_PATH.parents) > 4 else _CONFIG_PATH.parents[2]
DEFAULT_ENV_FILE = REPO_ROOT / ".env"

_VALID_PG_SCHEMES = {"postgresql+asyncpg", "postgresql", "postgres"}
_VALID_REDIS_SCHEMES = {"redis", "rediss"}


def _resolve_env_file() -> str | None:
    """Resolve explicit env file path from TWIGGY_ENV_FILE or repository root."""
    explicit = os.environ.get("TWIGGY_ENV_FILE")
    if explicit:
        return explicit
    if DEFAULT_ENV_FILE.is_file():
        return str(DEFAULT_ENV_FILE)
    return None


def _normalize_pg_scheme(url: str) -> str:
    """Ensure PostgreSQL URLs use the asyncpg driver scheme and asyncpg-compatible TLS params."""
    parsed = urlparse(url)
    if parsed.scheme not in _VALID_PG_SCHEMES:
        raise ValueError(
            "Invalid PostgreSQL URL scheme. Expected 'postgresql+asyncpg://' or 'postgresql://'."
        )
    if not parsed.hostname:
        raise ValueError("PostgreSQL URL must include a hostname.")
    if parsed.scheme in {"postgresql", "postgres"}:
        url = url.replace(f"{parsed.scheme}://", "postgresql+asyncpg://", 1)
    if "sslmode=" in url:
        url = url.replace("sslmode=", "ssl=")
    return url


def _validate_redis_url(url: str) -> str:
    """Validate that Redis URLs use redis:// or rediss:// (never HTTP REST URLs)."""
    parsed = urlparse(url)
    if parsed.scheme not in _VALID_REDIS_SCHEMES:
        raise ValueError(
            "Invalid Redis URL scheme. Expected 'redis://' or 'rediss://' "
            "(REST endpoints are not supported by redis.asyncio)."
        )
    if not parsed.hostname:
        raise ValueError("Redis URL must include a hostname.")
    return url


class Settings(BaseSettings):
    """Application settings loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_file=_resolve_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    # Application
    app_name: str = "Twiggy Genie Commerce API"
    app_env: AppEnvironment = "development"
    app_version: str = "0.1.0"
    debug: bool = False
    docs_enabled: bool | None = None

    # Server
    host: str = "0.0.0.0"  # noqa: S104
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: LogLevel = "INFO"

    # PostgreSQL
    database_url: SecretStr | None = None
    migration_database_url: SecretStr | None = None
    test_database_url: SecretStr | None = None
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=2, ge=0, le=50)
    db_pool_timeout: int = Field(default=10, ge=1, le=120)
    db_pool_recycle: int = Field(default=1800, ge=60, le=86400)
    db_use_null_pool: bool = False
    db_statement_cache_size: int | None = Field(default=None, ge=0, le=1000)

    # Redis
    redis_url: SecretStr | None = None
    test_redis_url: SecretStr | None = None
    redis_connect_timeout: float = Field(default=2.0, gt=0.1, le=30.0)
    redis_socket_timeout: float = Field(default=2.0, gt=0.1, le=30.0)

    # Health checks
    health_check_timeout: float = Field(default=3.0, gt=0.1, le=30.0)

    # Supabase Auth
    supabase_url: str | None = None
    supabase_publishable_key: SecretStr | None = None
    supabase_jwt_secret: SecretStr | None = None
    supabase_jwt_audience: str = "authenticated"
    supabase_jwks_cache_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    supabase_jwks_timeout_seconds: float = Field(default=3.0, gt=0.1, le=30.0)

    # Token Lifetimes & Rate Limiting
    eval_token_ttl_hours: int = Field(default=24, ge=1, le=168)
    mcp_token_ttl_days: int = Field(default=7, ge=1, le=90)
    rate_limit_eval_capacity: int = Field(default=30, ge=1, le=1000)
    rate_limit_eval_refill_per_sec: float = Field(default=0.5, gt=0.0, le=100.0)
    rate_limit_mcp_token_capacity: int = Field(default=20, ge=1, le=1000)
    rate_limit_mcp_token_refill_per_sec: float = Field(default=0.2, gt=0.0, le=100.0)
    trusted_proxy_ips: list[str] = Field(default_factory=list)

    # Security / CORS
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    trusted_hosts: list[str] = Field(default_factory=lambda: ["*"])

    # Dataset
    dataset_path: str = "./twiggy_genie_v1"

    # Search, ETA & Ranking
    eta_average_speed_kmh: float = Field(default=25.0, gt=1.0, le=120.0)
    eta_route_multiplier: float = Field(default=1.25, ge=1.0, le=5.0)
    catalogue_cache_ttl_seconds: int = Field(default=300, ge=10, le=3600)
    rank_weight_taste: float = Field(default=0.30, ge=0.0, le=1.0)
    rank_weight_rating: float = Field(default=0.25, ge=0.0, le=1.0)
    rank_weight_price: float = Field(default=0.20, ge=0.0, le=1.0)
    rank_weight_eta: float = Field(default=0.15, ge=0.0, le=1.0)
    rank_weight_cuisine: float = Field(default=0.10, ge=0.0, le=1.0)

    # Checkout & Approval
    checkout_confirmation_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    checkout_challenge_ttl_seconds: int = Field(default=300, ge=30, le=3600)

    # Order Lifecycle Simulator, Outbox Worker & SSE
    order_simulator_enabled: bool = False
    outbox_worker_enabled: bool = False
    sim_placed_to_accepted_seconds: int = Field(default=5, ge=1, le=3600)
    sim_accepted_to_preparing_seconds: int = Field(default=5, ge=1, le=3600)
    sim_preparing_to_out_for_delivery_seconds: int = Field(default=15, ge=1, le=3600)
    sim_out_for_delivery_to_delivered_seconds: int = Field(default=20, ge=1, le=3600)
    simulator_poll_interval_seconds: float = Field(default=1.0, ge=0.05, le=60.0)
    simulator_batch_size: int = Field(default=20, ge=1, le=500)
    outbox_poll_interval_seconds: float = Field(default=0.5, ge=0.05, le=60.0)
    outbox_batch_size: int = Field(default=20, ge=1, le=500)
    outbox_max_attempts: int = Field(default=5, ge=1, le=50)
    outbox_base_retry_seconds: float = Field(default=1.0, ge=0.1, le=60.0)
    outbox_max_retry_seconds: float = Field(default=60.0, ge=1.0, le=3600.0)
    sse_heartbeat_seconds: float = Field(default=15.0, ge=0.2, le=120.0)

    # AI Layer & Genie Agent
    llm_provider: str | None = "groq"
    llm_model: str | None = "openai/gpt-oss-20b"
    llm_failover_enabled: bool = False
    llm_fallback_provider: str | None = "nvidia"
    llm_fallback_model: str | None = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    llm_circuit_breaker_failure_threshold: int = Field(default=2, ge=1, le=20)
    llm_circuit_breaker_cooldown_seconds: float = Field(default=60.0, ge=1.0, le=600.0)
    groq_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    gemini_free_tier_confirmed: bool = False
    nvidia_api_key: SecretStr | None = None
    nvidia_free_tier_confirmed: bool = False
    numes_api_key: SecretStr | None = None
    lume_api_key: SecretStr | None = None
    lume_llm_model: str | None = None
    hf_token: SecretStr | None = None
    xai_api_key: SecretStr | None = None
    llm_request_timeout_seconds: float = Field(default=30.0, gt=1.0, le=120.0)
    llm_max_output_tokens: int = Field(default=512, ge=64, le=4096)
    llm_max_requests_per_turn: int = Field(default=6, ge=1, le=20)
    agent_max_tool_calls_per_turn: int = Field(default=10, ge=1, le=30)
    agent_max_turn_duration_seconds: float = Field(default=90.0, gt=1.0, le=300.0)
    genie_mcp_url: str = "http://localhost:8000/mcp"

    @field_validator(
        "database_url",
        "migration_database_url",
        "test_database_url",
        "redis_url",
        "test_redis_url",
        "supabase_url",
        "supabase_publishable_key",
        "supabase_jwt_secret",
        "llm_provider",
        "llm_model",
        "llm_fallback_provider",
        "llm_fallback_model",
        "groq_api_key",
        "gemini_api_key",
        "nvidia_api_key",
        "numes_api_key",
        "lume_api_key",
        "lume_llm_model",
        "hf_token",
        "xai_api_key",
        mode="before",
    )
    @classmethod
    def _empty_string_to_none(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @model_validator(mode="after")
    def _validate_numes_aliases(self) -> Settings:
        if (
            self.numes_api_key is not None
            and self.lume_api_key is not None
            and self.numes_api_key.get_secret_value() != self.lume_api_key.get_secret_value()
        ):
            raise ValueError("NUMES_API_KEY and LUME_API_KEY conflict.")
        return self

    @property
    def selected_llm_model(self) -> str | None:
        """Use the provider-specific LUME model for Numes when supplied."""
        if (self.llm_provider or "").strip().lower() == "numes":
            return self.lume_llm_model or self.llm_model
        return self.llm_model

    @field_validator("database_url", "migration_database_url", "test_database_url")
    @classmethod
    def _validate_pg_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        normalized = _normalize_pg_scheme(value.get_secret_value().strip())
        return SecretStr(normalized)

    @field_validator("redis_url", "test_redis_url")
    @classmethod
    def _validate_redis_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        validated = _validate_redis_url(value.get_secret_value().strip())
        return SecretStr(validated)

    @field_validator("cors_origins")
    @classmethod
    def _validate_cors_origins(cls, origins: list[str]) -> list[str]:
        cleaned = [origin.strip().rstrip("/") for origin in origins if origin.strip()]
        for origin in cleaned:
            if origin == "*":
                continue
            parsed = urlparse(origin)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError(f"Invalid CORS origin: {origin!r}")
        return cleaned

    @model_validator(mode="after")
    def _validate_environment_constraints(self) -> Settings:
        if self.app_env == "production":
            if self.debug:
                raise ValueError("DEBUG must be false in production.")
            if self.database_url is None:
                raise ValueError("DATABASE_URL is required in production.")
            if "*" in self.cors_origins:
                raise ValueError("Wildcard CORS origins are not allowed in production.")
        return self

    @property
    def expose_docs(self) -> bool:
        """Whether OpenAPI/Swagger docs should be exposed."""
        if self.docs_enabled is not None:
            return self.docs_enabled
        return self.app_env != "production"

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_testing(self) -> bool:
        return self.app_env == "testing"

    def get_database_url(self) -> str | None:
        """Return runtime PostgreSQL URL or None if unconfigured."""
        if self.database_url is None:
            return None
        return self.database_url.get_secret_value()

    def get_migration_database_url(self) -> str | None:
        """Return migration PostgreSQL URL, falling back to runtime URL."""
        if self.migration_database_url is not None:
            return self.migration_database_url.get_secret_value()
        return self.get_database_url()

    def get_redis_url(self) -> str | None:
        """Return runtime Redis URL or None if unconfigured."""
        if self.redis_url is None:
            return None
        return self.redis_url.get_secret_value()

    def safe_summary(self) -> dict[str, object]:
        """Return a non-sensitive configuration summary safe for logs."""
        return {
            "app_name": self.app_name,
            "app_env": self.app_env,
            "app_version": self.app_version,
            "debug": self.debug,
            "database_configured": self.database_url is not None,
            "redis_configured": self.redis_url is not None,
            "cors_origins": self.cors_origins,
        }


def _db_target_key(url: str) -> tuple[str | None, int | None, str]:
    parsed = urlparse(url)
    return (parsed.hostname, parsed.port, parsed.path.lstrip("/"))


def validate_test_database_url(
    test_url: str | None,
    *,
    dev_url: str | None = None,
    migration_url: str | None = None,
) -> str:
    """Validate that an integration test database URL is configured and isolated."""
    if not test_url:
        raise ValueError("TEST_DATABASE_URL must be configured for integration tests.")

    normalized = _normalize_pg_scheme(test_url.strip())
    test_target = _db_target_key(normalized)

    if test_target[0] and test_target[0].endswith(".supabase.co"):
        raise ValueError("TEST_DATABASE_URL must not point to a managed Supabase database.")

    for protected_name, protected_url in (
        ("DATABASE_URL", dev_url),
        ("MIGRATION_DATABASE_URL", migration_url),
    ):
        if protected_url and _db_target_key(protected_url) == test_target:
            raise ValueError(
                f"TEST_DATABASE_URL must not target the same database as {protected_name}."
            )

    return normalized


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
