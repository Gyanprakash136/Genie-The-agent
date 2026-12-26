"""Application service for authentication, identity sync, profiles, addresses, and tokens."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from app.core.config import Settings
from app.core.exceptions import ResourceNotFoundError
from app.infrastructure.database.enums import (
    AccountStatus,
    AccountType,
    DietType,
    TokenType,
    UserRole,
)
from app.modules.identity.exceptions import (
    AccountSuspendedError,
    InvalidTokenError,
    TokenExpiredError,
    TokenRevokedError,
)
from app.modules.identity.models import AccessToken, Address, User, UserProfile
from app.modules.identity.repository import IdentityRepository
from app.modules.identity.schemas import (
    COMMERCE_CUSTOMER_SCOPES,
    WEB_CUSTOMER_EXTRA_SCOPES,
    AddressCreateRequest,
    AddressResponse,
    AddressUpdateRequest,
    AuthPrincipal,
    EvalTokenRequest,
    McpTokenCreateRequest,
    McpTokenCreateResponse,
    McpTokenMetadataResponse,
    MeResponse,
    ProfileResponse,
    ProfileUpdateRequest,
    ResolveUnverifiedAllergensRequest,
    inr_to_paise,
)
from app.modules.identity.supabase_auth import SupabaseJWTVerifier
from app.modules.identity.token_service import generate_opaque_token, hash_token
from sqlalchemy.ext.asyncio import AsyncSession


def _user_to_web_principal(user: User) -> AuthPrincipal:
    if user.account_status != AccountStatus.ACTIVE.value:
        raise AccountSuspendedError()
    scopes = frozenset((*COMMERCE_CUSTOMER_SCOPES, *WEB_CUSTOMER_EXTRA_SCOPES))
    return AuthPrincipal(
        user_id=user.id,
        supabase_user_id=user.supabase_user_id,
        account_type=AccountType(user.account_type),
        account_status=AccountStatus(user.account_status),
        role=UserRole(user.role),
        credential_type="supabase_jwt",
        scopes=scopes,
        token_id=None,
    )


def _profile_to_response(profile: UserProfile) -> ProfileResponse:
    return ProfileResponse(
        user_id=profile.user_id,
        diet=DietType(profile.diet),
        restricted_allergens=list(profile.restricted_allergens),
        unverified_allergens=list(getattr(profile, "unverified_allergens", []) or []),
        default_budget_paise=profile.default_budget_paise,
        city=profile.city,
        version=profile.version,
        profile_completed=bool(profile.city),
        updated_at=profile.updated_at,
    )


def _address_to_response(address: Address) -> AddressResponse:
    return AddressResponse(
        id=address.id,
        label=address.label,
        address_line_1=address.address_line_1,
        address_line_2=address.address_line_2,
        landmark=address.landmark,
        city=address.city,
        postal_code=address.postal_code,
        latitude=float(address.latitude),
        longitude=float(address.longitude),
        is_default=address.is_default,
        created_at=address.created_at,
        updated_at=address.updated_at,
    )


class IdentityService:
    """Transactional identity, profile, address, and bearer-token service."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        jwt_verifier: SupabaseJWTVerifier,
    ) -> None:
        self._session = session
        self._settings = settings
        self._jwt_verifier = jwt_verifier
        self._repo = IdentityRepository(session)

    async def authenticate_supabase_jwt(
        self,
        raw_jwt: str,
        *,
        request_id: str | None,
    ) -> AuthPrincipal:
        """Verify Supabase JWT outside DB locks, then synchronize internal user."""
        claims = await self._jwt_verifier.verify_token(raw_jwt)

        user, created = await self._repo.get_or_create_registered_user(claims.subject)
        if created:
            await self._repo.record_audit_log(
                actor_user_id=user.id,
                action="registered_user_provisioned",
                resource_type="user",
                resource_id=str(user.id),
                request_id=request_id,
                redacted_metadata={"account_type": AccountType.REGISTERED.value},
            )
            await self._session.commit()

        return _user_to_web_principal(user)

    async def authenticate_opaque_token(
        self,
        raw_token: str,
        *,
        allowed_types: tuple[TokenType, ...] = (TokenType.MCP_BEARER, TokenType.EVAL_BEARER),
    ) -> AuthPrincipal:
        """Validate an opaque MCP or evaluation bearer token against PostgreSQL."""
        digest = hash_token(raw_token)
        found = await self._repo.get_token_with_user_by_digest(digest)
        if found is None:
            raise InvalidTokenError()

        token_row, user = found
        if token_row.token_type not in {t.value for t in allowed_types}:
            raise InvalidTokenError("Token type is not permitted for this resource.")
        if token_row.revoked_at is not None:
            raise TokenRevokedError()

        now = datetime.now(UTC)
        if token_row.expires_at <= now:
            raise TokenExpiredError()
        if user.account_status != AccountStatus.ACTIVE.value:
            raise AccountSuspendedError()

        cred_type: Literal["eval_bearer", "mcp_bearer"] = (
            "eval_bearer" if token_row.token_type == TokenType.EVAL_BEARER.value else "mcp_bearer"
        )
        return AuthPrincipal(
            user_id=user.id,
            supabase_user_id=user.supabase_user_id,
            account_type=AccountType(user.account_type),
            account_status=AccountStatus(user.account_status),
            role=UserRole(user.role),
            credential_type=cred_type,
            scopes=frozenset(token_row.scopes),
            token_id=token_row.id,
        )

    async def create_evaluation_session(
        self,
        payload: EvalTokenRequest,
        *,
        request_id: str | None,
    ) -> str:
        """Atomically create an isolated evaluation user, profile, and bearer token."""
        user = await self._repo.create_evaluation_user()
        budget_paise = inr_to_paise(payload.budget) if payload.budget is not None else None

        await self._repo.upsert_profile(
            user_id=user.id,
            diet=payload.diet.value,
            restricted_allergens=payload.allergens,
            default_budget_paise=budget_paise,
            city=payload.city,
        )

        raw_token = generate_opaque_token(TokenType.EVAL_BEARER)
        expires_at = datetime.now(UTC) + timedelta(hours=self._settings.eval_token_ttl_hours)
        token_row = await self._repo.create_access_token(
            user_id=user.id,
            token_digest=hash_token(raw_token),
            token_type=TokenType.EVAL_BEARER,
            label="evaluation-session",
            scopes=list(COMMERCE_CUSTOMER_SCOPES),
            expires_at=expires_at,
        )

        await self._repo.record_audit_log(
            actor_user_id=user.id,
            action="eval_account_created",
            resource_type="access_token",
            resource_id=str(token_row.id),
            request_id=request_id,
            redacted_metadata={"city": payload.city, "diet": payload.diet.value},
        )
        await self._session.commit()
        return raw_token

    async def get_me(self, principal: AuthPrincipal) -> MeResponse:
        profile = await self._repo.get_profile(principal.user_id)
        profile_resp = _profile_to_response(profile) if profile is not None else None
        return MeResponse(
            user_id=principal.user_id,
            account_type=principal.account_type,
            account_status=principal.account_status,
            role=principal.role,
            credential_type=principal.credential_type,
            scopes=sorted(principal.scopes),
            profile_completed=profile_resp.profile_completed if profile_resp else False,
            profile=profile_resp,
        )

    async def get_profile(self, principal: AuthPrincipal) -> ProfileResponse:
        profile = await self._repo.get_profile(principal.user_id)
        if profile is None:
            raise ResourceNotFoundError("Customer profile has not been initialized yet.")
        return _profile_to_response(profile)

    async def update_profile(
        self,
        principal: AuthPrincipal,
        payload: ProfileUpdateRequest,
        *,
        request_id: str | None,
    ) -> ProfileResponse:
        now = datetime.now(UTC)
        profile = await self._repo.upsert_profile(
            user_id=principal.user_id,
            diet=payload.diet.value,
            restricted_allergens=payload.restricted_allergens,
            default_budget_paise=payload.default_budget_paise,
            city=payload.city,
        )
        invalidated = await self._repo.invalidate_pending_confirmations(
            user_id=principal.user_id,
            now=now,
        )
        await self._repo.record_audit_log(
            actor_user_id=principal.user_id,
            action="profile_updated",
            resource_type="user_profile",
            resource_id=str(principal.user_id),
            request_id=request_id,
            redacted_metadata={
                "profile_version": profile.version,
                "invalidated_confirmations": invalidated,
            },
        )
        await self._session.commit()
        await self._session.refresh(profile)
        return _profile_to_response(profile)

    async def resolve_unverified_allergens(
        self,
        principal: AuthPrincipal,
        payload: ResolveUnverifiedAllergensRequest,
        *,
        request_id: str | None,
    ) -> ProfileResponse:
        if payload.allergens is None and not payload.confirm_clear:
            raise ValueError("Provide allergens to resolve or set confirm_clear=true.")
        profile = await self._repo.resolve_unverified_allergens(
            user_id=principal.user_id,
            allergens=payload.allergens,
            confirm_clear=payload.confirm_clear,
        )
        if profile is None:
            raise ResourceNotFoundError("User profile not found.")
        await self._repo.record_audit_log(
            actor_user_id=principal.user_id,
            action="unverified_allergens_resolved",
            resource_type="user_profile",
            resource_id=str(principal.user_id),
            request_id=request_id,
            redacted_metadata={
                "profile_version": profile.version,
                "remaining_unverified_allergens": list(profile.unverified_allergens),
            },
        )
        await self._session.commit()
        await self._session.refresh(profile)
        return _profile_to_response(profile)

    async def list_addresses(self, principal: AuthPrincipal) -> list[AddressResponse]:
        rows = await self._repo.list_addresses(principal.user_id)
        return [_address_to_response(row) for row in rows]

    async def create_address(
        self,
        principal: AuthPrincipal,
        payload: AddressCreateRequest,
        *,
        request_id: str | None,
    ) -> AddressResponse:
        now = datetime.now(UTC)
        if payload.is_default:
            await self._repo.clear_default_addresses(principal.user_id)

        address = Address(
            id=uuid.uuid4(),
            user_id=principal.user_id,
            label=payload.label.strip(),
            address_line_1=payload.address_line_1.strip(),
            address_line_2=payload.address_line_2.strip() if payload.address_line_2 else None,
            landmark=payload.landmark.strip() if payload.landmark else None,
            city=payload.city,
            postal_code=payload.postal_code.strip() if payload.postal_code else None,
            latitude=payload.latitude,
            longitude=payload.longitude,
            is_default=payload.is_default,
        )
        await self._repo.create_address(address)
        await self._repo.invalidate_pending_confirmations(user_id=principal.user_id, now=now)
        await self._repo.record_audit_log(
            actor_user_id=principal.user_id,
            action="address_created",
            resource_type="address",
            resource_id=str(address.id),
            request_id=request_id,
            redacted_metadata={"city": address.city, "is_default": address.is_default},
        )
        await self._session.commit()
        await self._session.refresh(address)
        return _address_to_response(address)

    async def update_address(
        self,
        principal: AuthPrincipal,
        address_id: uuid.UUID,
        payload: AddressUpdateRequest,
        *,
        request_id: str | None,
    ) -> AddressResponse:
        now = datetime.now(UTC)
        address = await self._repo.get_address_for_user(
            address_id=address_id,
            user_id=principal.user_id,
            for_update=True,
        )
        if address is None:
            raise ResourceNotFoundError("Address not found.")

        if payload.is_default is True and not address.is_default:
            await self._repo.clear_default_addresses(principal.user_id)

        if payload.label is not None:
            address.label = payload.label.strip()
        if payload.address_line_1 is not None:
            address.address_line_1 = payload.address_line_1.strip()
        if payload.address_line_2 is not None:
            address.address_line_2 = payload.address_line_2.strip() or None
        if payload.landmark is not None:
            address.landmark = payload.landmark.strip() or None
        if payload.city is not None:
            address.city = payload.city
        if payload.postal_code is not None:
            address.postal_code = payload.postal_code.strip() or None
        if payload.latitude is not None:
            address.latitude = payload.latitude
        if payload.longitude is not None:
            address.longitude = payload.longitude
        if payload.is_default is not None:
            address.is_default = payload.is_default

        await self._repo.invalidate_pending_confirmations(user_id=principal.user_id, now=now)
        await self._repo.record_audit_log(
            actor_user_id=principal.user_id,
            action="address_updated",
            resource_type="address",
            resource_id=str(address.id),
            request_id=request_id,
            redacted_metadata={"city": address.city, "is_default": address.is_default},
        )
        await self._session.commit()
        await self._session.refresh(address)
        return _address_to_response(address)

    async def delete_address(
        self,
        principal: AuthPrincipal,
        address_id: uuid.UUID,
        *,
        request_id: str | None,
    ) -> None:
        now = datetime.now(UTC)
        address = await self._repo.get_address_for_user(
            address_id=address_id,
            user_id=principal.user_id,
            for_update=True,
        )
        if address is None:
            raise ResourceNotFoundError("Address not found.")

        await self._repo.delete_address(address)
        await self._repo.invalidate_pending_confirmations(user_id=principal.user_id, now=now)
        await self._repo.record_audit_log(
            actor_user_id=principal.user_id,
            action="address_deleted",
            resource_type="address",
            resource_id=str(address_id),
            request_id=request_id,
        )
        await self._session.commit()

    async def create_mcp_token(
        self,
        principal: AuthPrincipal,
        payload: McpTokenCreateRequest,
        *,
        request_id: str | None,
    ) -> McpTokenCreateResponse:
        scopes = payload.scopes if payload.scopes is not None else list(COMMERCE_CUSTOMER_SCOPES)
        raw_token = generate_opaque_token(TokenType.MCP_BEARER)
        expires_at = datetime.now(UTC) + timedelta(days=self._settings.mcp_token_ttl_days)
        token_row = await self._repo.create_access_token(
            user_id=principal.user_id,
            token_digest=hash_token(raw_token),
            token_type=TokenType.MCP_BEARER,
            label=payload.label.strip() if payload.label else None,
            scopes=scopes,
            expires_at=expires_at,
        )
        await self._repo.record_audit_log(
            actor_user_id=principal.user_id,
            action="mcp_token_issued",
            resource_type="access_token",
            resource_id=str(token_row.id),
            request_id=request_id,
            redacted_metadata={"scopes": scopes},
        )
        await self._session.commit()
        await self._session.refresh(token_row)
        return McpTokenCreateResponse(
            id=token_row.id,
            label=token_row.label,
            scopes=list(token_row.scopes),
            expires_at=token_row.expires_at,
            created_at=token_row.created_at,
            token=raw_token,
        )

    async def list_mcp_tokens(self, principal: AuthPrincipal) -> list[McpTokenMetadataResponse]:
        rows: list[AccessToken] = await self._repo.list_tokens_for_user(principal.user_id)
        return [
            McpTokenMetadataResponse(
                id=row.id,
                label=row.label,
                token_type=row.token_type,
                scopes=list(row.scopes),
                expires_at=row.expires_at,
                revoked_at=row.revoked_at,
                created_at=row.created_at,
            )
            for row in rows
        ]

    async def revoke_mcp_token(
        self,
        principal: AuthPrincipal,
        token_id: uuid.UUID,
        *,
        request_id: str | None,
    ) -> None:
        token_row = await self._repo.get_token_for_user(
            token_id=token_id,
            user_id=principal.user_id,
        )
        if token_row is None:
            raise ResourceNotFoundError("Token not found.")

        if token_row.revoked_at is None:
            token_row.revoked_at = datetime.now(UTC)
            await self._repo.record_audit_log(
                actor_user_id=principal.user_id,
                action="mcp_token_revoked",
                resource_type="access_token",
                resource_id=str(token_id),
                request_id=request_id,
            )
            await self._session.commit()
