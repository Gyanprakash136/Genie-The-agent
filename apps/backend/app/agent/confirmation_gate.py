"""Deterministic checkout confirmation gate, secret store, and payload sanitizer."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from app.agent.schemas import StoredConfirmationSecret

_SENSITIVE_KEYS = frozenset(
    {
        "confirmation_id",
        "second_confirmation_id",
        "token",
        "access_token",
        "authorization",
        "secret",
    }
)

_APPROVAL_EXACT = frozenset(
    {
        "yes",
        "y",
        "confirm",
        "confirmed",
        "yes confirm",
        "yes please",
        "yes place the order",
        "place the order",
        "place order",
        "go ahead",
        "approve",
        "approved",
        "ok",
        "okay",
        "ok confirm",
        "proceed",
    }
)

_DECLINE_EXACT = frozenset(
    {
        "no",
        "n",
        "cancel",
        "no cancel",
        "decline",
        "no thanks",
        "dont place",
        "do not place",
        "stop",
        "abort",
    }
)

_MODIFICATION_HINTS = re.compile(
    r"\b(but|add|remove|change|update|swap|instead|except|more|less|edit|without)\b",
    re.IGNORECASE,
)


def _normalize_utterance(text: str) -> str:
    cleaned = re.sub(r"[^\w\s]", "", text.strip().lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def is_unambiguous_approval(text: str) -> bool:
    """Return True only for explicit, unmodified checkout approval phrases."""
    if _MODIFICATION_HINTS.search(text):
        return False
    return _normalize_utterance(text) in _APPROVAL_EXACT


def is_unambiguous_decline(text: str) -> bool:
    """Return True for explicit checkout decline phrases."""
    if _MODIFICATION_HINTS.search(text):
        return False
    return _normalize_utterance(text) in _DECLINE_EXACT


def has_checkout_modification(text: str) -> bool:
    """Detect explicit modification language that conflicts with immediate approval."""
    return bool(_MODIFICATION_HINTS.search(text))


def sanitize_for_llm_and_logs(data: dict[str, Any]) -> dict[str, Any]:
    """Strip raw confirmation credentials and tokens before forwarding to LLM or SSE."""
    sanitized: dict[str, Any] = {}
    for key, value in data.items():
        if key.lower() in _SENSITIVE_KEYS:
            if value is not None:
                sanitized[f"{key}_redacted"] = True
            continue
        if isinstance(value, dict):
            sanitized[key] = sanitize_for_llm_and_logs(value)
        elif isinstance(value, list):
            sanitized[key] = [
                sanitize_for_llm_and_logs(item) if isinstance(item, dict) else item
                for item in value
            ]
        else:
            sanitized[key] = value
    return sanitized


class ConfirmationSecretStore:
    """Protected in-memory server store for raw confirmation credentials (never in DB/LLM)."""

    def __init__(self) -> None:
        self._store: dict[tuple[uuid.UUID, uuid.UUID], StoredConfirmationSecret] = {}

    def put(self, entry: StoredConfirmationSecret) -> None:
        self._store[(entry.user_id, entry.conversation_id)] = entry

    def get(
        self,
        *,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> StoredConfirmationSecret | None:
        entry = self._store.get((user_id, conversation_id))
        if entry is None:
            return None
        if entry.expires_at <= datetime.now(UTC):
            self._store.pop((user_id, conversation_id), None)
            return None
        return entry

    def clear(self, *, user_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
        self._store.pop((user_id, conversation_id), None)
