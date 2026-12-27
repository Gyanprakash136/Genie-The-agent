"""Transactional service for checkout preview, hybrid approval, and atomic order placement."""

from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass
from dataclasses import replace as dc_replace
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.config import Settings
from app.infrastructure.database.enums import (
    ApprovalDecision,
    ApprovalStage,
    CartStatus,
    ChallengeStatus,
    PriceComparison,
)
from app.modules.cart.exceptions import (
    CartVersionConflictError,
    DishUnavailableError,
    PolicyViolationError,
    RestaurantClosedError,
)
from app.modules.cart.models import Cart, OrderConstraint
from app.modules.cart.repository import CartItemWithCatalogue, CartRepository
from app.modules.catalogue.models import Dish, Restaurant
from app.modules.checkout.approval import validate_challenge_transition, validate_stage_transition
from app.modules.checkout.confirmation import (
    compute_snapshot_fingerprint,
    generate_confirmation_secret,
    hash_confirmation_secret,
    requires_additional_approval,
)
from app.modules.checkout.exceptions import (
    ApprovalChallengeNotFoundError,
    ApprovalDeclinedError,
    ApprovalExpiredError,
    BudgetExceededError,
    CartEmptyError,
    CartNotActiveError,
    CheckoutPriceChangedError,
    ConfirmationAlreadyUsedError,
    ConfirmationExpiredError,
    ConfirmationInvalidatedError,
    ConfirmationInvalidError,
    EtaConstraintExceededError,
    OrderAlreadyPlacedError,
    SecondApprovalRequiredError,
)
from app.modules.checkout.repository import CheckoutRepository
from app.modules.checkout.schemas import (
    ApprovalChallengeResponse,
    ApprovalDecisionResponse,
    CheckoutEffectiveConstraints,
    CheckoutItemSnapshot,
    CheckoutPreviewRequest,
    CheckoutPreviewResponse,
    CheckoutReconcileResponse,
    PlaceOrderRequest,
)
from app.modules.identity.models import UserProfile
from app.modules.identity.repository import IdentityRepository
from app.modules.identity.schemas import AuthPrincipal
from app.modules.orders.models import Order
from app.modules.orders.repository import OrderRepository
from app.modules.orders.schemas import OrderItemResponse, OrderPlacedResponse
from app.modules.policy.constraints import resolve_effective_constraints
from app.modules.policy.eligibility import evaluate_dish_eligibility, is_price_within_limit
from app.modules.policy.schemas import EffectiveConstraints
from app.modules.search.distance import haversine_km
from app.modules.search.eta import (
    ResolvedLocation,
    estimate_eta,
    resolve_delivery_location,
    validate_delivery_serviceability,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class _EvaluatedCheckout:
    cart: Cart
    profile: UserProfile | None
    profile_version: int
    constraint: OrderConstraint
    effective: EffectiveConstraints
    restaurant_id: str
    restaurant_name: str
    rows: list[CartItemWithCatalogue]
    items_snapshot: list[dict[str, Any]]
    subtotal_paise: int
    total_paise: int
    estimated_eta_minutes: int
    is_eta_approximate: bool
    location: ResolvedLocation
    delivery_snapshot: dict[str, Any]
    snapshot_fingerprint: str
    requires_additional_approval: bool
    warnings: list[str]


class CheckoutService:
    """Authoritative checkout preview, high-value approval, and atomic order placement."""

    async def revoke_confirmation(
        self, *, principal: AuthPrincipal, confirmation_id: str, cart_id: uuid.UUID
    ) -> None:
        """Invalidate this customer's unconsumed confirmation in the caller's transaction."""
        await self._cart_repo.lock_user_row(principal.user_id)
        conf = await self._checkout_repo.get_confirmation_by_digest(
            hash_confirmation_secret(confirmation_id), for_update=True
        )
        if conf is None or conf.user_id != principal.user_id or conf.cart_id != cart_id:
            raise ConfirmationInvalidError()
        if conf.consumed_at is not None or conf.approval_stage == ApprovalStage.CONSUMED.value:
            raise ConfirmationAlreadyUsedError()
        if conf.invalidated_at is None:
            conf.invalidated_at = datetime.now(UTC)
            conf.approval_stage = ApprovalStage.INVALIDATED.value

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._cart_repo = CartRepository(session)
        self._identity_repo = IdentityRepository(session)
        self._checkout_repo = CheckoutRepository(session)
        self._order_repo = OrderRepository(session)

    async def _lock_catalogue_for_cart(
        self,
        *,
        restaurant_id: str,
        dish_ids: list[str],
    ) -> None:
        """Lock restaurant then dishes in deterministic ID order to prevent races/deadlocks."""
        await self._session.execute(
            select(Restaurant.id).where(Restaurant.id == restaurant_id).with_for_update()
        )
        if dish_ids:
            ordered_ids = sorted(set(dish_ids))
            await self._session.execute(
                select(Dish.id)
                .where(Dish.id.in_(ordered_ids))
                .order_by(Dish.id.asc())
                .with_for_update()
            )

    async def _evaluate_cart_for_checkout(
        self,
        *,
        principal: AuthPrincipal,
        cart: Cart,
        address_id: uuid.UUID | None,
        latitude: float | None,
        longitude: float | None,
        lock_catalogue: bool,
    ) -> _EvaluatedCheckout:
        if cart.status != CartStatus.ACTIVE.value:
            raise CartNotActiveError()
        if cart.restaurant_id is None:
            raise CartEmptyError()

        rows = await self._cart_repo.get_cart_items_with_catalogue(cart.id)
        if not rows:
            raise CartEmptyError()

        rows = sorted(rows, key=lambda r: r.item.dish_id)
        if lock_catalogue:
            await self._lock_catalogue_for_cart(
                restaurant_id=cart.restaurant_id,
                dish_ids=[r.item.dish_id for r in rows],
            )
            rows = sorted(
                await self._cart_repo.get_cart_items_with_catalogue(cart.id),
                key=lambda r: r.item.dish_id,
            )

        profile = await self._identity_repo.get_profile(principal.user_id)
        profile_version = profile.version if profile is not None else 1
        constraint = await self._cart_repo.get_or_create_order_constraint(
            user_id=principal.user_id,
            cart_id=cart.id,
        )
        effective = resolve_effective_constraints(
            profile=profile,
            order_constraint=constraint,
            request_diet=None,
            request_allergens=(),
            request_max_price_paise=None,
            request_price_comparison=PriceComparison.LTE,
            request_max_eta_minutes=None,
        )

        first = rows[0]
        if not first.restaurant_is_open:
            raise RestaurantClosedError(
                f"Restaurant '{first.restaurant_name}' is currently closed."
            )

        location = await resolve_delivery_location(
            session=self._session,
            principal=principal,
            profile=profile,
            requested_city=None,
            address_id=address_id,
            request_lat=latitude,
            request_lng=longitude,
        )

        dist_km = haversine_km(
            location.latitude,
            location.longitude,
            first.restaurant_lat,
            first.restaurant_lng,
        )
        max_prep = max(r.dish_prep_minutes for r in rows)
        eta = estimate_eta(
            straight_line_distance_km=dist_km,
            prep_time_minutes=max_prep,
            average_speed_kmh=self._settings.eta_average_speed_kmh,
            route_multiplier=self._settings.eta_route_multiplier,
            is_approximate=location.is_approximate,
        )
        validate_delivery_serviceability(
            location=location,
            restaurant_name=first.restaurant_name,
            restaurant_city=first.restaurant_city,
            eta_minutes=eta.delivery_eta_minutes,
        )

        if (
            effective.max_eta_minutes is not None
            and eta.delivery_eta_minutes > effective.max_eta_minutes
        ):
            raise EtaConstraintExceededError(
                f"Estimated delivery time ({eta.delivery_eta_minutes} min) exceeds "
                f"maximum ETA ({effective.max_eta_minutes} min).",
                details={
                    "estimated_eta_minutes": eta.delivery_eta_minutes,
                    "max_eta_minutes": effective.max_eta_minutes,
                },
            )

        items_snapshot: list[dict[str, Any]] = []
        subtotal_paise = 0
        warnings: list[str] = []

        for row in rows:
            if not row.dish_is_available:
                raise DishUnavailableError(f"Dish '{row.dish_name}' is currently unavailable.")

            elig = evaluate_dish_eligibility(
                restaurant_is_open=row.restaurant_is_open,
                dish_is_available=row.dish_is_available,
                dish_dietary_category=row.dish_dietary_category,
                dish_is_jain_friendly=row.dish_is_jain_friendly,
                dish_allergens=row.dish_allergens,
                dish_price_paise=row.current_price_paise,
                eta_minutes=eta.delivery_eta_minutes,
                constraints=dc_replace(effective, max_price_paise=None),
            )
            if not elig.is_eligible:
                raise PolicyViolationError(
                    elig.rejection_reason
                    or f"Dish '{row.dish_name}' violates active safety or policy constraints.",
                    details={
                        "dish_id": row.item.dish_id,
                        "dish_name": row.dish_name,
                        "rejection_code": elig.rejection_code,
                        "rejection_reason": elig.rejection_reason,
                        "allergen_conflicts": list(elig.allergen_conflicts),
                    },
                )

            if row.current_price_paise != row.item.unit_price_paise:
                warnings.append(
                    f"Price for '{row.dish_name}' updated from "
                    f"{row.item.unit_price_paise} to {row.current_price_paise} paise."
                )

            line_total = row.current_price_paise * row.item.quantity
            subtotal_paise += line_total
            items_snapshot.append(
                {
                    "dish_id": row.item.dish_id,
                    "dish_name": row.dish_name,
                    "dietary_category": row.dish_dietary_category,
                    "is_jain_friendly": row.dish_is_jain_friendly,
                    "allergens": list(row.dish_allergens)
                    if row.dish_allergens is not None
                    else None,
                    "unit_price_paise": row.current_price_paise,
                    "quantity": row.item.quantity,
                    "line_total_paise": line_total,
                }
            )

        if not is_price_within_limit(
            subtotal_paise,
            effective.max_price_paise,
            effective.price_comparison,
        ):
            raise BudgetExceededError(
                f"Order total ({subtotal_paise} paise) exceeds spending limit "
                f"({effective.max_price_paise} paise).",
                details={
                    "total_paise": subtotal_paise,
                    "max_budget_paise": effective.max_price_paise,
                    "price_comparison": effective.price_comparison,
                },
            )

        if (
            effective.default_budget_paise is not None
            and subtotal_paise > effective.default_budget_paise
        ):
            warnings.append(
                f"Order total ({subtotal_paise} paise) exceeds default profile budget "
                f"({effective.default_budget_paise} paise)."
            )

        delivery_loc_dict: dict[str, Any] = {
            "city": location.city,
            "latitude": location.latitude,
            "longitude": location.longitude,
            "source": location.source,
            "is_approximate": location.is_approximate,
            "address_id": str(location.address_id) if location.address_id else None,
        }
        effective_dict: dict[str, Any] = {
            "effective_diet": effective.effective_diet,
            "restricted_allergens": sorted(effective.restricted_allergens),
            "max_price_paise": effective.max_price_paise,
            "price_comparison": effective.price_comparison,
            "max_eta_minutes": effective.max_eta_minutes,
            "mandatory_restaurant_id": effective.mandatory_restaurant_id,
        }
        fingerprint = compute_snapshot_fingerprint(
            user_id=principal.user_id,
            cart_id=cart.id,
            cart_version=cart.version,
            restaurant_id=cart.restaurant_id,
            profile_version=profile_version,
            constraint_version=constraint.version,
            items=items_snapshot,
            total_paise=subtotal_paise,
            currency="INR",
            delivery_location=delivery_loc_dict,
            effective_restrictions=effective_dict,
        )
        delivery_snapshot = {
            **delivery_loc_dict,
            "estimated_eta_minutes": eta.delivery_eta_minutes,
            "snapshot_fingerprint": fingerprint,
            "effective_constraints": effective_dict,
        }

        return _EvaluatedCheckout(
            cart=cart,
            profile=profile,
            profile_version=profile_version,
            constraint=constraint,
            effective=effective,
            restaurant_id=cart.restaurant_id,
            restaurant_name=first.restaurant_name,
            rows=rows,
            items_snapshot=items_snapshot,
            subtotal_paise=subtotal_paise,
            total_paise=subtotal_paise,
            estimated_eta_minutes=eta.delivery_eta_minutes,
            is_eta_approximate=eta.is_approximate,
            location=location,
            delivery_snapshot=delivery_snapshot,
            snapshot_fingerprint=fingerprint,
            requires_additional_approval=requires_additional_approval(subtotal_paise),
            warnings=warnings,
        )

    async def preview_order(
        self,
        *,
        principal: AuthPrincipal,
        payload: CheckoutPreviewRequest,
        request_id: str | None = None,
    ) -> CheckoutPreviewResponse:
        await self._cart_repo.lock_user_row(principal.user_id)
        cart = await self._cart_repo.get_active_cart(principal.user_id, for_update=True)
        if cart is None:
            raise CartEmptyError()

        evaluated = await self._evaluate_cart_for_checkout(
            principal=principal,
            cart=cart,
            address_id=payload.address_id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            lock_catalogue=False,
        )

        now = datetime.now(UTC)
        expires_at = now + timedelta(seconds=self._settings.checkout_confirmation_ttl_seconds)
        raw_secret = generate_confirmation_secret()
        digest = hash_confirmation_secret(raw_secret)

        conf = await self._checkout_repo.create_confirmation(
            confirmation_digest=digest,
            user_id=principal.user_id,
            cart_id=cart.id,
            restaurant_id=evaluated.restaurant_id,
            cart_version=cart.version,
            profile_version=evaluated.profile_version,
            constraint_version=evaluated.constraint.version,
            delivery_snapshot=evaluated.delivery_snapshot,
            items_snapshot=evaluated.items_snapshot,
            total_paise=evaluated.total_paise,
            approval_stage=ApprovalStage.INITIAL_PENDING,
            expires_at=expires_at,
        )

        await self._checkout_repo.record_audit_log(
            actor_user_id=principal.user_id,
            action="checkout.preview",
            resource_type="checkout_confirmation",
            resource_id=str(conf.id),
            request_id=request_id,
            metadata={
                "cart_id": str(cart.id),
                "total_paise": evaluated.total_paise,
                "requires_additional_approval": evaluated.requires_additional_approval,
            },
        )
        await self._session.commit()

        return CheckoutPreviewResponse(
            cart_id=cart.id,
            cart_version=cart.version,
            restaurant_id=evaluated.restaurant_id,
            restaurant_name=evaluated.restaurant_name,
            items=[CheckoutItemSnapshot(**item) for item in evaluated.items_snapshot],
            subtotal_paise=evaluated.subtotal_paise,
            total_paise=evaluated.total_paise,
            estimated_eta_minutes=evaluated.estimated_eta_minutes,
            is_eta_approximate=evaluated.is_eta_approximate,
            delivery_location_source=evaluated.location.source,
            delivery_city=evaluated.location.city,
            delivery_address_id=(
                evaluated.location.address_id
                if principal.credential_type == "supabase_jwt"
                else None
            ),
            effective_constraints=CheckoutEffectiveConstraints(
                effective_diet=evaluated.effective.effective_diet,
                restricted_allergens=sorted(evaluated.effective.restricted_allergens),
                max_budget_paise=evaluated.effective.max_price_paise,
                price_comparison=evaluated.effective.price_comparison,
                max_eta_minutes=evaluated.effective.max_eta_minutes,
                mandatory_restaurant_id=evaluated.effective.mandatory_restaurant_id,
            ),
            warnings=evaluated.warnings,
            confirmation_id=raw_secret,
            confirmation_expires_at=expires_at,
            requires_additional_approval=evaluated.requires_additional_approval,
            approval_stage=ApprovalStage.INITIAL_PENDING.value,
            snapshot_fingerprint=evaluated.snapshot_fingerprint,
        )

    async def place_order(
        self,
        *,
        principal: AuthPrincipal,
        payload: PlaceOrderRequest,
        request_id: str | None = None,
    ) -> OrderPlacedResponse:
        await self._cart_repo.lock_user_row(principal.user_id)
        digest = hash_confirmation_secret(payload.confirmation_id)
        conf = await self._checkout_repo.get_confirmation_by_digest(digest, for_update=True)
        if conf is None or conf.user_id != principal.user_id:
            raise ConfirmationInvalidError()

        now = datetime.now(UTC)

        if conf.approval_stage == ApprovalStage.CONSUMED.value or conf.consumed_at is not None:
            existing_order = await self._order_repo.get_by_confirmation_id(
                confirmation_id=conf.id,
                user_id=principal.user_id,
            )
            if existing_order is not None:
                raise OrderAlreadyPlacedError(
                    details={
                        "order_id": str(existing_order.id),
                        "order_number": existing_order.order_number,
                        "status": existing_order.status,
                    }
                )
            raise ConfirmationAlreadyUsedError()

        if (
            conf.approval_stage == ApprovalStage.INVALIDATED.value
            or conf.invalidated_at is not None
        ):
            challenge = await self._checkout_repo.get_challenge_for_confirmation(
                conf.id, for_update=False
            )
            if challenge is not None and challenge.status == ChallengeStatus.REJECTED.value:
                raise ApprovalDeclinedError()
            raise ConfirmationInvalidatedError()

        if conf.approval_stage == ApprovalStage.EXPIRED.value or conf.expires_at <= now:
            raise ConfirmationExpiredError()

        if conf.approval_stage == ApprovalStage.SECOND_APPROVAL_REQUIRED.value:
            existing_challenge_id = conf.delivery_snapshot.get("challenge_id")
            raise SecondApprovalRequiredError(
                "Additional confirmation was already requested for this checkout. "
                "Use the issued second confirmation credential or generate a fresh preview.",
                details={
                    "challenge_id": existing_challenge_id,
                    "second_confirmation_id": None,
                    "total_paise": conf.total_paise,
                    "currency": "INR",
                    "requires_additional_approval": True,
                },
            )

        cart = await self._cart_repo.get_active_cart(principal.user_id, for_update=True)
        if cart is None or cart.id != conf.cart_id:
            existing_cart_order = await self._order_repo.get_by_cart_id(
                cart_id=conf.cart_id,
                user_id=principal.user_id,
            )
            if existing_cart_order is not None:
                raise OrderAlreadyPlacedError(
                    details={
                        "order_id": str(existing_cart_order.id),
                        "order_number": existing_cart_order.order_number,
                        "status": existing_cart_order.status,
                    }
                )
            raise CartNotActiveError()

        if cart.restaurant_id != conf.restaurant_id:
            raise ConfirmationInvalidatedError(
                "Cart restaurant no longer matches the checkout preview."
            )

        if cart.version != conf.cart_version:
            raise CartVersionConflictError(
                "Cart changed since preview; please generate a fresh preview."
            )

        raw_source = conf.delivery_snapshot.get("source")
        raw_address_id = conf.delivery_snapshot.get("address_id")
        if raw_source in ("default_address", "explicit_address") and not raw_address_id:
            raise ConfirmationInvalidatedError(
                "Saved delivery address is missing from checkout confirmation; "
                "please generate a fresh preview."
            )
        address_id = (
            uuid.UUID(str(raw_address_id))
            if raw_address_id and raw_source == "explicit_address"
            else None
        )
        raw_lat = conf.delivery_snapshot.get("latitude")
        raw_lng = conf.delivery_snapshot.get("longitude")
        req_lat = (
            float(raw_lat)
            if conf.delivery_snapshot.get("source") == "request_coordinates"
            and isinstance(raw_lat, (int, float))
            else None
        )
        req_lng = (
            float(raw_lng)
            if conf.delivery_snapshot.get("source") == "request_coordinates"
            and isinstance(raw_lng, (int, float))
            else None
        )

        evaluated = await self._evaluate_cart_for_checkout(
            principal=principal,
            cart=cart,
            address_id=address_id,
            latitude=req_lat,
            longitude=req_lng,
            lock_catalogue=True,
        )

        if (
            evaluated.profile_version != conf.profile_version
            or evaluated.constraint.version != conf.constraint_version
        ):
            raise ConfirmationInvalidatedError(
                "Profile or order constraints changed since preview; "
                "please generate a fresh preview."
            )

        preview_prices = {
            str(item["dish_id"]): int(str(item["unit_price_paise"])) for item in conf.items_snapshot
        }
        current_prices = {
            str(item["dish_id"]): int(item["unit_price_paise"]) for item in evaluated.items_snapshot
        }
        if preview_prices != current_prices or evaluated.total_paise != conf.total_paise:
            raise CheckoutPriceChangedError()

        if evaluated.snapshot_fingerprint != conf.delivery_snapshot.get("snapshot_fingerprint"):
            raise ConfirmationInvalidatedError(
                "Checkout state changed since preview; please generate a fresh preview."
            )

        is_high_value = requires_additional_approval(evaluated.total_paise)
        if is_high_value and conf.approval_stage in (
            ApprovalStage.INITIAL_PENDING.value,
            ApprovalStage.FIRST_APPROVED.value,
        ):
            validate_stage_transition(conf.approval_stage, ApprovalStage.SECOND_APPROVAL_REQUIRED)
            conf.approval_stage = ApprovalStage.SECOND_APPROVAL_REQUIRED.value

            await self._checkout_repo.record_approval_event(
                confirmation_id=conf.id,
                challenge_id=None,
                actor_user_id=principal.user_id,
                approval_source="checkout_place",
                approval_stage=ApprovalStage.FIRST_APPROVED,
                decision=ApprovalDecision.APPROVED.value,
            )

            challenge_expires_at = now + timedelta(
                seconds=self._settings.checkout_challenge_ttl_seconds
            )
            raw_second_secret = generate_confirmation_secret()
            second_digest = hash_confirmation_secret(raw_second_secret)
            second_conf = await self._checkout_repo.create_confirmation(
                confirmation_digest=second_digest,
                user_id=principal.user_id,
                cart_id=cart.id,
                restaurant_id=evaluated.restaurant_id,
                cart_version=cart.version,
                profile_version=evaluated.profile_version,
                constraint_version=evaluated.constraint.version,
                delivery_snapshot=evaluated.delivery_snapshot,
                items_snapshot=evaluated.items_snapshot,
                total_paise=evaluated.total_paise,
                approval_stage=ApprovalStage.SECOND_APPROVED,
                expires_at=challenge_expires_at,
            )
            challenge = await self._checkout_repo.create_challenge(
                confirmation_id=second_conf.id,
                user_id=principal.user_id,
                challenge_purpose="high_value_order",
                approval_stage=ApprovalStage.SECOND_APPROVAL_REQUIRED,
                expires_at=challenge_expires_at,
            )
            conf.delivery_snapshot = {
                **conf.delivery_snapshot,
                "challenge_id": str(challenge.id),
            }
            await self._checkout_repo.create_high_value_notification(
                user_id=principal.user_id,
                challenge_id=challenge.id,
                restaurant_name=evaluated.restaurant_name,
                total_paise=evaluated.total_paise,
            )
            await self._checkout_repo.record_audit_log(
                actor_user_id=principal.user_id,
                action="checkout.high_value_challenge_created",
                resource_type="authorization_challenge",
                resource_id=str(challenge.id),
                request_id=request_id,
                metadata={
                    "cart_id": str(cart.id),
                    "total_paise": evaluated.total_paise,
                },
            )
            await self._session.commit()

            raise SecondApprovalRequiredError(
                details={
                    "challenge_id": str(challenge.id),
                    "challenge_status": challenge.status,
                    "second_confirmation_id": raw_second_secret,
                    "second_confirmation_expires_at": challenge_expires_at.isoformat(),
                    "total_paise": evaluated.total_paise,
                    "currency": "INR",
                    "approval_review_url": f"/checkout/approvals/{challenge.id}",
                    "requires_additional_approval": True,
                }
            )

        if is_high_value:
            if conf.approval_stage != ApprovalStage.SECOND_APPROVED.value:
                raise SecondApprovalRequiredError()
            challenge = await self._checkout_repo.get_challenge_for_confirmation(
                conf.id, for_update=True
            )
            if challenge is None:
                raise ConfirmationInvalidError()
            if challenge.status == ChallengeStatus.REJECTED.value:
                raise ApprovalDeclinedError()
            if challenge.status == ChallengeStatus.EXPIRED.value or challenge.expires_at <= now:
                raise ApprovalExpiredError()
            if challenge.status == ChallengeStatus.INVALIDATED.value:
                raise ConfirmationInvalidatedError()
            if challenge.status == ChallengeStatus.PENDING.value:
                challenge.status = ChallengeStatus.APPROVED.value
                challenge.resolved_at = now
                await self._checkout_repo.record_approval_event(
                    confirmation_id=conf.id,
                    challenge_id=challenge.id,
                    actor_user_id=principal.user_id,
                    approval_source=(
                        "web_checkout"
                        if principal.credential_type == "supabase_jwt"
                        else "mcp_second_confirmation"
                    ),
                    approval_stage=ApprovalStage.SECOND_APPROVED,
                    decision=ApprovalDecision.APPROVED.value,
                )
        else:
            validate_stage_transition(conf.approval_stage, ApprovalStage.CONSUMED)
            await self._checkout_repo.record_approval_event(
                confirmation_id=conf.id,
                challenge_id=None,
                actor_user_id=principal.user_id,
                approval_source="checkout_place",
                approval_stage=ApprovalStage.FIRST_APPROVED,
                decision=ApprovalDecision.APPROVED.value,
            )

        order_number = f"TWG-{now.strftime('%Y%m%d')}-{secrets.token_hex(4).upper()}"
        first_transition_at = now + timedelta(seconds=self._settings.sim_placed_to_accepted_seconds)
        first_transition_at = now + timedelta(seconds=self._settings.sim_placed_to_accepted_seconds)
        order, order_items = await self._order_repo.create_order_atomic(
            order_number=order_number,
            user_id=principal.user_id,
            restaurant_id=evaluated.restaurant_id,
            cart_id=cart.id,
            checkout_confirmation_id=conf.id,
            subtotal_paise=evaluated.subtotal_paise,
            delivery_fee_paise=0,
            total_paise=evaluated.total_paise,
            delivery_snapshot=evaluated.delivery_snapshot,
            estimated_eta_minutes=evaluated.estimated_eta_minutes,
            next_transition_at=first_transition_at,
            items=evaluated.items_snapshot,
            event_source="checkout_place",
            outbox_payload={
                "cart_id": str(cart.id),
                "estimated_eta_minutes": evaluated.estimated_eta_minutes,
                "payment_mode": "simulated",
            },
        )

        conf.approval_stage = ApprovalStage.CONSUMED.value
        conf.consumed_at = now
        await self._checkout_repo.invalidate_other_confirmations(
            user_id=principal.user_id,
            cart_id=cart.id,
            exclude_confirmation_id=conf.id,
            now=now,
        )
        await self._checkout_repo.mark_cart_checked_out(cart)
        await self._checkout_repo.record_audit_log(
            actor_user_id=principal.user_id,
            action="order.placed",
            resource_type="order",
            resource_id=str(order.id),
            request_id=request_id,
            metadata={
                "order_number": order.order_number,
                "restaurant_id": order.restaurant_id,
                "total_paise": order.total_paise,
            },
        )
        await self._session.commit()

        return OrderPlacedResponse(
            order_id=order.id,
            order_number=order.order_number,
            status=order.status,
            restaurant_id=order.restaurant_id,
            restaurant_name=evaluated.restaurant_name,
            items=[
                OrderItemResponse(
                    item_id=oi.id,
                    dish_id=oi.dish_id,
                    dish_name=oi.dish_name_snapshot,
                    dietary_category=oi.dietary_category_snapshot,
                    is_jain_friendly=oi.is_jain_friendly_snapshot,
                    allergens=oi.allergens_snapshot,
                    unit_price_paise=oi.unit_price_paise,
                    quantity=oi.quantity,
                    line_total_paise=oi.line_total_paise,
                )
                for oi in order_items
            ],
            subtotal_paise=order.subtotal_paise,
            delivery_fee_paise=order.delivery_fee_paise,
            total_paise=order.total_paise,
            estimated_eta_minutes=order.estimated_eta_minutes,
            delivery_city=evaluated.location.city,
            delivery_location_source=evaluated.location.source,
            created_at=order.created_at,
        )

    async def get_approval_challenge(
        self,
        *,
        principal: AuthPrincipal,
        challenge_id: uuid.UUID,
    ) -> ApprovalChallengeResponse:
        challenge = await self._checkout_repo.get_challenge_by_id(challenge_id, for_update=False)
        if challenge is None or challenge.user_id != principal.user_id:
            raise ApprovalChallengeNotFoundError()
        conf = await self._checkout_repo.get_confirmation_by_id(
            challenge.confirmation_id, for_update=False
        )
        if conf is None:
            raise ApprovalChallengeNotFoundError()
        header = await self._cart_repo.get_restaurant_header(conf.restaurant_id)
        restaurant_name = header[0] if header is not None else conf.restaurant_id
        effective_status = (
            ChallengeStatus.EXPIRED.value
            if challenge.status == ChallengeStatus.PENDING.value
            and challenge.expires_at <= datetime.now(UTC)
            else challenge.status
        )
        return ApprovalChallengeResponse(
            challenge_id=challenge.id,
            confirmation_id=conf.id,
            restaurant_id=conf.restaurant_id,
            restaurant_name=restaurant_name,
            items=[CheckoutItemSnapshot(**item) for item in conf.items_snapshot],
            total_paise=conf.total_paise,
            status=effective_status,
            approval_stage=conf.approval_stage,
            expires_at=challenge.expires_at,
            resolved_at=challenge.resolved_at,
            created_at=challenge.created_at,
        )

    async def approve_challenge(
        self,
        *,
        principal: AuthPrincipal,
        challenge_id: uuid.UUID,
        request_id: str | None = None,
    ) -> ApprovalDecisionResponse:
        await self._cart_repo.lock_user_row(principal.user_id)
        challenge = await self._checkout_repo.get_challenge_by_id(challenge_id, for_update=True)
        if challenge is None or challenge.user_id != principal.user_id:
            raise ApprovalChallengeNotFoundError()

        now = datetime.now(UTC)
        if challenge.status == ChallengeStatus.PENDING.value and challenge.expires_at <= now:
            challenge.status = ChallengeStatus.EXPIRED.value
            challenge.resolved_at = now
            await self._session.commit()
            raise ApprovalExpiredError()

        validate_challenge_transition(challenge.status, ChallengeStatus.APPROVED)

        conf = await self._checkout_repo.get_confirmation_by_id(
            challenge.confirmation_id, for_update=True
        )
        if conf is None or conf.invalidated_at is not None:
            raise ConfirmationInvalidatedError()
        if conf.consumed_at is not None:
            raise ConfirmationAlreadyUsedError()
        if conf.expires_at <= now:
            raise ConfirmationExpiredError()

        challenge.status = ChallengeStatus.APPROVED.value
        challenge.resolved_at = now
        conf.approval_stage = ApprovalStage.SECOND_APPROVED.value

        await self._checkout_repo.record_approval_event(
            confirmation_id=conf.id,
            challenge_id=challenge.id,
            actor_user_id=principal.user_id,
            approval_source="native_genie_web",
            approval_stage=ApprovalStage.SECOND_APPROVED,
            decision=ApprovalDecision.APPROVED.value,
        )
        await self._checkout_repo.record_audit_log(
            actor_user_id=principal.user_id,
            action="checkout.challenge_approved",
            resource_type="authorization_challenge",
            resource_id=str(challenge.id),
            request_id=request_id,
        )
        await self._session.commit()

        return ApprovalDecisionResponse(
            challenge_id=challenge.id,
            confirmation_id=conf.id,
            status=challenge.status,
            approval_stage=conf.approval_stage,
            resolved_at=now,
            message="High-value order approval recorded.",
        )

    async def decline_challenge(
        self,
        *,
        principal: AuthPrincipal,
        challenge_id: uuid.UUID,
        request_id: str | None = None,
    ) -> ApprovalDecisionResponse:
        await self._cart_repo.lock_user_row(principal.user_id)
        challenge = await self._checkout_repo.get_challenge_by_id(challenge_id, for_update=True)
        if challenge is None or challenge.user_id != principal.user_id:
            raise ApprovalChallengeNotFoundError()

        now = datetime.now(UTC)
        validate_challenge_transition(challenge.status, ChallengeStatus.REJECTED)

        conf = await self._checkout_repo.get_confirmation_by_id(
            challenge.confirmation_id, for_update=True
        )
        if conf is None:
            raise ApprovalChallengeNotFoundError()

        if conf.consumed_at is not None:
            raise ConfirmationAlreadyUsedError()

        challenge.status = ChallengeStatus.REJECTED.value
        challenge.resolved_at = now
        if conf.consumed_at is None and conf.invalidated_at is None:
            conf.approval_stage = ApprovalStage.INVALIDATED.value
            conf.invalidated_at = now

        await self._checkout_repo.record_approval_event(
            confirmation_id=conf.id,
            challenge_id=challenge.id,
            actor_user_id=principal.user_id,
            approval_source="native_genie_web",
            approval_stage=ApprovalStage.SECOND_APPROVAL_REQUIRED,
            decision=ApprovalDecision.REJECTED.value,
        )
        await self._checkout_repo.record_audit_log(
            actor_user_id=principal.user_id,
            action="checkout.challenge_declined",
            resource_type="authorization_challenge",
            resource_id=str(challenge.id),
            request_id=request_id,
        )
        await self._session.commit()

        return ApprovalDecisionResponse(
            challenge_id=challenge.id,
            confirmation_id=conf.id,
            status=challenge.status,
            approval_stage=conf.approval_stage,
            resolved_at=now,
            message="High-value order approval declined.",
        )

    async def reconcile_confirmation(
        self,
        *,
        principal: AuthPrincipal,
        confirmation_id: str,
    ) -> CheckoutReconcileResponse:
        """Check whether an order was committed for this exact confirmation credential."""
        conf = await self._checkout_repo.get_confirmation_by_digest(
            hash_confirmation_secret(confirmation_id),
            for_update=False,
        )
        if conf is None or conf.user_id != principal.user_id:
            return CheckoutReconcileResponse(status="not_placed")
        stmt = select(Order).where(
            Order.checkout_confirmation_id == conf.id,
            Order.user_id == principal.user_id,
        )
        order = (await self._session.execute(stmt)).scalar_one_or_none()
        if order is None:
            return CheckoutReconcileResponse(status="not_placed")
        return CheckoutReconcileResponse(
            status="placed",
            order_id=order.id,
            order_number=order.order_number,
        )
