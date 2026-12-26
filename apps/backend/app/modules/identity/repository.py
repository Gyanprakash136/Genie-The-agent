"""Database repository for identity, profiles, addresses, tokens, and audit logs."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.infrastructure.database.enums import (
    AccountStatus,
    AccountType,
    ApprovalStage,
    MembershipStatus,
    TokenType,
    UserRole,
)
from app.modules.checkout.models import CheckoutConfirmation
from app.modules.identity.models import (
    AccessToken,
    Address,
    RestaurantMembership,
    User,
    UserProfile,
)
from app.modules.security.models import AuditLog
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession


class IdentityRepository:
    """Data-access layer for identity entities. Never commits transactions directly."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        return await self._session.get(User, user_id)

    async def get_user_by_supabase_id(self, supabase_user_id: uuid.UUID) -> User | None:
        stmt = select(User).where(User.supabase_user_id == supabase_user_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_or_create_registered_user(
        self,
        supabase_user_id: uuid.UUID,
    ) -> tuple[User, bool]:
        """Atomically insert or fetch a registered customer account."""
        insert_stmt = (
            pg_insert(User)
            .values(
                id=uuid.uuid4(),
                supabase_user_id=supabase_user_id,
                account_type=AccountType.REGISTERED.value,
                account_status=AccountStatus.ACTIVE.value,
                role=UserRole.CUSTOMER.value,
            )
            .on_conflict_do_nothing(index_elements=["supabase_user_id"])
            .returning(User.id)
        )
        res = await self._session.execute(insert_stmt)
        inserted_id = res.scalar_one_or_none()
        created = inserted_id is not None

        user = await self.get_user_by_supabase_id(supabase_user_id)
        if user is None:
            raise RuntimeError("Failed to resolve registered user after upsert.")
        return user, created

    async def create_evaluation_user(self) -> User:
        user = User(
            id=uuid.uuid4(),
            supabase_user_id=None,
            account_type=AccountType.EVALUATION.value,
            account_status=AccountStatus.ACTIVE.value,
            role=UserRole.CUSTOMER.value,
        )
        self._session.add(user)
        await self._session.flush()
        return user

    async def get_profile(self, user_id: uuid.UUID) -> UserProfile | None:
        return await self._session.get(UserProfile, user_id)

    async def upsert_profile(
        self,
        *,
        user_id: uuid.UUID,
        diet: str,
        restricted_allergens: list[str],
        default_budget_paise: int | None,
        city: str,
    ) -> UserProfile:
        stmt = select(UserProfile).where(UserProfile.user_id == user_id).with_for_update()
        res = await self._session.execute(stmt)
        profile = res.scalar_one_or_none()

        if profile is None:
            profile = UserProfile(
                user_id=user_id,
                diet=diet,
                restricted_allergens=restricted_allergens,
                default_budget_paise=default_budget_paise,
                city=city,
                version=1,
            )
            self._session.add(profile)
        else:
            profile.diet = diet
            profile.restricted_allergens = restricted_allergens
            profile.default_budget_paise = default_budget_paise
            profile.city = city
            profile.version += 1

        await self._session.flush()
        return profile

    async def lock_user_row(self, user_id: uuid.UUID) -> None:
        await self._session.execute(select(User.id).where(User.id == user_id).with_for_update())

    async def record_unverified_allergens(
        self,
        *,
        user_id: uuid.UUID,
        allergens: list[str],
        now: datetime,
    ) -> UserProfile | None:
        cleaned = [a.strip().lower() for a in allergens if a and a.strip()]
        if not cleaned:
            return await self.get_profile(user_id)
        await self.lock_user_row(user_id)
        stmt = select(UserProfile).where(UserProfile.user_id == user_id).with_for_update()
        profile = (await self._session.execute(stmt)).scalar_one_or_none()
        if profile is None:
            return None
        merged = sorted(set(profile.unverified_allergens or []) | set(cleaned))
        if merged != list(profile.unverified_allergens or []):
            profile.unverified_allergens = merged
            profile.version += 1
        await self.invalidate_pending_confirmations(user_id=user_id, now=now)
        await self._session.flush()
        return profile

    async def resolve_unverified_allergens(
        self,
        *,
        user_id: uuid.UUID,
        allergens: list[str] | None,
        confirm_clear: bool,
    ) -> UserProfile | None:
        await self.lock_user_row(user_id)
        stmt = select(UserProfile).where(UserProfile.user_id == user_id).with_for_update()
        profile = (await self._session.execute(stmt)).scalar_one_or_none()
        if profile is None:
            return None
        current = list(profile.unverified_allergens or [])
        if allergens is not None:
            to_remove = {a.strip().lower() for a in allergens if a and a.strip()}
            updated = [a for a in current if a not in to_remove]
        elif confirm_clear:
            updated = []
        else:
            updated = current
        if updated != current:
            profile.unverified_allergens = updated
            profile.version += 1
        await self._session.flush()
        return profile

    async def invalidate_pending_confirmations(
        self,
        *,
        user_id: uuid.UUID,
        now: datetime,
    ) -> int:
        stmt = (
            update(CheckoutConfirmation)
            .where(
                CheckoutConfirmation.user_id == user_id,
                CheckoutConfirmation.consumed_at.is_(None),
                CheckoutConfirmation.invalidated_at.is_(None),
                CheckoutConfirmation.approval_stage.in_(
                    [
                        ApprovalStage.INITIAL_PENDING.value,
                        ApprovalStage.FIRST_APPROVED.value,
                        ApprovalStage.SECOND_APPROVAL_REQUIRED.value,
                        ApprovalStage.SECOND_APPROVED.value,
                    ]
                ),
            )
            .values(
                approval_stage=ApprovalStage.INVALIDATED.value,
                invalidated_at=now,
            )
        )
        res = await self._session.execute(stmt)
        return int(res.rowcount or 0)  # type: ignore[attr-defined]

    async def list_addresses(self, user_id: uuid.UUID) -> list[Address]:
        stmt = (
            select(Address)
            .where(Address.user_id == user_id)
            .order_by(Address.is_default.desc(), Address.created_at.desc())
        )
        res = await self._session.execute(stmt)
        return list(res.scalars().all())

    async def get_address_for_user(
        self,
        *,
        address_id: uuid.UUID,
        user_id: uuid.UUID,
        for_update: bool = False,
    ) -> Address | None:
        stmt = select(Address).where(Address.id == address_id, Address.user_id == user_id)
        if for_update:
            stmt = stmt.with_for_update()
        res = await self._session.execute(stmt)
        return res.scalar_one_or_none()

    async def clear_default_addresses(self, user_id: uuid.UUID) -> None:
        # Lock existing default rows in deterministic order to avoid concurrent default swaps
        lock_stmt = (
            select(Address.id)
            .where(Address.user_id == user_id, Address.is_default.is_(True))
            .with_for_update()
        )
        await self._session.execute(lock_stmt)
        stmt = (
            update(Address)
            .where(Address.user_id == user_id, Address.is_default.is_(True))
            .values(is_default=False)
        )
        await self._session.execute(stmt)

    async def create_address(self, address: Address) -> Address:
        self._session.add(address)
        await self._session.flush()
        return address

    async def delete_address(self, address: Address) -> None:
        await self._session.delete(address)
        await self._session.flush()

    async def create_access_token(
        self,
        *,
        user_id: uuid.UUID,
        token_digest: str,
        token_type: TokenType,
        label: str | None,
        scopes: list[str],
        expires_at: datetime,
    ) -> AccessToken:
        token = AccessToken(
            id=uuid.uuid4(),
            user_id=user_id,
            token_digest=token_digest,
            token_type=token_type.value,
            label=label,
            scopes=scopes,
            expires_at=expires_at,
        )
        self._session.add(token)
        await self._session.flush()
        return token

    async def get_token_with_user_by_digest(
        self,
        token_digest: str,
    ) -> tuple[AccessToken, User] | None:
        stmt = (
            select(AccessToken, User)
            .join(User, AccessToken.user_id == User.id)
            .where(AccessToken.token_digest == token_digest)
        )
        res = await self._session.execute(stmt)
        row = res.first()
        if row is None:
            return None
        return row[0], row[1]

    async def list_tokens_for_user(self, user_id: uuid.UUID) -> list[AccessToken]:
        stmt = (
            select(AccessToken)
            .where(AccessToken.user_id == user_id)
            .order_by(AccessToken.created_at.desc())
        )
        res = await self._session.execute(stmt)
        return list(res.scalars().all())

    async def get_token_for_user(
        self,
        *,
        token_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> AccessToken | None:
        stmt = (
            select(AccessToken)
            .where(AccessToken.id == token_id, AccessToken.user_id == user_id)
            .with_for_update()
        )
        res = await self._session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_active_restaurant_membership(
        self,
        *,
        user_id: uuid.UUID,
        restaurant_id: str,
    ) -> RestaurantMembership | None:
        stmt = select(RestaurantMembership).where(
            RestaurantMembership.user_id == user_id,
            RestaurantMembership.restaurant_id == restaurant_id,
            RestaurantMembership.status == MembershipStatus.ACTIVE.value,
        )
        res = await self._session.execute(stmt)
        return res.scalar_one_or_none()

    async def record_audit_log(
        self,
        *,
        actor_user_id: uuid.UUID | None,
        action: str,
        resource_type: str,
        resource_id: str,
        request_id: str | None,
        redacted_metadata: dict[str, object] | None = None,
    ) -> None:
        entry = AuditLog(
            id=uuid.uuid4(),
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            request_id=request_id,
            redacted_metadata=redacted_metadata,
        )
        self._session.add(entry)
        await self._session.flush()
