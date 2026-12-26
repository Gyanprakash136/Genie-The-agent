"""PostgreSQL repository for checkout confirmations, challenges, approvals, and notifications."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.infrastructure.database.enums import ApprovalStage, CartStatus
from app.infrastructure.events.models import Notification
from app.modules.cart.models import Cart
from app.modules.checkout.models import (
    ApprovalEvent,
    AuthorizationChallenge,
    CheckoutConfirmation,
)
from app.modules.security.models import AuditLog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession


class CheckoutRepository:
    """Data-access layer for checkout confirmations and high-value approval challenges."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_confirmation_by_digest(
        self,
        confirmation_digest: str,
        *,
        for_update: bool = True,
    ) -> CheckoutConfirmation | None:
        stmt = select(CheckoutConfirmation).where(
            CheckoutConfirmation.confirmation_digest == confirmation_digest
        )
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_confirmation_by_id(
        self,
        confirmation_id: uuid.UUID,
        *,
        for_update: bool = True,
    ) -> CheckoutConfirmation | None:
        stmt = select(CheckoutConfirmation).where(CheckoutConfirmation.id == confirmation_id)
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def create_confirmation(
        self,
        *,
        confirmation_digest: str,
        user_id: uuid.UUID,
        cart_id: uuid.UUID,
        restaurant_id: str,
        cart_version: int,
        profile_version: int,
        constraint_version: int,
        delivery_snapshot: dict[str, Any],
        items_snapshot: list[dict[str, Any]],
        total_paise: int,
        approval_stage: ApprovalStage,
        expires_at: datetime,
    ) -> CheckoutConfirmation:
        conf = CheckoutConfirmation(
            id=uuid.uuid4(),
            confirmation_digest=confirmation_digest,
            user_id=user_id,
            cart_id=cart_id,
            restaurant_id=restaurant_id,
            cart_version=cart_version,
            profile_version=profile_version,
            constraint_version=constraint_version,
            delivery_snapshot=delivery_snapshot,
            items_snapshot=items_snapshot,
            total_paise=total_paise,
            approval_stage=approval_stage.value,
            expires_at=expires_at,
        )
        self._session.add(conf)
        await self._session.flush()
        return conf

    async def get_challenge_by_id(
        self,
        challenge_id: uuid.UUID,
        *,
        for_update: bool = True,
    ) -> AuthorizationChallenge | None:
        stmt = select(AuthorizationChallenge).where(AuthorizationChallenge.id == challenge_id)
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_challenge_for_confirmation(
        self,
        confirmation_id: uuid.UUID,
        *,
        for_update: bool = True,
    ) -> AuthorizationChallenge | None:
        stmt = select(AuthorizationChallenge).where(
            AuthorizationChallenge.confirmation_id == confirmation_id
        )
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def create_challenge(
        self,
        *,
        confirmation_id: uuid.UUID,
        user_id: uuid.UUID,
        challenge_purpose: str,
        approval_stage: ApprovalStage,
        expires_at: datetime,
    ) -> AuthorizationChallenge:
        challenge = AuthorizationChallenge(
            id=uuid.uuid4(),
            confirmation_id=confirmation_id,
            user_id=user_id,
            challenge_purpose=challenge_purpose,
            approval_stage=approval_stage.value,
            challenge_digest=None,
            expires_at=expires_at,
        )
        self._session.add(challenge)
        await self._session.flush()
        return challenge

    async def record_approval_event(
        self,
        *,
        confirmation_id: uuid.UUID,
        challenge_id: uuid.UUID | None,
        actor_user_id: uuid.UUID,
        approval_source: str,
        approval_stage: ApprovalStage,
        decision: str,
    ) -> ApprovalEvent:
        event = ApprovalEvent(
            id=uuid.uuid4(),
            confirmation_id=confirmation_id,
            challenge_id=challenge_id,
            actor_user_id=actor_user_id,
            approval_source=approval_source,
            approval_stage=approval_stage.value,
            decision=decision,
        )
        self._session.add(event)
        await self._session.flush()
        return event

    async def create_high_value_notification(
        self,
        *,
        user_id: uuid.UUID,
        challenge_id: uuid.UUID,
        restaurant_name: str,
        total_paise: int,
    ) -> Notification:
        amount_inr = f"{total_paise / 100:.2f}"
        notif = Notification(
            id=uuid.uuid4(),
            user_id=user_id,
            notification_type="high_value_approval_required",
            resource_type="authorization_challenge",
            resource_id=str(challenge_id),
            title="Additional confirmation required for your order",
            body=(
                f"Your order from {restaurant_name} totals INR {amount_inr}. "
                f"Please review and approve at /checkout/approvals/{challenge_id}."
            ),
        )
        self._session.add(notif)
        await self._session.flush()
        return notif

    async def record_audit_log(
        self,
        *,
        actor_user_id: uuid.UUID,
        action: str,
        resource_type: str,
        resource_id: str,
        request_id: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self._session.add(
            AuditLog(
                id=uuid.uuid4(),
                actor_user_id=actor_user_id,
                action=action,
                resource_type=resource_type,
                resource_id=resource_id,
                request_id=request_id,
                redacted_metadata=metadata,
            )
        )
        await self._session.flush()

    async def invalidate_other_confirmations(
        self,
        *,
        user_id: uuid.UUID,
        cart_id: uuid.UUID,
        exclude_confirmation_id: uuid.UUID,
        now: datetime,
    ) -> int:
        stmt = (
            update(CheckoutConfirmation)
            .where(
                CheckoutConfirmation.user_id == user_id,
                CheckoutConfirmation.cart_id == cart_id,
                CheckoutConfirmation.id != exclude_confirmation_id,
                CheckoutConfirmation.consumed_at.is_(None),
                CheckoutConfirmation.invalidated_at.is_(None),
            )
            .values(
                approval_stage=ApprovalStage.INVALIDATED.value,
                invalidated_at=now,
            )
        )
        res = await self._session.execute(stmt)
        return int(res.rowcount or 0)  # type: ignore[attr-defined]

    async def mark_cart_checked_out(self, cart: Cart) -> None:
        cart.status = CartStatus.CHECKED_OUT.value
        cart.version += 1
        await self._session.flush()
