"""MCP tool argument normalization, loop detection, and execution wrapper."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from app.agent.confirmation_gate import ConfirmationSecretStore, sanitize_for_llm_and_logs
from app.agent.schemas import StoredConfirmationSecret
from app.agent.tool_registry import AgentState, is_tool_permitted
from app.infrastructure.mcp.client import GenieMCPClient, MCPCallOutcome


def normalize_mcp_arguments(tool_name: str, raw_args: dict[str, Any]) -> dict[str, Any]:
    """Ensure arguments match the MCP tool's expected wrapper ('params' vs no-arg)."""
    if tool_name == "view_cart":
        return {}
    if tool_name == "preview_order":
        if not raw_args:
            return {}
        return raw_args if "params" in raw_args else {"params": raw_args}
    return raw_args if "params" in raw_args else {"params": raw_args}


class AgentToolExecutor:
    """Executes validated MCP tool calls with loop detection and secret extraction."""

    def __init__(
        self,
        *,
        mcp_client: GenieMCPClient,
        secret_store: ConfirmationSecretStore,
    ) -> None:
        self._mcp_client = mcp_client
        self._secret_store = secret_store

    async def execute(
        self,
        *,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        bearer_token: str,
        agent_state: AgentState,
        tool_name: str,
        arguments: dict[str, Any],
        seen_failures: set[str],
    ) -> tuple[MCPCallOutcome, dict[str, Any]]:
        if not is_tool_permitted(tool_name, agent_state):
            outcome = MCPCallOutcome(
                tool_name=tool_name,
                is_error=True,
                data={
                    "error": {
                        "code": "TOOL_NOT_PERMITTED",
                        "message": "Tool not allowed in current state.",
                    }
                },
                error_code="TOOL_NOT_PERMITTED",
                error_message=f"Tool '{tool_name}' is not permitted in state {agent_state.value}.",
            )
            return outcome, outcome.data

        if tool_name == "place_order":
            outcome = MCPCallOutcome(
                tool_name=tool_name,
                is_error=True,
                data={
                    "error": {
                        "code": "CONFIRMATION_GATE_BLOCKED",
                        "message": (
                            "Explicit customer approval is required before placing an order."
                        ),
                    }
                },
                error_code="CONFIRMATION_GATE_BLOCKED",
                error_message="Explicit customer approval is required before placing an order.",
            )
            return outcome, outcome.data

        normalized_args = normalize_mcp_arguments(tool_name, arguments)
        call_signature = f"{tool_name}:{json.dumps(normalized_args, sort_keys=True, default=str)}"
        if call_signature in seen_failures:
            outcome = MCPCallOutcome(
                tool_name=tool_name,
                is_error=True,
                data={
                    "error": {
                        "code": "REPEATED_TOOL_FAILURE",
                        "message": "Repeated identical failing tool call blocked.",
                    }
                },
                error_code="REPEATED_TOOL_FAILURE",
                error_message="Repeated identical failing tool call blocked.",
            )
            return outcome, outcome.data

        outcome = await self._mcp_client.call_tool(
            bearer_token=bearer_token,
            tool_name=tool_name,
            arguments=normalized_args,
        )
        if outcome.is_error:
            seen_failures.add(call_signature)
            return outcome, sanitize_for_llm_and_logs(outcome.data)

        # Extract sensitive confirmation secret if preview_order succeeded
        if tool_name == "preview_order" and outcome.data.get("confirmation_id"):
            raw_exp = outcome.data.get("confirmation_expires_at")
            expires_at = (
                datetime.fromisoformat(str(raw_exp))
                if raw_exp
                else datetime.now(UTC) + timedelta(minutes=5)
            )
            self._secret_store.put(
                StoredConfirmationSecret(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    confirmation_id=str(outcome.data["confirmation_id"]),
                    second_confirmation_id=None,
                    challenge_id=None,
                    cart_version=outcome.data.get("cart_version"),
                    total_paise=int(outcome.data.get("total_paise", 0)),
                    requires_additional_approval=bool(
                        outcome.data.get("requires_additional_approval", False)
                    ),
                    expires_at=expires_at,
                )
            )

        # Any cart mutation invalidates stored confirmation secret
        if tool_name in (
            "add_to_cart",
            "update_cart_item",
            "remove_from_cart",
            "set_order_constraints",
        ):
            self._secret_store.clear(user_id=user_id, conversation_id=conversation_id)

        return outcome, sanitize_for_llm_and_logs(outcome.data)
