"""Conversation persistence, user-scoped MCP credential binding, and streaming turn execution."""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError as SchemaError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.confirmation_gate import ConfirmationSecretStore, is_unambiguous_decline
from app.agent.constraint_guard import extract_explicit_constraints
from app.agent.orchestrator import AgentOrchestrator
from app.agent.references import (
    explicit_add_reference,
    explicit_menu_reference,
    resolve_reference,
    revalidate_references,
)
from app.agent.schemas import (
    ConversationDetailResponse,
    ConversationMessageResponse,
    ConversationResponse,
    DeliveryReviewResponse,
    SendMessageRequest,
)
from app.agent.tool_registry import MCPToolRegistry
from app.core.config import Settings
from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.infrastructure.database.enums import ConversationStatus, MessageRole, TokenType
from app.infrastructure.database.session import session_context
from app.infrastructure.llm.base import LLMProvider
from app.infrastructure.mcp.client import GenieMCPClient, MCPTransportError
from app.mcp.schemas import SearchRestaurantsInput, SearchRestaurantsOutput
from app.modules.cart.repository import CartRepository
from app.modules.checkout.confirmation import hash_confirmation_secret
from app.modules.checkout.exceptions import ApprovalDeclinedError, ConfirmationInvalidError
from app.modules.checkout.models import AuthorizationChallenge, CheckoutConfirmation
from app.modules.checkout.service import CheckoutService
from app.modules.conversations.models import Conversation, ConversationMessage, InferenceUsage
from app.modules.identity.models import AccessToken
from app.modules.identity.repository import IdentityRepository
from app.modules.identity.schemas import AuthPrincipal
from app.modules.identity.token_service import generate_opaque_token, hash_token
from app.modules.orders.models import Order


def conversation_title(content: str) -> str:
    """Create a short title without copying obvious credentials or contact details."""
    if re.search(r"@|https?://|\bbearer\b|\b\d{8,}\b|[A-Za-z0-9_-]{24,}", content, re.I):
        return "Food conversation"
    cleaned = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", content).split())
    return cleaned[:60].strip() or "Food conversation"


class ConversationNotFoundError(ResourceNotFoundError):
    error_code = "CONVERSATION_NOT_FOUND"
    default_message = "The requested conversation was not found."


class AgentConversationService:
    """Manages durable Genie conversations without holding DB transactions during inference."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        llm_provider: LLMProvider | None,
        mcp_client: GenieMCPClient,
        tool_registry: MCPToolRegistry,
        secret_store: ConfirmationSecretStore,
    ) -> None:
        self._settings = settings
        self._mcp_client = mcp_client
        self._session_factory = session_factory
        self._secret_store = secret_store
        self._orchestrator = AgentOrchestrator(
            settings=settings,
            llm_provider=llm_provider,
            mcp_client=mcp_client,
            tool_registry=tool_registry,
            secret_store=secret_store,
        )

    async def _reconcile_placed_order(self, session: AsyncSession, conv: Conversation) -> bool:
        """Resolve a pending conversation only against an order for its recorded cart."""
        if conv.agent_state not in ("AWAITING_CONFIRMATION", "AWAITING_SECOND_APPROVAL"):
            return False
        raw_cart_id = (conv.state_metadata or {}).get("cart_id")
        try:
            cart_id = uuid.UUID(str(raw_cart_id))
        except (ValueError, TypeError):
            # Older conversation metadata did not include the cart identifier.
            stored = self._secret_store.get(user_id=conv.user_id, conversation_id=conv.id)
            secret = (stored.second_confirmation_id or stored.confirmation_id) if stored else None
            if not secret:
                return False
            found_cart_id = (
                await session.execute(
                    select(CheckoutConfirmation.cart_id).where(
                        CheckoutConfirmation.user_id == conv.user_id,
                        CheckoutConfirmation.confirmation_digest
                        == hash_confirmation_secret(secret),
                    )
                )
            ).scalar_one_or_none()
            if found_cart_id is None:
                return False
            cart_id = found_cart_id
        order = (
            await session.execute(
                select(Order).where(Order.cart_id == cart_id, Order.user_id == conv.user_id)
            )
        ).scalar_one_or_none()
        if order is None:
            return False
        conv.agent_state = "ORDER_PLACED"
        conv.state_metadata = {
            "last_order_id": str(order.id),
            "order_number": order.order_number,
            "order_status": order.status,
            "reconciled_order": True,
        }
        self._secret_store.clear(user_id=conv.user_id, conversation_id=conv.id)
        return True

    def _recover_missing_confirmation(self, conv: Conversation) -> bool:
        if conv.agent_state not in ("AWAITING_CONFIRMATION", "AWAITING_SECOND_APPROVAL"):
            return False
        if self._secret_store.get(user_id=conv.user_id, conversation_id=conv.id) is not None:
            return False
        conv.agent_state = "CART_EDITING"
        conv.state_metadata = {
            "confirmation_recovery_required": True,
            **(
                {"unverifiable_sesame": True}
                if (conv.state_metadata or {}).get("unverifiable_sesame")
                else {}
            ),
        }
        return True

    @staticmethod
    def _to_conv_resp(conv: Conversation) -> ConversationResponse:
        return ConversationResponse(
            conversation_id=conv.id,
            title=conv.title,
            status=conv.status,
            agent_state=conv.agent_state,
            state_metadata=conv.state_metadata,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )

    async def create_conversation(
        self,
        *,
        principal: AuthPrincipal,
        title: str | None = None,
    ) -> ConversationResponse:
        async with session_context(self._session_factory) as session:
            conv = Conversation(
                id=uuid.uuid4(),
                user_id=principal.user_id,
                title=title.strip() if title else None,
                status=ConversationStatus.ACTIVE.value,
                agent_state="IDLE",
            )
            session.add(conv)
            await session.commit()
            await session.refresh(conv)
            return self._to_conv_resp(conv)

    async def get_delivery_review(
        self, *, principal: AuthPrincipal, conversation_id: uuid.UUID
    ) -> DeliveryReviewResponse:
        """Read the web customer's delivery location bound to the active confirmation."""
        if principal.credential_type != "supabase_jwt" or not principal.is_registered:
            raise ConversationNotFoundError()
        async with self._session_factory() as session:
            conv = (
                await session.execute(
                    select(Conversation).where(
                        Conversation.id == conversation_id,
                        Conversation.user_id == principal.user_id,
                    )
                )
            ).scalar_one_or_none()
            if conv is None or conv.agent_state not in (
                "AWAITING_CONFIRMATION",
                "AWAITING_SECOND_APPROVAL",
            ):
                raise ConversationNotFoundError()
            stored = self._secret_store.get(user_id=principal.user_id, conversation_id=conv.id)
            secret = (stored.second_confirmation_id or stored.confirmation_id) if stored else None
            if not secret:
                raise ConversationNotFoundError()
            confirmation = (
                await session.execute(
                    select(CheckoutConfirmation).where(
                        CheckoutConfirmation.user_id == principal.user_id,
                        CheckoutConfirmation.confirmation_digest
                        == hash_confirmation_secret(secret),
                        CheckoutConfirmation.consumed_at.is_(None),
                        CheckoutConfirmation.invalidated_at.is_(None),
                        CheckoutConfirmation.expires_at > datetime.now(UTC),
                    )
                )
            ).scalar_one_or_none()
            if confirmation is None:
                raise ConversationNotFoundError()
            snapshot = confirmation.delivery_snapshot
            result = DeliveryReviewResponse(
                source=str(snapshot.get("source") or "unknown"),
                city=str(snapshot.get("city") or ""),
                is_approximate=bool(snapshot.get("is_approximate", True)),
            )
            address_id = snapshot.get("address_id")
            if result.source in ("default_address", "explicit_address") and not address_id:
                raise ConversationNotFoundError()
            if address_id:
                try:
                    address_uuid = uuid.UUID(str(address_id))
                except ValueError as exc:
                    raise ConversationNotFoundError() from exc
                address = await IdentityRepository(session).get_address_for_user(
                    address_id=address_uuid, user_id=principal.user_id
                )
                latitude, longitude = snapshot.get("latitude"), snapshot.get("longitude")
                if (
                    address is None
                    or address.city != result.city
                    or not isinstance(latitude, (int, float))
                    or not isinstance(longitude, (int, float))
                    or abs(float(address.latitude) - latitude) > 0.000001
                    or abs(float(address.longitude) - longitude) > 0.000001
                ):
                    raise ConversationNotFoundError()
                result.label = address.label
                result.address_line_1 = address.address_line_1
                result.address_line_2 = address.address_line_2
                result.landmark = address.landmark
                result.postal_code = address.postal_code
            return result

    async def list_conversations(self, *, principal: AuthPrincipal) -> list[ConversationResponse]:
        async with session_context(self._session_factory) as session:
            rows = (
                (
                    await session.execute(
                        select(Conversation)
                        .where(Conversation.user_id == principal.user_id)
                        .order_by(Conversation.updated_at.desc())
                        .limit(50)
                    )
                )
                .scalars()
                .all()
            )
            return [self._to_conv_resp(c) for c in rows]

    async def get_conversation_detail(
        self,
        *,
        principal: AuthPrincipal,
        conversation_id: uuid.UUID,
        include_recommendations: bool = False,
        caller_bearer_token: str | None = None,
    ) -> ConversationDetailResponse:
        async with session_context(self._session_factory) as session:
            conv = (
                await session.execute(
                    select(Conversation).where(
                        Conversation.id == conversation_id,
                        Conversation.user_id == principal.user_id,
                    )
                )
            ).scalar_one_or_none()
            if conv is None:
                raise ConversationNotFoundError()
            reconciled = await self._reconcile_placed_order(session, conv)
            recovered = self._recover_missing_confirmation(conv)
            if reconciled or recovered:
                await session.commit()
            msgs = (
                (
                    await session.execute(
                        select(ConversationMessage)
                        .where(ConversationMessage.conversation_id == conv.id)
                        .order_by(ConversationMessage.sequence_number.asc())
                    )
                )
                .scalars()
                .all()
            )
            detail = ConversationDetailResponse(
                conversation=self._to_conv_resp(conv),
                messages=[
                    ConversationMessageResponse(
                        message_id=m.id,
                        role=m.role,
                        content=m.content,
                        sequence_number=m.sequence_number,
                        created_at=m.created_at,
                    )
                    for m in msgs
                ],
            )

            refs = (conv.state_metadata or {}).get("recommendation_refs")
            if (
                not include_recommendations
                or conv.agent_state != "RECOMMENDING"
                or not isinstance(refs, dict)
                or not resolve_reference(refs, 0)
                or not refs.get("search")
            ):
                return detail
            if principal.credential_type in ("mcp_bearer", "eval_bearer") and caller_bearer_token:
                token = caller_bearer_token
            else:
                token = await self._mint_short_lived_mcp_token(session=session, principal=principal)
                await session.commit()
        # Recheck through the same authenticated MCP search, outside the database transaction.
        try:
            query = SearchRestaurantsInput.model_validate(refs["search"])
            result = await self._mcp_client.call_tool(
                bearer_token=token,
                tool_name="search_restaurants",
                arguments={"params": query.model_dump(mode="json", exclude_none=True)},
            )
            if not result.is_error:
                validated = SearchRestaurantsOutput.model_validate(result.data)
                detail.recommendations = revalidate_references(refs, validated)
        except (SchemaError, MCPTransportError):
            pass
        return detail

    async def _mint_short_lived_mcp_token(
        self,
        *,
        session: AsyncSession,
        principal: AuthPrincipal,
    ) -> str:
        raw_token = generate_opaque_token(TokenType.MCP_BEARER)
        session.add(
            AccessToken(
                id=uuid.uuid4(),
                user_id=principal.user_id,
                token_digest=hash_token(raw_token),
                token_type=TokenType.MCP_BEARER.value,
                label="genie-agent-turn",
                scopes=sorted(principal.scopes),
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        await session.flush()
        return raw_token

    async def stream_turn(
        self,
        *,
        principal: AuthPrincipal,
        conversation_id: uuid.UUID,
        payload: SendMessageRequest,
        caller_bearer_token: str | None,
    ) -> AsyncGenerator[str, None]:
        # Phase A: Short DB transaction to load state, persist user message, and bind MCP token
        mcp_token: str
        async with session_context(self._session_factory) as session:
            conv = (
                await session.execute(
                    select(Conversation)
                    .where(
                        Conversation.id == conversation_id,
                        Conversation.user_id == principal.user_id,
                    )
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if conv is None:
                raise ConversationNotFoundError()

            if payload.reference_id is not None:
                refs = (conv.state_metadata or {}).get("recommendation_refs")
                if (
                    not isinstance(refs, dict)
                    or refs.get("created_at") != payload.reference_id
                    or not resolve_reference(refs, 0)
                    or conv.agent_state != "RECOMMENDING"
                    or payload.explicit_confirm
                    or payload.explicit_decline
                    or (
                        explicit_add_reference(payload.content) is None
                        and explicit_menu_reference(payload.content) is None
                    )
                ):
                    raise ConflictError("These options have changed. Please search again.")
            await self._reconcile_placed_order(session, conv)
            extracted = extract_explicit_constraints(payload.content)
            if (
                extracted.clarification
                and "cannot verify sesame" in extracted.clarification.lower()
            ):
                cart_repo = CartRepository(session)
                await cart_repo.lock_user_row(principal.user_id)
                await IdentityRepository(session).record_unverified_allergens(
                    user_id=principal.user_id,
                    allergens=["sesame"],
                    now=datetime.now(UTC),
                )
                await cart_repo.invalidate_pending_confirmations(
                    user_id=principal.user_id, now=datetime.now(UTC)
                )
                conv.state_metadata = {
                    **(conv.state_metadata or {}),
                    "unverifiable_sesame": True,
                }
            if conv.agent_state == "AWAITING_CONFIRMATION" and (
                payload.explicit_decline or is_unambiguous_decline(payload.content)
            ):
                stored = self._secret_store.get(user_id=principal.user_id, conversation_id=conv.id)
                try:
                    cart_id = uuid.UUID(str((conv.state_metadata or {}).get("cart_id")))
                except (ValueError, TypeError) as exc:
                    raise ConfirmationInvalidError() from exc
                if stored is None or not stored.confirmation_id:
                    raise ConfirmationInvalidError()
                await CheckoutService(session=session, settings=self._settings).revoke_confirmation(
                    principal=principal, confirmation_id=stored.confirmation_id, cart_id=cart_id
                )
                conv.agent_state = "CART_EDITING"
                conv.state_metadata = {
                    "checkout_declined": True,
                    **(
                        {"unverifiable_sesame": True}
                        if (conv.state_metadata or {}).get("unverifiable_sesame")
                        else {}
                    ),
                }
            if conv.agent_state == "AWAITING_SECOND_APPROVAL" and (
                payload.explicit_decline or is_unambiguous_decline(payload.content)
            ):
                try:
                    decline_challenge_id = uuid.UUID(
                        str((conv.state_metadata or {}).get("challenge_id"))
                    )
                except (ValueError, TypeError):
                    decline_challenge_id = None
                if decline_challenge_id is not None:
                    try:
                        await CheckoutService(
                            session=session, settings=self._settings
                        ).decline_challenge(
                            principal=principal,
                            challenge_id=decline_challenge_id,
                        )
                    except ApprovalDeclinedError:
                        await session.rollback()
                        conv = (
                            await session.execute(
                                select(Conversation)
                                .where(
                                    Conversation.id == conversation_id,
                                    Conversation.user_id == principal.user_id,
                                )
                                .with_for_update()
                            )
                        ).scalar_one()

            native_approval_granted = False
            if (
                conv.agent_state == "AWAITING_SECOND_APPROVAL"
                and principal.credential_type == "supabase_jwt"
            ):
                try:
                    challenge_id = uuid.UUID(str((conv.state_metadata or {}).get("challenge_id")))
                except (ValueError, TypeError):
                    challenge_id = None
                if challenge_id is not None:
                    challenge = (
                        await session.execute(
                            select(AuthorizationChallenge).where(
                                AuthorizationChallenge.id == challenge_id,
                                AuthorizationChallenge.user_id == principal.user_id,
                            )
                        )
                    ).scalar_one_or_none()
                    stored = self._secret_store.get(
                        user_id=principal.user_id, conversation_id=conv.id
                    )
                    native_approval_granted = bool(
                        challenge
                        and stored
                        and stored.challenge_id == str(challenge_id)
                        and challenge.status == "approved"
                        and challenge.expires_at > datetime.now(UTC)
                    )
            self._recover_missing_confirmation(conv)
            profile = await IdentityRepository(session).get_profile(principal.user_id)
            cart_summary: dict[str, Any] | None = None
            effective_constraints: dict[str, Any] | None = None
            cart_repo_for_summary = CartRepository(session)
            active_cart = await cart_repo_for_summary.get_active_cart(principal.user_id)
            if active_cart is not None:
                order_constraint = await cart_repo_for_summary.get_order_constraint(
                    user_id=principal.user_id, cart_id=active_cart.id
                )
                if order_constraint is not None:
                    effective_constraints = {
                        "required_diet": order_constraint.required_diet,
                        "additional_allergens": list(order_constraint.additional_allergens or []),
                        "max_budget_paise": order_constraint.max_budget_paise,
                        "price_comparison": order_constraint.price_comparison,
                        "max_eta_minutes": order_constraint.max_eta_minutes,
                        "mandatory_restaurant_id": order_constraint.mandatory_restaurant_id,
                        "spice_preference": order_constraint.spice_preference,
                        "cuisine_preferences": list(order_constraint.cuisine_preferences or []),
                    }
                cart_items_with_cat = await cart_repo_for_summary.get_cart_items_with_catalogue(
                    active_cart.id
                )
                cart_summary = {
                    "cart_id": str(active_cart.id),
                    "cart_version": int(active_cart.version),
                    "restaurant_id": active_cart.restaurant_id,
                    "items": [
                        {
                            "item_id": str(ci.item.id),
                            "dish_id": ci.item.dish_id,
                            "dish_name": ci.dish_name,
                            "quantity": int(ci.item.quantity),
                        }
                        for ci in cart_items_with_cat
                    ],
                }
            history = list(
                (
                    await session.execute(
                        select(ConversationMessage)
                        .where(ConversationMessage.conversation_id == conv.id)
                        .order_by(ConversationMessage.sequence_number.asc())
                    )
                )
                .scalars()
                .all()
            )
            next_seq = (
                int(
                    (
                        await session.execute(
                            select(
                                func.coalesce(func.max(ConversationMessage.sequence_number), 0)
                            ).where(ConversationMessage.conversation_id == conv.id)
                        )
                    ).scalar_one()
                )
                + 1
            )
            if not conv.title and not history:
                conv.title = conversation_title(payload.content)
            session.add(
                ConversationMessage(
                    id=uuid.uuid4(),
                    conversation_id=conv.id,
                    role=MessageRole.USER.value,
                    content=payload.content,
                    sequence_number=next_seq,
                )
            )
            if (
                principal.credential_type in ("mcp_bearer", "eval_bearer")
                and caller_bearer_token is not None
            ):
                mcp_token = caller_bearer_token
            else:
                mcp_token = await self._mint_short_lived_mcp_token(
                    session=session,
                    principal=principal,
                )
            await session.commit()

            if (conv.state_metadata or {}).get("checkout_declined"):
                self._secret_store.clear(user_id=principal.user_id, conversation_id=conv.id)

        # Phase B: Execute turn outside DB transaction, streaming sanitized SSE events
        usage_sink: list[InferenceUsage] = []
        final_outcome: dict[str, Any] | None = None

        async def _emit() -> AsyncGenerator[str, None]:
            nonlocal final_outcome
            try:
                async for kind, body in self._orchestrator.run_turn(
                    principal=principal,
                    conversation=conv,
                    profile=profile,
                    history=history,
                    user_text=payload.content,
                    explicit_confirm=payload.explicit_confirm,
                    explicit_decline=payload.explicit_decline,
                    mcp_bearer_token=mcp_token,
                    usage_sink=usage_sink,
                    native_approval_granted=native_approval_granted,
                    cart_summary=cart_summary,
                    effective_constraints=effective_constraints,
                ):
                    if kind == "final":
                        final_outcome = body
                    else:
                        ev_type = str(body.get("event_type", "message"))
                        ev_id = str(body.get("event_id", ""))
                        data_json = json.dumps(body, separators=(",", ":"), default=str)
                        yield f"id: {ev_id}\nevent: {ev_type}\ndata: {data_json}\n\n"
            except Exception as exc:
                err_code = getattr(exc, "error_code", "STREAM_ERROR")
                err_msg = (
                    getattr(exc, "message", None)
                    or getattr(exc, "default_message", None)
                    or "Unable to complete assistant turn."
                )
                fail_body = {
                    "event_type": "turn_failed",
                    "payload": {"error_code": err_code, "message": err_msg},
                }
                fail_json = json.dumps(fail_body, separators=(",", ":"), default=str)
                yield f"event: turn_failed\ndata: {fail_json}\n\n"
            finally:
                # Phase C: Persist assistant reply, updated agent state, and inference usage
                if final_outcome is not None or usage_sink:
                    async with session_context(self._session_factory) as save_session:
                        conv_row = (
                            await save_session.execute(
                                select(Conversation)
                                .where(Conversation.id == conv.id)
                                .with_for_update()
                            )
                        ).scalar_one_or_none()
                        if conv_row is not None and final_outcome is not None:
                            conv_row.agent_state = str(final_outcome["agent_state"])
                            conv_row.state_metadata = final_outcome.get("state_metadata")
                            conv_row.turn_version += 1
                            max_seq = int(
                                (
                                    await save_session.execute(
                                        select(
                                            func.coalesce(
                                                func.max(ConversationMessage.sequence_number), 0
                                            )
                                        ).where(ConversationMessage.conversation_id == conv.id)
                                    )
                                ).scalar_one()
                            )
                            save_session.add(
                                ConversationMessage(
                                    id=uuid.uuid4(),
                                    conversation_id=conv.id,
                                    role=MessageRole.ASSISTANT.value,
                                    content=str(final_outcome["assistant_text"]),
                                    sequence_number=max_seq + 1,
                                )
                            )
                        for u in usage_sink:
                            save_session.add(u)
                        await save_session.commit()

        return _emit()
