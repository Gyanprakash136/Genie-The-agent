"""Bounded Genie agent orchestrator combining LLM tool calling with deterministic gates."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError as PydanticValidationError

from app.agent.confirmation_gate import (
    ConfirmationSecretStore,
    has_checkout_modification,
    is_unambiguous_approval,
    is_unambiguous_decline,
    sanitize_for_llm_and_logs,
)
from app.agent.constraint_guard import (
    extract_explicit_constraints,
    needs_initial_food_clarification,
)
from app.agent.context_builder import build_llm_messages
from app.agent.responses import (
    render_recommendations_response,
    render_tool_response,
    sanitize_ungrounded_prose,
)
from app.agent.schemas import AgentStreamEvent, StoredConfirmationSecret
from app.agent.tool_executor import AgentToolExecutor
from app.agent.tool_registry import AgentState, MCPToolRegistry
from app.core.config import Settings
from app.infrastructure.llm.base import LLMProvider
from app.infrastructure.llm.schemas import LLMMessage, LLMOptions
from app.infrastructure.mcp.client import GenieMCPClient
from app.mcp.schemas import SearchRestaurantsOutput
from app.modules.conversations.models import Conversation, ConversationMessage, InferenceUsage
from app.modules.identity.models import UserProfile
from app.modules.identity.schemas import AuthPrincipal
from app.modules.search.taxonomy import extract_requested_category_from_text


class AgentOrchestrator:
    """Executes one bounded conversational turn and yields sanitized AgentStreamEvents."""

    def __init__(
        self,
        *,
        settings: Settings,
        llm_provider: LLMProvider | None,
        mcp_client: GenieMCPClient,
        tool_registry: MCPToolRegistry,
        secret_store: ConfirmationSecretStore,
    ) -> None:
        self._settings = settings
        self._llm = llm_provider
        self._mcp_client = mcp_client
        self._registry = tool_registry
        self._secret_store = secret_store
        self._executor = AgentToolExecutor(mcp_client=mcp_client, secret_store=secret_store)

    async def run_turn(
        self,
        *,
        principal: AuthPrincipal,
        conversation: Conversation,
        profile: UserProfile | None,
        history: list[ConversationMessage],
        user_text: str,
        explicit_confirm: bool,
        explicit_decline: bool,
        mcp_bearer_token: str,
        usage_sink: list[InferenceUsage],
        native_approval_granted: bool = False,
        cart_summary: dict[str, Any] | None = None,
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        """Yield (event_type, payload) tuples; final state & text are emitted at turn end."""
        turn_id = uuid.uuid4()
        seq = 0

        def _ev(event_type: str, payload: dict[str, Any]) -> AgentStreamEvent:
            nonlocal seq
            seq += 1
            return AgentStreamEvent(
                event_id=str(uuid.uuid4()),
                conversation_id=conversation.id,
                turn_id=turn_id,
                sequence_number=seq,
                event_type=event_type,
                payload=payload,
            )

        yield ("event", _ev("turn_started", {"agent_state": conversation.agent_state}).model_dump())

        current_state = AgentState(conversation.agent_state)
        state_meta: dict[str, Any] = dict(conversation.state_metadata or {})

        extracted_now = extract_explicit_constraints(user_text)
        profile_unverified = list(getattr(profile, "unverified_allergens", []) or [])
        sesame_unverifiable = bool(
            extracted_now.clarification
            and "cannot verify sesame" in extracted_now.clarification.lower()
        )
        if sesame_unverifiable or (
            (state_meta.get("unverifiable_sesame") or bool(profile_unverified))
            and not (
                (explicit_decline or is_unambiguous_decline(user_text)) and not explicit_confirm
            )
            and not state_meta.get("checkout_declined")
        ):
            if sesame_unverifiable:
                state_meta["unverifiable_sesame"] = True
            blocked_names = ", ".join(profile_unverified) if profile_unverified else "sesame or til"
            reply = (
                f"I cannot verify {blocked_names} safety from the available ingredient data. "
                "Ordering is paused until you resolve this restriction in your profile settings."
            )
            yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
            yield (
                "final",
                {
                    "assistant_text": reply,
                    "agent_state": current_state.value,
                    "state_metadata": state_meta,
                },
            )
            yield (
                "event",
                _ev("turn_completed", {"agent_state": current_state.value}).model_dump(),
            )
            return

        if state_meta.get("checkout_declined"):
            reply = (
                "Okay, I cancelled the checkout confirmation. "
                "Let me know if you want to modify your cart."
            )
            yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
            yield (
                "final",
                {
                    "assistant_text": reply,
                    "agent_state": current_state.value,
                    "state_metadata": {"unverifiable_sesame": True}
                    if state_meta.get("unverifiable_sesame")
                    else {},
                },
            )
            yield (
                "event",
                _ev("turn_completed", {"agent_state": current_state.value}).model_dump(),
            )
            return

        if state_meta.get("confirmation_recovery_required") and (
            explicit_confirm or is_unambiguous_approval(user_text)
        ):
            reply = (
                "Your previous confirmation is no longer available. Check your order history "
                "and cart, then request a fresh preview and approve it again."
            )
            yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
            yield (
                "final",
                {
                    "assistant_text": reply,
                    "agent_state": AgentState.CART_EDITING.value,
                    "state_metadata": {},
                },
            )
            yield (
                "event",
                _ev("turn_completed", {"agent_state": AgentState.CART_EDITING.value}).model_dump(),
            )
            return

        # A REST checkout may have completed while this conversation awaited approval.
        if (
            current_state == AgentState.ORDER_PLACED
            and state_meta.get("reconciled_order")
            and (explicit_confirm or is_unambiguous_approval(user_text))
        ):
            reply = (
                f"Order {state_meta.get('order_number')} was already placed. "
                "You can view its current status in your order history."
            )
            yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
            yield (
                "final",
                {
                    "assistant_text": reply,
                    "agent_state": current_state.value,
                    "state_metadata": state_meta,
                },
            )
            yield (
                "event",
                _ev("turn_completed", {"agent_state": current_state.value}).model_dump(),
            )
            return

        # 1. Deterministic confirmation / decline gate (no unnecessary LLM call)
        if current_state in (AgentState.AWAITING_CONFIRMATION, AgentState.AWAITING_SECOND_APPROVAL):
            approval_constraints = extract_explicit_constraints(user_text)
            if explicit_confirm and (
                has_checkout_modification(user_text)
                or approval_constraints.constraints
                or approval_constraints.clarification
            ):
                state_meta["confirmation_recovery_required"] = True
                reply = (
                    "Your message includes a change. Please review the cart and request "
                    "a new preview before confirming."
                )
                yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
                yield (
                    "final",
                    {
                        "assistant_text": reply,
                        "agent_state": current_state.value,
                        "state_metadata": state_meta,
                    },
                )
                yield (
                    "event",
                    _ev("turn_completed", {"agent_state": current_state.value}).model_dump(),
                )
                return
            if explicit_decline or is_unambiguous_decline(user_text):
                self._secret_store.clear(user_id=principal.user_id, conversation_id=conversation.id)
                reply = (
                    "Okay, I cancelled the checkout confirmation. "
                    "Let me know if you want to modify your cart."
                )
                yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
                yield (
                    "final",
                    {
                        "assistant_text": reply,
                        "agent_state": AgentState.CART_EDITING.value,
                        "state_metadata": {"unverifiable_sesame": True}
                        if state_meta.get("unverifiable_sesame")
                        else {},
                    },
                )
                yield (
                    "event",
                    _ev(
                        "turn_completed", {"agent_state": AgentState.CART_EDITING.value}
                    ).model_dump(),
                )
                return

            if explicit_confirm or is_unambiguous_approval(user_text):
                stored = self._secret_store.get(
                    user_id=principal.user_id,
                    conversation_id=conversation.id,
                )
                if current_state == AgentState.AWAITING_CONFIRMATION:
                    if stored is None or not stored.confirmation_id:
                        reply = (
                            "Your checkout confirmation has expired or is no longer active. "
                            "Please ask me to preview your order again."
                        )
                        yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
                        yield (
                            "final",
                            {
                                "assistant_text": reply,
                                "agent_state": AgentState.CART_EDITING.value,
                                "state_metadata": {},
                            },
                        )
                        yield (
                            "event",
                            _ev(
                                "turn_completed", {"agent_state": AgentState.CART_EDITING.value}
                            ).model_dump(),
                        )
                        return

                    yield (
                        "event",
                        _ev("tool_call_started", {"tool_name": "place_order"}).model_dump(),
                    )
                    outcome = await self._mcp_client.call_tool(
                        bearer_token=mcp_bearer_token,
                        tool_name="place_order",
                        arguments={"params": {"confirmation_id": stored.confirmation_id}},
                    )
                    sanitized = sanitize_for_llm_and_logs(outcome.data)
                    if outcome.is_error:
                        yield (
                            "event",
                            _ev(
                                "tool_call_failed",
                                {"tool_name": "place_order", "error_code": outcome.error_code},
                            ).model_dump(),
                        )
                        reply = f"Unable to place the order: {outcome.error_message}"
                        yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
                        yield (
                            "final",
                            {
                                "assistant_text": reply,
                                "agent_state": AgentState.CART_EDITING.value,
                                "state_metadata": {},
                            },
                        )
                        yield (
                            "event",
                            _ev(
                                "turn_completed", {"agent_state": AgentState.CART_EDITING.value}
                            ).model_dump(),
                        )
                        return

                    yield (
                        "event",
                        _ev(
                            "tool_call_completed", {"tool_name": "place_order", "result": sanitized}
                        ).model_dump(),
                    )
                    if outcome.data.get("status") == "SECOND_APPROVAL_REQUIRED":
                        raw_exp = outcome.data.get("second_confirmation_expires_at")
                        exp_dt = (
                            datetime.fromisoformat(str(raw_exp))
                            if raw_exp
                            else datetime.now(UTC) + timedelta(minutes=5)
                        )
                        self._secret_store.put(
                            StoredConfirmationSecret(
                                user_id=principal.user_id,
                                conversation_id=conversation.id,
                                confirmation_id=None,
                                second_confirmation_id=str(
                                    outcome.data.get("second_confirmation_id") or ""
                                ),
                                challenge_id=str(outcome.data.get("challenge_id") or ""),
                                cart_version=stored.cart_version,
                                total_paise=int(
                                    outcome.data.get("total_paise", stored.total_paise)
                                ),
                                requires_additional_approval=True,
                                expires_at=exp_dt,
                            )
                        )
                        new_meta = {
                            "challenge_id": outcome.data.get("challenge_id"),
                            "cart_id": state_meta.get("cart_id"),
                            "total_paise": outcome.data.get("total_paise"),
                            "approval_review_url": outcome.data.get("approval_review_url"),
                        }
                        yield ("event", _ev("approval_required", new_meta).model_dump())
                        amount_inr = f"{int(outcome.data.get('total_paise', 0)) / 100:.2f}"
                        reply = (
                            f"Your order totals INR {amount_inr}, which exceeds INR 2,000. "
                            "Please provide explicit second confirmation to complete placement."
                        )
                        yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
                        yield (
                            "final",
                            {
                                "assistant_text": reply,
                                "agent_state": AgentState.AWAITING_SECOND_APPROVAL.value,
                                "state_metadata": new_meta,
                            },
                        )
                        yield (
                            "event",
                            _ev(
                                "turn_completed",
                                {"agent_state": AgentState.AWAITING_SECOND_APPROVAL.value},
                            ).model_dump(),
                        )
                        return

                    # Order placed!
                    self._secret_store.clear(
                        user_id=principal.user_id, conversation_id=conversation.id
                    )
                    yield ("event", _ev("order_placed", sanitized).model_dump())
                    reply = (
                        f"Your simulated order {outcome.data.get('order_number')} has been placed "
                        f"from {outcome.data.get('restaurant_name')}."
                    )
                    yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
                    yield (
                        "final",
                        {
                            "assistant_text": reply,
                            "agent_state": AgentState.ORDER_PLACED.value,
                            "state_metadata": {"last_order_id": outcome.data.get("order_id")},
                        },
                    )
                    yield (
                        "event",
                        _ev(
                            "turn_completed", {"agent_state": AgentState.ORDER_PLACED.value}
                        ).model_dump(),
                    )
                    return

                # AWAITING_SECOND_APPROVAL
                if principal.credential_type == "supabase_jwt" and not native_approval_granted:
                    challenge_id = state_meta.get("challenge_id")
                    reply = (
                        "Please approve the high-value challenge at "
                        f"/checkout/approvals/{challenge_id} before final placement."
                    )
                    yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
                    yield (
                        "final",
                        {
                            "assistant_text": reply,
                            "agent_state": AgentState.AWAITING_SECOND_APPROVAL.value,
                            "state_metadata": state_meta,
                        },
                    )
                    yield (
                        "event",
                        _ev(
                            "turn_completed",
                            {"agent_state": AgentState.AWAITING_SECOND_APPROVAL.value},
                        ).model_dump(),
                    )
                    return

                if stored is None or not stored.second_confirmation_id:
                    reply = (
                        "Your second-stage confirmation has expired. "
                        "Please preview your order again."
                    )
                    yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
                    yield (
                        "final",
                        {
                            "assistant_text": reply,
                            "agent_state": AgentState.CART_EDITING.value,
                            "state_metadata": {},
                        },
                    )
                    yield (
                        "event",
                        _ev(
                            "turn_completed", {"agent_state": AgentState.CART_EDITING.value}
                        ).model_dump(),
                    )
                    return

                yield ("event", _ev("tool_call_started", {"tool_name": "place_order"}).model_dump())
                outcome2 = await self._mcp_client.call_tool(
                    bearer_token=mcp_bearer_token,
                    tool_name="place_order",
                    arguments={"params": {"confirmation_id": stored.second_confirmation_id}},
                )
                sanitized2 = sanitize_for_llm_and_logs(outcome2.data)
                if outcome2.is_error:
                    yield (
                        "event",
                        _ev(
                            "tool_call_failed",
                            {"tool_name": "place_order", "error_code": outcome2.error_code},
                        ).model_dump(),
                    )
                    reply = f"Unable to complete high-value placement: {outcome2.error_message}"
                    yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
                    yield (
                        "final",
                        {
                            "assistant_text": reply,
                            "agent_state": AgentState.CART_EDITING.value,
                            "state_metadata": {},
                        },
                    )
                    yield (
                        "event",
                        _ev(
                            "turn_completed", {"agent_state": AgentState.CART_EDITING.value}
                        ).model_dump(),
                    )
                    return

                self._secret_store.clear(user_id=principal.user_id, conversation_id=conversation.id)
                yield (
                    "event",
                    _ev(
                        "tool_call_completed", {"tool_name": "place_order", "result": sanitized2}
                    ).model_dump(),
                )
                yield ("event", _ev("order_placed", sanitized2).model_dump())
                reply = (
                    f"High-value simulated order {outcome2.data.get('order_number')} "
                    "has been placed."
                )
                yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
                yield (
                    "final",
                    {
                        "assistant_text": reply,
                        "agent_state": AgentState.ORDER_PLACED.value,
                        "state_metadata": {"last_order_id": outcome2.data.get("order_id")},
                    },
                )
                yield (
                    "event",
                    _ev(
                        "turn_completed", {"agent_state": AgentState.ORDER_PLACED.value}
                    ).model_dump(),
                )
                return

        # A preference-free first request needs one focused choice before search.
        # Subsequent turns retain their conversational context and go through the agent.
        if (
            current_state == AgentState.IDLE
            and not any(message.role == "user" for message in history)
            and needs_initial_food_clarification(user_text)
        ):
            reply = "What cuisine or dish are you in the mood for?"
            yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
            yield (
                "final",
                {
                    "assistant_text": reply,
                    "agent_state": AgentState.AWAITING_CLARIFICATION.value,
                    "state_metadata": state_meta,
                },
            )
            yield (
                "event",
                _ev(
                    "turn_completed", {"agent_state": AgentState.AWAITING_CLARIFICATION.value}
                ).model_dump(),
            )
            return

        # 2. Bounded LLM Tool-Calling Loop
        if self._llm is None:
            reply = (
                "No LLM provider is configured. "
                "Configure an eligible LLM provider to enable natural-language orchestration."
            )
            yield ("event", _ev("turn_failed", {"error_code": "LLM_NOT_CONFIGURED"}).model_dump())
            yield (
                "final",
                {
                    "assistant_text": reply,
                    "agent_state": AgentState.ERROR.value,
                    "state_metadata": state_meta,
                },
            )
            return

        extracted = extract_explicit_constraints(user_text)
        if extracted.clarification:
            reply = extracted.clarification
            yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
            yield (
                "final",
                {
                    "assistant_text": reply,
                    "agent_state": current_state.value,
                    "state_metadata": state_meta,
                },
            )
            yield (
                "event",
                _ev("turn_completed", {"agent_state": current_state.value}).model_dump(),
            )
            return
        if extracted.constraints:
            yield (
                "event",
                _ev("tool_call_started", {"tool_name": "set_order_constraints"}).model_dump(),
            )
            outcome, _ = await self._executor.execute(
                user_id=principal.user_id,
                conversation_id=conversation.id,
                bearer_token=mcp_bearer_token,
                agent_state=current_state,
                tool_name="set_order_constraints",
                arguments=extracted.constraints,
                seen_failures=set(),
            )
            if outcome.is_error:
                reply = "I couldn't apply those restrictions. Please check them and try again."
                yield (
                    "event",
                    _ev(
                        "tool_call_failed",
                        {"tool_name": "set_order_constraints", "error_code": outcome.error_code},
                    ).model_dump(),
                )
                yield ("event", _ev("assistant_text_delta", {"delta": reply}).model_dump())
                yield (
                    "final",
                    {
                        "assistant_text": reply,
                        "agent_state": current_state.value,
                        "state_metadata": state_meta,
                    },
                )
                yield (
                    "event",
                    _ev("turn_completed", {"agent_state": current_state.value}).model_dump(),
                )
                return
            if current_state == AgentState.AWAITING_CONFIRMATION:
                current_state = AgentState.CART_EDITING
                state_meta = {}
            yield (
                "event",
                _ev(
                    "tool_call_completed", {"tool_name": "set_order_constraints", "result": {}}
                ).model_dump(),
            )

        messages = build_llm_messages(
            profile=profile,
            agent_state=current_state,
            state_metadata=state_meta,
            history=history,
            user_message=user_text,
            cart_summary=cart_summary,
        )
        options = LLMOptions(
            model=(
                getattr(self._settings, "selected_llm_model", self._settings.llm_model)
                or "openai/gpt-oss-20b"
            ),
            max_output_tokens=self._settings.llm_max_output_tokens,
            timeout_seconds=self._settings.llm_request_timeout_seconds,
        )

        turn_started_at = time.monotonic()
        tool_calls_used = 0
        seen_failures: set[str] = set()
        final_text = ""
        search_args: dict[str, Any] | None = None
        search_attempted = False
        tool_succeeded = False
        grounded_response: str | None = None

        for _llm_iter in range(self._settings.llm_max_requests_per_turn):
            if (
                time.monotonic() - turn_started_at
            ) > self._settings.agent_max_turn_duration_seconds:
                final_text = "This request exceeded the maximum turn duration. Please try again."
                break

            permitted_tools = await self._registry.get_tools_for_state(
                bearer_token=mcp_bearer_token,
                state=current_state,
            )
            resp = await self._llm.generate(
                messages=messages,
                tools=permitted_tools,
                options=options,
            )

            usage_row = InferenceUsage(
                id=uuid.uuid4(),
                conversation_id=conversation.id,
                user_id=principal.user_id,
                model_provider=resp.provider,
                model_identifier=resp.model,
                input_tokens=resp.usage.input_tokens,
                output_tokens=resp.usage.output_tokens,
                duration_ms=resp.duration_ms,
                cost_paise_exact=resp.usage.cost_paise_exact,
                currency="INR",
            )
            usage_sink.append(usage_row)
            yield (
                "event",
                _ev(
                    "usage_updated",
                    {
                        "provider": resp.provider,
                        "model": resp.model,
                        "input_tokens": resp.usage.input_tokens,
                        "output_tokens": resp.usage.output_tokens,
                    },
                ).model_dump(),
            )

            if not resp.tool_calls:
                final_text = sanitize_ungrounded_prose(resp.text)
                break

            messages.append(
                LLMMessage(role="assistant", content=resp.text or None, tool_calls=resp.tool_calls)
            )

            stop_turn_for_confirmation = False
            for tc in resp.tool_calls:
                if tool_calls_used >= self._settings.agent_max_tool_calls_per_turn:
                    final_text = (
                        "Tool call limit reached for this turn. "
                        "Please continue in the next message."
                    )
                    stop_turn_for_confirmation = True
                    break

                tool_calls_used += 1
                yield ("event", _ev("tool_call_started", {"tool_name": tc.name}).model_dump())
                args = tc.parsed_arguments if tc.parsed_arguments is not None else {}
                if tc.name == "search_restaurants":
                    req_cat = extract_requested_category_from_text(user_text)
                    if req_cat is not None:
                        raw_params = args.get("params")
                        params = raw_params if isinstance(raw_params, dict) else args
                        if isinstance(params, dict) and not params.get("dish_name"):
                            params["dish_name"] = req_cat
                if tc.name == "set_order_constraints" and extracted.constraints:
                    proposed = args.get("params", args)
                    if not isinstance(proposed, dict) or any(
                        key in proposed and proposed[key] != value
                        for key, value in extracted.constraints.items()
                    ):
                        final_text = "Please clarify the restrictions you want for this order."
                        stop_turn_for_confirmation = True
                        break
                outcome, sanitized_data = await self._executor.execute(
                    user_id=principal.user_id,
                    conversation_id=conversation.id,
                    bearer_token=mcp_bearer_token,
                    agent_state=current_state,
                    tool_name=tc.name,
                    arguments=args,
                    seen_failures=seen_failures,
                )

                if outcome.is_error:
                    yield (
                        "event",
                        _ev(
                            "tool_call_failed",
                            {"tool_name": tc.name, "error_code": outcome.error_code},
                        ).model_dump(),
                    )
                else:
                    tool_succeeded = True
                    yield (
                        "event",
                        _ev(
                            "tool_call_completed",
                            {
                                "tool_name": tc.name,
                                "result": (
                                    {}
                                    if tc.name in ("search_restaurants", "get_menu")
                                    else sanitized_data
                                ),
                            },
                        ).model_dump(),
                    )
                    if tc.name == "search_restaurants":
                        current_state = AgentState.RECOMMENDING
                        search_args = args
                        search_attempted = True
                    elif tc.name == "set_order_constraints":
                        search_args = None
                    elif tc.name == "get_menu":
                        search_args = None
                        search_attempted = False
                        rendered = render_tool_response(tc.name, sanitized_data)
                        grounded_response = rendered.text if rendered else None
                    elif tc.name in ("add_to_cart", "update_cart_item", "remove_from_cart"):
                        current_state = AgentState.CART_EDITING
                        yield ("event", _ev("cart_updated", sanitized_data).model_dump())
                    elif tc.name == "view_cart":
                        rendered = render_tool_response(tc.name, sanitized_data)
                        grounded_response = rendered.text if rendered else None
                    elif tc.name == "preview_order":
                        current_state = AgentState.AWAITING_CONFIRMATION
                        state_meta = {
                            "cart_id": sanitized_data.get("cart_id"),
                            "cart_version": sanitized_data.get("cart_version"),
                            "total_paise": sanitized_data.get("total_paise"),
                            "requires_additional_approval": sanitized_data.get(
                                "requires_additional_approval"
                            ),
                        }
                        yield ("event", _ev("checkout_preview", sanitized_data).model_dump())
                        stop_turn_for_confirmation = True
                    elif tc.name == "track_order":
                        current_state = AgentState.TRACKING
                        rendered = render_tool_response(tc.name, sanitized_data)
                        grounded_response = rendered.text if rendered else None

                import json as _json

                messages.append(
                    LLMMessage(
                        role="tool",
                        tool_call_id=tc.id,
                        name=tc.name,
                        content=_json.dumps(sanitized_data, separators=(",", ":"), default=str),
                    )
                )

                if stop_turn_for_confirmation:
                    break

            if stop_turn_for_confirmation:
                if current_state == AgentState.AWAITING_CONFIRMATION and not final_text:
                    total_inr = f"{int(state_meta.get('total_paise') or 0) / 100:.2f}"
                    final_text = (
                        f"Your checkout preview is ready (total INR {total_inr}). "
                        "Would you like me to place this order?"
                    )
                break
        else:
            if not final_text:
                final_text = (
                    "I reached the reasoning limit for this turn. Please clarify or try again."
                )

        if search_args is not None and current_state == AgentState.RECOMMENDING:
            # Re-query with the authenticated principal immediately before display. This
            # re-applies current backend restrictions and avoids carrying evidence across turns.
            refreshed, data = await self._executor.execute(
                user_id=principal.user_id,
                conversation_id=conversation.id,
                bearer_token=mcp_bearer_token,
                agent_state=current_state,
                tool_name="search_restaurants",
                arguments=search_args,
                seen_failures=set(),
            )
            if not refreshed.is_error:
                try:
                    verified = SearchRestaurantsOutput.model_validate(data)
                    if len(verified.results) > 25:
                        raise ValueError("Unbounded search response")
                    yield (
                        "event",
                        _ev("recommendations_updated", verified.model_dump()).model_dump(),
                    )
                    final_text = render_recommendations_response(verified)
                except (PydanticValidationError, ValueError):
                    final_text = "I couldn't verify recommendations. Please try your search again."
            else:
                final_text = "I couldn't verify recommendations. Please try your search again."
        elif search_attempted and current_state == AgentState.RECOMMENDING:
            final_text = "Your restrictions changed. Please search again for eligible options."
        elif grounded_response is not None:
            final_text = grounded_response
        elif (
            tool_succeeded and final_text == "What cuisine or dish would you like me to search for?"
        ):
            final_text = "Your request was processed. What would you like to do next?"

        yield ("event", _ev("assistant_text_delta", {"delta": final_text}).model_dump())
        yield (
            "final",
            {
                "assistant_text": final_text,
                "agent_state": current_state.value,
                "state_metadata": state_meta,
            },
        )
        yield ("event", _ev("turn_completed", {"agent_state": current_state.value}).model_dump())
