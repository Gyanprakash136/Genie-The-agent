"""Bounded Genie agent orchestrator combining LLM tool calling with deterministic gates."""

from __future__ import annotations

import re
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
from app.agent.intent import Intent, direct_dish_name, resolve_intent
from app.agent.references import (
    build_references,
    explicit_add_reference,
    explicit_menu_reference,
    explicit_portion_count,
    explicit_search_portions,
    has_group_request,
    recommendation_set,
    resolve_reference,
    resolve_restaurant_reference,
)
from app.agent.responses import (
    render_checkout_preview,
    render_recommendations_response,
    render_tool_response,
    sanitize_ungrounded_prose,
)
from app.agent.schemas import AgentStreamEvent, StoredConfirmationSecret
from app.agent.tool_executor import AgentToolExecutor
from app.agent.tool_registry import AgentState, MCPToolRegistry
from app.core.config import Settings
from app.infrastructure.llm.base import LLMProvider
from app.infrastructure.llm.schemas import LLMMessage, LLMOptions, LLMProviderError
from app.infrastructure.mcp.client import GenieMCPClient
from app.mcp.schemas import GetMenuOutput, SearchRestaurantsInput, SearchRestaurantsOutput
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
        effective_constraints: dict[str, Any] | None = None,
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

        requested_quantity = explicit_search_portions(user_text)
        group_request = has_group_request(
            [m.content for m in history if m.role == "user"] + [user_text]
        )
        intent = resolve_intent(user_text)
        menu_index = explicit_menu_reference(user_text)

        def cards(result: SearchRestaurantsOutput, query: SearchRestaurantsInput) -> dict[str, Any]:
            refs = build_references(
                result,
                quantity=requested_quantity if group_request else requested_quantity or 1,
                search=query,
            )
            state_meta["recommendation_refs"] = refs
            state_meta.pop("pending_portion_reference", None)
            return recommendation_set(result, refs).model_dump()

        async def eligible_menu(
            menu: GetMenuOutput,
        ) -> tuple[SearchRestaurantsOutput, SearchRestaurantsInput]:
            # Menu alone has no delivery ETA. Only offer items also eligible in the current search.
            query = SearchRestaurantsInput(
                restaurant_name=menu.restaurant_name,
                limit=25,
                quantity=requested_quantity or 1,
            )
            result, raw = await self._executor.execute(
                user_id=principal.user_id,
                conversation_id=conversation.id,
                bearer_token=mcp_bearer_token,
                agent_state=current_state,
                tool_name="search_restaurants",
                arguments=query.model_dump(exclude_none=True),
                seen_failures=set(),
            )
            if result.is_error:
                raise ValueError("Menu eligibility unavailable")
            verified = SearchRestaurantsOutput.model_validate(raw)
            eligible = {item.dish_id for item in menu.items if item.is_available}
            matches = [
                item
                for item in verified.results
                if menu.is_open
                and item.restaurant_id == menu.restaurant_id
                and item.dish_id in eligible
                and item.is_open
            ][:3]
            return verified.model_copy(update={"results": matches}), query

        if intent in (Intent.FOOD_DISCOVERY, Intent.CHECKOUT_PREVIEW):
            tool_name = "search_restaurants" if intent == Intent.FOOD_DISCOVERY else "preview_order"
            arguments: dict[str, Any] = {}
            if intent == Intent.FOOD_DISCOVERY:
                state_meta.pop("recommendation_refs", None)
                state_meta.pop("pending_portion_reference", None)
                category = extract_requested_category_from_text(user_text) or direct_dish_name(
                    user_text
                )
                request = SearchRestaurantsInput(
                    dish_name=category,
                    quantity=requested_quantity or 1,
                    limit=3,
                )
                arguments = request.model_dump(exclude_none=True)
            yield ("event", _ev("tool_call_started", {"tool_name": tool_name}).model_dump())
            outcome, data = await self._executor.execute(
                user_id=principal.user_id,
                conversation_id=conversation.id,
                bearer_token=mcp_bearer_token,
                agent_state=current_state,
                tool_name=tool_name,
                arguments=arguments,
                seen_failures=set(),
            )
            reply = "I couldn't prepare that request. Please check your cart and try again."
            if outcome.is_error:
                yield (
                    "event",
                    _ev(
                        "tool_call_failed",
                        {"tool_name": tool_name, "error_code": outcome.error_code},
                    ).model_dump(),
                )
            elif intent == Intent.FOOD_DISCOVERY:
                try:
                    verified = SearchRestaurantsOutput.model_validate(data)
                    verified = verified.model_copy(update={"results": verified.results[:3]})
                    current_state = AgentState.RECOMMENDING
                    reply = render_recommendations_response(verified)
                    yield (
                        "event",
                        _ev(
                            "tool_call_completed", {"tool_name": tool_name, "result": {}}
                        ).model_dump(),
                    )
                    yield (
                        "event",
                        _ev(
                            "recommendations_updated",
                            cards(verified, request),
                        ).model_dump(),
                    )
                except PydanticValidationError:
                    reply = "I couldn't verify those search results. Please try again."
            else:
                current_state = AgentState.AWAITING_CONFIRMATION
                state_meta = {
                    "cart_id": data.get("cart_id"),
                    "cart_version": data.get("cart_version"),
                    "total_paise": data.get("total_paise"),
                    "requires_additional_approval": data.get("requires_additional_approval"),
                }
                yield (
                    "event",
                    _ev(
                        "tool_call_completed", {"tool_name": tool_name, "result": data}
                    ).model_dump(),
                )
                yield ("event", _ev("checkout_preview", data).model_dump())
                reply = render_checkout_preview(data) or (
                    "Your checkout preview is ready. Would you like me to place this order?"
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

        if menu_index is not None:
            restaurant_id = resolve_restaurant_reference(
                state_meta.get("recommendation_refs"), menu_index
            )
            reply = "Which restaurant do you mean? Please choose one from the latest options."
            if restaurant_id is not None:
                yield ("event", _ev("tool_call_started", {"tool_name": "get_menu"}).model_dump())
                outcome, data = await self._executor.execute(
                    user_id=principal.user_id,
                    conversation_id=conversation.id,
                    bearer_token=mcp_bearer_token,
                    agent_state=current_state,
                    tool_name="get_menu",
                    arguments={"restaurant_id": restaurant_id, "limit": 100},
                    seen_failures=set(),
                )
                if outcome.is_error:
                    reply = "I couldn't check that menu. Please try again."
                    yield ("event", _ev("tool_call_failed", {"tool_name": "get_menu"}).model_dump())
                else:
                    state_meta.pop("recommendation_refs", None)
                    state_meta.pop("pending_portion_reference", None)
                    try:
                        menu = GetMenuOutput.model_validate(data)
                        verified, query = await eligible_menu(menu)
                        current_state = AgentState.RECOMMENDING
                        reply = (
                            f"Menu for {menu.restaurant_name} in {menu.city}."
                            if verified.results
                            else "No eligible menu items are available for your delivery location."
                        )
                        yield (
                            "event",
                            _ev("recommendations_updated", cards(verified, query)).model_dump(),
                        )
                    except ValueError:
                        reply = "I couldn't verify that menu. Please try again."
                    yield (
                        "event",
                        _ev(
                            "tool_call_completed", {"tool_name": "get_menu", "result": {}}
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

        reference_index = explicit_add_reference(user_text)
        portion_count = explicit_portion_count(user_text)
        if reference_index is not None:
            portion_count = requested_quantity
            if portion_count is None and "portion" in user_text.lower():
                reply = "Please choose between 1 and 50 portions."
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
        pending_portion = state_meta.get("pending_portion_reference")
        if (
            reference_index is None
            and portion_count is not None
            and isinstance(pending_portion, int)
        ):
            reference_index = pending_portion
        elif reference_index is None and portion_count is not None:
            reply = "Which dish would you like those portions of?"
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
        if reference_index is not None:
            refs = state_meta.get("recommendation_refs")
            reference = resolve_reference(refs, reference_index)
            if reference is not None and portion_count is None and isinstance(refs, dict):
                stored = refs.get("quantity")
                if type(stored) is int and 1 <= stored <= 50:
                    portion_count = stored
            reply = "I can't identify that option safely. Please ask me to find options again."
            added = False
            if reference is not None and portion_count is None and group_request:
                reply = "How many portions of that option would you like to add?"
                state_meta["pending_portion_reference"] = reference_index
                reference = None
            elif portion_count is not None:
                state_meta.pop("pending_portion_reference", None)
            if reference is not None and current_state in (
                AgentState.RECOMMENDING,
                AgentState.CART_EDITING,
                AgentState.IDLE,
            ):
                yield (
                    "event",
                    _ev("tool_call_started", {"tool_name": "get_menu"}).model_dump(),
                )
                menu_result, menu_data = await self._executor.execute(
                    user_id=principal.user_id,
                    conversation_id=conversation.id,
                    bearer_token=mcp_bearer_token,
                    agent_state=current_state,
                    tool_name="get_menu",
                    arguments={"restaurant_id": reference["restaurant_id"], "limit": 100},
                    seen_failures=set(),
                )
                try:
                    ref_menu: GetMenuOutput | None = (
                        GetMenuOutput.model_validate(menu_data)
                        if not menu_result.is_error
                        else None
                    )
                except PydanticValidationError:
                    ref_menu = None
                if ref_menu is None:
                    yield (
                        "event",
                        _ev("tool_call_failed", {"tool_name": "get_menu"}).model_dump(),
                    )
                else:
                    yield (
                        "event",
                        _ev(
                            "tool_call_completed", {"tool_name": "get_menu", "result": {}}
                        ).model_dump(),
                    )
                selected = (
                    next(
                        (
                            item
                            for item in ref_menu.items
                            if item.dish_id == reference["dish_id"] and item.is_available
                        ),
                        None,
                    )
                    if ref_menu
                    and ref_menu.is_open
                    and ref_menu.restaurant_id == reference["restaurant_id"]
                    else None
                )
                if selected is not None and ref_menu is not None:
                    yield (
                        "event",
                        _ev("tool_call_started", {"tool_name": "add_to_cart"}).model_dump(),
                    )
                    outcome, cart_data = await self._executor.execute(
                        user_id=principal.user_id,
                        conversation_id=conversation.id,
                        bearer_token=mcp_bearer_token,
                        agent_state=current_state,
                        tool_name="add_to_cart",
                        arguments={"dish_id": selected.dish_id, "quantity": portion_count or 1},
                        seen_failures=set(),
                    )
                    if outcome.is_error:
                        reply = "I couldn't add that option. Check your cart before trying again."
                        yield (
                            "event",
                            _ev(
                                "tool_call_failed",
                                {"tool_name": "add_to_cart", "error_code": outcome.error_code},
                            ).model_dump(),
                        )
                    else:
                        added = True
                        current_state = AgentState.CART_EDITING
                        reply = (
                            f"Added {portion_count or 1} portion(s) of {selected.name} "
                            f"from {ref_menu.restaurant_name} to your cart."
                        )
                        yield (
                            "event",
                            _ev(
                                "tool_call_completed",
                                {"tool_name": "add_to_cart", "result": cart_data},
                            ).model_dump(),
                        )
                        yield ("event", _ev("cart_updated", cart_data).model_dump())
            if added:
                state_meta.pop("confirmation_recovery_required", None)
                state_meta.pop("recommendation_refs", None)
                state_meta.pop("pending_portion_reference", None)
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

        completed_tool_results: list[dict[str, Any]] = []
        messages = build_llm_messages(
            conversation_id=conversation.id,
            profile=profile,
            agent_state=current_state,
            state_metadata=state_meta,
            history=history,
            user_message=user_text,
            cart_summary=cart_summary,
            effective_constraints=effective_constraints,
            completed_tool_results=completed_tool_results,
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
        mutating_tool_succeeded = False
        grounded_response: str | None = None
        replacing = bool(re.search(r"\b(?:replace|swap)\b", user_text, re.IGNORECASE))
        original_items = (
            [item for item in cart_summary.get("items", []) if isinstance(item, dict)]
            if cart_summary and isinstance(cart_summary.get("items"), list)
            else []
        )
        replacement_cart_version: int | None = None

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
            try:
                resp = await self._llm.generate(
                    messages=messages,
                    tools=permitted_tools,
                    options=options,
                )
            except LLMProviderError:
                if mutating_tool_succeeded:
                    final_text = (
                        grounded_response
                        or "Your cart or order update succeeded, though the assistant response "
                        "was interrupted. Please check your cart or orders before retrying."
                    )
                    break
                raise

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
            usage_payload: dict[str, Any] = {
                "provider": resp.provider,
                "model": resp.model,
                "input_tokens": resp.usage.input_tokens,
                "output_tokens": resp.usage.output_tokens,
            }
            if getattr(resp, "failover_used", False):
                usage_payload["failover_used"] = True
                usage_payload["failover_reason"] = getattr(resp, "failover_reason", None)
            yield (
                "event",
                _ev("usage_updated", usage_payload).model_dump(),
            )

            if not resp.tool_calls:
                final_text = sanitize_ungrounded_prose(resp.text)
                if (
                    final_text == "What cuisine or dish would you like me to search for?"
                    and extract_requested_category_from_text(user_text) == "dessert"
                    and has_group_request([m.content for m in history if m.role == "user"])
                ):
                    final_text = "Which kind of dessert would you prefer for the group?"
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
                if tc.name == "add_to_cart" and group_request:
                    params = args.get("params", args)
                    refs = state_meta.get("recommendation_refs")
                    count = requested_quantity
                    if count is None and isinstance(refs, dict) and isinstance(params, dict):
                        for index in range(5):
                            item = resolve_reference(refs, index)
                            if item and item["dish_id"] == params.get("dish_id"):
                                stored = refs.get("quantity")
                                if type(stored) is int and 1 <= stored <= 50:
                                    count = stored
                                break
                    if count is None or not isinstance(params, dict):
                        final_text = "How many portions would you like to add for the group?"
                        stop_turn_for_confirmation = True
                        break
                    params["quantity"] = count
                if replacing and tc.name == "remove_from_cart":
                    raw = args.get("params", args)
                    target = raw.get("item_or_dish_id") if isinstance(raw, dict) else None
                    valid_original = any(
                        target in (item.get("item_id"), item.get("dish_id"))
                        for item in original_items
                    )
                    if replacement_cart_version is None or not valid_original:
                        final_text = (
                            "Your original item is still in the cart. Choose an eligible "
                            "replacement first; I won't remove it before adding a different item."
                        )
                        stop_turn_for_confirmation = True
                        break
                    args = dict(raw)
                    args["expected_cart_version"] = replacement_cart_version
                if tc.name == "search_restaurants":
                    state_meta.pop("recommendation_refs", None)
                    state_meta.pop("pending_portion_reference", None)
                    req_cat = extract_requested_category_from_text(user_text)
                    raw_params = args.get("params")
                    params = raw_params if isinstance(raw_params, dict) else args
                    stated_quantity = explicit_search_portions(user_text)
                    if isinstance(params, dict) and stated_quantity is not None:
                        params["quantity"] = stated_quantity
                    elif isinstance(params, dict) and params.get("quantity", 1) != 1:
                        final_text = "How many portions would you like me to search for?"
                        stop_turn_for_confirmation = True
                        break
                    if isinstance(params, dict):
                        if re.search(r"\b(?:fastest|quickest)\b", user_text, re.IGNORECASE):
                            params["sort_by"] = "eta_asc"
                        elif re.search(
                            r"\b(?:cheapest|least expensive)\b", user_text, re.IGNORECASE
                        ):
                            params["sort_by"] = "price_asc"
                    if req_cat is not None:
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
                    if replacing and tc.name == "remove_from_cart":
                        grounded_response = None
                        final_text = (
                            "The replacement was added, but I couldn't remove the original. "
                            "Please review your cart before trying again."
                        )
                        stop_turn_for_confirmation = True
                        break
                else:
                    tool_succeeded = True
                    if tc.name in (
                        "add_to_cart",
                        "update_cart_item",
                        "remove_from_cart",
                        "place_order",
                        "cancel_order",
                    ):
                        mutating_tool_succeeded = True
                    completed_tool_results.append(
                        {
                            "tool_name": tc.name,
                            "cart_version": sanitized_data.get("cart_version"),
                            "order_id": sanitized_data.get("order_id"),
                            "status": sanitized_data.get("status"),
                        }
                    )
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
                        state_meta.pop("recommendation_refs", None)
                    elif tc.name == "get_menu":
                        search_args = None
                        search_attempted = False
                        state_meta.pop("recommendation_refs", None)
                        state_meta.pop("pending_portion_reference", None)
                        try:
                            menu = GetMenuOutput.model_validate(sanitized_data)
                            verified, query = await eligible_menu(menu)
                            current_state = AgentState.RECOMMENDING
                            grounded_response = (
                                f"Menu for {menu.restaurant_name} in {menu.city}."
                                if verified.results
                                else (
                                    "No eligible menu items are available for your "
                                    "delivery location."
                                )
                            )
                            yield (
                                "event",
                                _ev(
                                    "recommendations_updated",
                                    cards(verified, query),
                                ).model_dump(),
                            )
                        except ValueError:
                            grounded_response = "I couldn't verify that menu. Please try again."
                    elif tc.name in ("add_to_cart", "update_cart_item", "remove_from_cart"):
                        current_state = AgentState.CART_EDITING
                        state_meta.pop("recommendation_refs", None)
                        state_meta.pop("pending_portion_reference", None)
                        yield ("event", _ev("cart_updated", sanitized_data).model_dump())
                        rendered = render_tool_response(tc.name, sanitized_data)
                        grounded_response = rendered.text if rendered else None
                        if replacing and tc.name == "add_to_cart":
                            raw = args.get("params", args)
                            dish_id = raw.get("dish_id") if isinstance(raw, dict) else None
                            version = sanitized_data.get("cart_version")
                            if (
                                isinstance(dish_id, str)
                                and original_items
                                and all(item.get("dish_id") != dish_id for item in original_items)
                                and isinstance(version, int)
                            ):
                                replacement_cart_version = version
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
                    verified = verified.model_copy(update={"results": verified.results[:3]})
                    raw_search = search_args.get("params", search_args)
                    yield (
                        "event",
                        _ev(
                            "recommendations_updated",
                            cards(verified, SearchRestaurantsInput.model_validate(raw_search)),
                        ).model_dump(),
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
