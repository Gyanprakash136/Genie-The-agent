"""Opaque high-entropy MCP bearer token generation, hashing, and lookup."""

from __future__ import annotations

import hashlib
import secrets
from typing import Final

from app.infrastructure.database.enums import TokenType

MCP_TOKEN_PREFIX: Final[str] = "twg_mcp_"  # noqa: S105
EVAL_TOKEN_PREFIX: Final[str] = "twg_eval_"  # noqa: S105


def generate_opaque_token(token_type: TokenType) -> str:
    """Generate a CSPRNG opaque bearer token with at least 256 bits of entropy."""
    prefix = EVAL_TOKEN_PREFIX if token_type == TokenType.EVAL_BEARER else MCP_TOKEN_PREFIX
    return f"{prefix}{secrets.token_urlsafe(32)}"


def hash_token(raw_token: str) -> str:
    """Compute an irreversible SHA-256 hex digest of a high-entropy opaque token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def is_opaque_twiggy_token(raw_token: str) -> bool:
    """Check whether a bearer token carries a recognized Twiggy opaque token prefix."""
    return raw_token.startswith(MCP_TOKEN_PREFIX) or raw_token.startswith(EVAL_TOKEN_PREFIX)
