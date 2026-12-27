"""Transactional service for persistent order constraints and cart management."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import replace as dc_replace
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.config import Settings
from app.core.exceptions import ValidationError
from app.infrastructure.database.enums import DietType, PriceComparison
from app.modules.cart.exceptions import (
    CartItemNotFoundError,
    CartRestaurantConflictError,
    CartVersionConflictError,
    DishNotFoundError,
    DishUnavailableError,
    IdempotencyConflictError,
    InvalidConstraintError,
    InvalidQuantityError,
    PolicyViolationError,
    RestaurantClosedError,
)
from app.modules.cart.models import Cart, CartItem, OrderConstraint
from app.modules.cart.repository import CartRepository
from app.modules.cart.schemas import (
    HIGH_VALUE_THRESHOLD_PAISE,
    AddToCartRequest,
    CartItemView,
    CartViewResponse,
    OrderConstraintsView,
    SetOrderConstraintsRequest,
    UpdateCartItemRequest,
)
from app.modules.identity.repository import IdentityRepository
from app.modules.identity.schemas import AuthPrincipal
from app.modules.policy.constraints import resolve_effective_constraints
from app.modules.policy.dietary import merge_diets
from app.modules.policy.eligibility import evaluate_dish_eligibility, is_price_within_limit
from app.modules.policy.schemas import EffectiveConstraints
from app.modules.search.distance import haversine_km
from app.modules.search.eta import (
    ResolvedLocation,
    estimate_eta,
    resolve_delivery_location,
    validate_delivery_serviceability,
)
from sqlalchemy.ext.asyncio import AsyncSession


def _canonical_digest(payload: dict[str, Any]) -> str:
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _constraints_to_view(
    constraint: OrderConstraint,
    effective: EffectiveConstraints,
) -> OrderConstraintsView:
    return OrderConstraintsView(
        constraint_id=constraint.id,
        cart_id=constraint.cart_id,
        version=constraint.version,
        effective_diet=effective.effective_diet,
        effective_allergens=sorted(effective.restricted_allergens),
        max_budget_paise=effective.max_price_paise,
        price_comparison=effective.price_comparison,
        max_eta_minutes=effective.max_eta_minutes,
        mandatory_restaurant_id=effective.mandatory_restaurant_id,
        spice_preference=effective.spice_preference,
        cuisine_preferences=list(effective.cuisine_preferences),
        diet_loosening_blocked=effective.diet_loosening_blocked,
        unverified_allergens=list(effective.unverified_allergens),
        updated_at=constraint.updated_at,
    )


class CartService:
    """Authoritative transactional cart and constraint service."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._repo = CartRepository(session)
        self._identity_repo = IdentityRepository(session)

    async def _check_idempotency(
        self,
        *,
        user_id: uuid.UUID,
        operation: str,
        idempotency_key: str | None,
        request_digest: str,
    ) -> dict[str, object] | None:
        if idempotency_key is None:
            return None
        existing = await self._repo.get_idempotency_record(
            user_id=user_id,
            operation=operation,
            idempotency_key=idempotency_key,
        )
        if existing is None:
            return None
        if existing.request_digest != request_digest:
            raise IdempotencyConflictError()
        return existing.response_body

    async def _store_idempotency(
        self,
        *,
        user_id: uuid.UUID,
        operation: str,
        idempotency_key: str | None,
        request_digest: str,
        response_status: int,
        response_body: dict[str, object],
    ) -> None:
        if idempotency_key is None:
            return
        await self._repo.save_idempotency_record(
            user_id=user_id,
            operation=operation,
            idempotency_key=idempotency_key,
            request_digest=request_digest,
            response_status=response_status,
            response_body=response_body,
            expires_at=datetime.now(UTC) + timedelta(hours=24),
        )

    async def _build_cart_view(
        self,
        *,
        principal: AuthPrincipal,
        cart: Cart | None,
        constraint: OrderConstraint | None,
        effective: EffectiveConstraints,
    ) -> CartViewResponse:
        profile = await self._identity_repo.get_profile(principal.user_id)
        constraints_view = (
            _constraints_to_view(constraint, effective) if constraint is not None else None
        )

        if cart is None:
            return CartViewResponse(
                cart_id=None,
                cart_version=0,
                status="empty",
                restaurant_id=None,
                restaurant_name=None,
                restaurant_is_open=None,
                items=[],
                subtotal_paise=0,
                total_paise=0,
                requires_additional_approval=False,
                is_valid_for_checkout=False,
                invalid_item_ids=[],
                exceeds_default_budget=False,
                estimated_eta_minutes=None,
                is_eta_approximate=None,
                location_source=None,
                effective_constraints=constraints_view,
                warnings=[],
            )

        rows = await self._repo.get_cart_items_with_catalogue(cart.id)
        warnings: list[str] = []
        if effective.diet_loosening_blocked:
            warnings.append("Requested diet was stricter/overridden by persistent profile diet.")

        if not rows:
            rest_name: str | None = None
            rest_open: bool | None = None
            if cart.restaurant_id is not None:
                header = await self._repo.get_restaurant_header(cart.restaurant_id)
                if header is not None:
                    rest_name, rest_open, _, _ = header
            return CartViewResponse(
                cart_id=cart.id,
                cart_version=cart.version,
                status=cart.status,
                restaurant_id=cart.restaurant_id,
                restaurant_name=rest_name,
                restaurant_is_open=rest_open,
                items=[],
                subtotal_paise=0,
                total_paise=0,
                requires_additional_approval=False,
                is_valid_for_checkout=False,
                invalid_item_ids=[],
                exceeds_default_budget=False,
                estimated_eta_minutes=None,
                is_eta_approximate=None,
                location_source=None,
                effective_constraints=constraints_view,
                warnings=warnings,
            )

        first = rows[0]
        location: ResolvedLocation | None = None
        cart_eta_minutes: int | None = None
        is_eta_approx: bool | None = None
        loc_source: str | None = None
        serviceable = True

        if profile is not None and profile.city:
            location = await resolve_delivery_location(
                session=self._session,
                principal=principal,
                profile=profile,
                requested_city=None,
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
            cart_eta_minutes = eta.delivery_eta_minutes
            is_eta_approx = eta.is_approximate
            loc_source = location.source
            try:
                validate_delivery_serviceability(
                    location=location,
                    restaurant_name=first.restaurant_name,
                    restaurant_city=first.restaurant_city,
                    eta_minutes=cart_eta_minutes,
                )
            except ValidationError as exc:
                serviceable = False
                warnings.append(exc.message)

        item_views: list[CartItemView] = []
        invalid_ids: list[uuid.UUID] = []
        subtotal_paise = 0

        for row in rows:
            line_total = row.current_price_paise * row.item.quantity
            subtotal_paise += line_total
            price_changed = row.current_price_paise != row.item.unit_price_paise
            if price_changed:
                warnings.append(
                    f"Price for '{row.dish_name}' changed from "
                    f"{row.item.unit_price_paise} to {row.current_price_paise} paise."
                )

            elig = evaluate_dish_eligibility(
                restaurant_is_open=row.restaurant_is_open,
                dish_is_available=row.dish_is_available,
                dish_dietary_category=row.dish_dietary_category,
                dish_is_jain_friendly=row.dish_is_jain_friendly,
                dish_allergens=row.dish_allergens,
                dish_price_paise=row.current_price_paise,
                eta_minutes=cart_eta_minutes,
                constraints=dc_replace(effective, max_price_paise=None),
            )
            if not elig.is_eligible:
                invalid_ids.append(row.item.id)

            item_views.append(
                CartItemView(
                    item_id=row.item.id,
                    dish_id=row.item.dish_id,
                    dish_name=row.dish_name,
                    quantity=row.item.quantity,
                    cart_unit_price_paise=row.item.unit_price_paise,
                    current_unit_price_paise=row.current_price_paise,
                    price_changed=price_changed,
                    line_total_paise=line_total,
                    prep_time_minutes=row.dish_prep_minutes,
                    is_eligible=elig.is_eligible,
                    rejection_code=elig.rejection_code,
                    rejection_reason=elig.rejection_reason,
                )
            )

        total_paise = subtotal_paise
        budget_ok = is_price_within_limit(
            total_paise,
            effective.max_price_paise,
            effective.price_comparison,
        )
        if not budget_ok:
            warnings.append("Cart total exceeds explicit order spending limit.")

        exceeds_default = (
            effective.default_budget_paise is not None
            and total_paise > effective.default_budget_paise
        )
        if exceeds_default:
            warnings.append("Cart total exceeds your default profile budget.")

        requires_additional_approval = total_paise > HIGH_VALUE_THRESHOLD_PAISE
        is_valid = len(invalid_ids) == 0 and budget_ok and serviceable and len(item_views) > 0

        return CartViewResponse(
            cart_id=cart.id,
            cart_version=cart.version,
            status=cart.status,
            restaurant_id=cart.restaurant_id,
            restaurant_name=first.restaurant_name,
            restaurant_is_open=first.restaurant_is_open,
            items=item_views,
            subtotal_paise=subtotal_paise,
            total_paise=total_paise,
            requires_additional_approval=requires_additional_approval,
            is_valid_for_checkout=is_valid,
            invalid_item_ids=invalid_ids,
            exceeds_default_budget=exceeds_default,
            estimated_eta_minutes=cart_eta_minutes,
            is_eta_approximate=is_eta_approx,
            location_source=loc_source,
            effective_constraints=constraints_view,
            warnings=warnings,
        )

    async def view_cart(self, principal: AuthPrincipal) -> CartViewResponse:
        cart = await self._repo.get_active_cart(principal.user_id, for_update=False)
        constraint = (
            await self._repo.get_order_constraint(
                user_id=principal.user_id,
                cart_id=cart.id,
                for_update=False,
            )
            if cart is not None
            else None
        )
        profile = await self._identity_repo.get_profile(principal.user_id)
        effective = resolve_effective_constraints(profile=profile, order_constraint=constraint)
        return await self._build_cart_view(
            principal=principal,
            cart=cart,
            constraint=constraint,
            effective=effective,
        )

    async def get_order_constraints(self, principal: AuthPrincipal) -> OrderConstraintsView | None:
        cart = await self._repo.get_active_cart(principal.user_id, for_update=False)
        if cart is None:
            return None
        constraint = await self._repo.get_order_constraint(
            user_id=principal.user_id,
            cart_id=cart.id,
            for_update=False,
        )
        if constraint is None:
            return None
        profile = await self._identity_repo.get_profile(principal.user_id)
        effective = resolve_effective_constraints(profile=profile, order_constraint=constraint)
        return _constraints_to_view(constraint, effective)

    async def set_order_constraints(
        self,
        *,
        principal: AuthPrincipal,
        payload: SetOrderConstraintsRequest,
        request_id: str | None,
    ) -> CartViewResponse:
        req_digest = _canonical_digest(payload.model_dump(exclude={"idempotency_key"}))
        await self._repo.lock_user_row(principal.user_id)

        replayed = await self._check_idempotency(
            user_id=principal.user_id,
            operation="set_order_constraints",
            idempotency_key=payload.idempotency_key,
            request_digest=req_digest,
        )
        if replayed is not None:
            return CartViewResponse.model_validate(replayed)

        cart = await self._repo.get_or_create_active_cart(principal.user_id, for_update=True)
        constraint = await self._repo.get_or_create_order_constraint(
            user_id=principal.user_id,
            cart_id=cart.id,
            for_update=True,
        )
        profile = await self._identity_repo.get_profile(principal.user_id)
        now = datetime.now(UTC)
        changed = False
        previous_budget = constraint.max_budget_paise

        if payload.additional_allergens is not None:
            merged_allergens = sorted(
                set(constraint.additional_allergens) | set(payload.additional_allergens)
            )
            if merged_allergens != list(constraint.additional_allergens):
                constraint.additional_allergens = merged_allergens
                changed = True

        if payload.required_diet is not None:
            base_diet = (
                DietType(constraint.required_diet)
                if constraint.required_diet is not None
                else (DietType(profile.diet) if profile is not None else DietType.NONVEG)
            )
            merged_diet, blocked = merge_diets(base_diet, payload.required_diet)
            if blocked:
                raise PolicyViolationError(
                    "Cannot loosen persistent dietary restriction in order constraints.",
                    error_code="DIETARY_CONFLICT",
                )
            if constraint.required_diet != merged_diet.value:
                constraint.required_diet = merged_diet.value
                changed = True

        if payload.max_budget_paise is not None:
            if (
                constraint.max_budget_paise is not None
                and payload.max_budget_paise > constraint.max_budget_paise
                and not payload.allow_budget_loosening
            ):
                raise InvalidConstraintError(
                    "Increasing an explicit spending limit requires explicit approval.",
                    details={
                        "current_budget_paise": constraint.max_budget_paise,
                        "requested_budget_paise": payload.max_budget_paise,
                    },
                )
            if constraint.max_budget_paise != payload.max_budget_paise:
                constraint.max_budget_paise = payload.max_budget_paise
                changed = True

        if payload.price_comparison is not None:
            if (
                constraint.price_comparison == PriceComparison.LT.value
                and payload.price_comparison == PriceComparison.LTE
                and previous_budget is not None
                and (
                    payload.max_budget_paise is None or payload.max_budget_paise >= previous_budget
                )
                and not payload.allow_budget_loosening
            ):
                raise InvalidConstraintError(
                    "Relaxing an exclusive spending limit requires explicit approval."
                )
            if constraint.price_comparison != payload.price_comparison.value:
                constraint.price_comparison = payload.price_comparison.value
                changed = True

        if payload.max_eta_minutes is not None:
            if (
                constraint.max_eta_minutes is not None
                and payload.max_eta_minutes > constraint.max_eta_minutes
                and not payload.allow_eta_loosening
            ):
                raise InvalidConstraintError(
                    "Increasing an explicit delivery ETA limit requires explicit approval.",
                    details={
                        "current_max_eta_minutes": constraint.max_eta_minutes,
                        "requested_max_eta_minutes": payload.max_eta_minutes,
                    },
                )
            if constraint.max_eta_minutes != payload.max_eta_minutes:
                constraint.max_eta_minutes = payload.max_eta_minutes
                changed = True

        if payload.mandatory_restaurant_id is not None:
            if constraint.mandatory_restaurant_id != payload.mandatory_restaurant_id:
                constraint.mandatory_restaurant_id = payload.mandatory_restaurant_id
                changed = True

        if payload.spice_preference is not None:
            if constraint.spice_preference != payload.spice_preference:
                constraint.spice_preference = payload.spice_preference
                changed = True

        if payload.cuisine_preferences is not None:
            cleaned_cuisines = [c.strip() for c in payload.cuisine_preferences if c.strip()]
            if list(constraint.cuisine_preferences) != cleaned_cuisines:
                constraint.cuisine_preferences = cleaned_cuisines
                changed = True

        if changed:
            constraint.version += 1
            cart.version += 1
            await self._repo.invalidate_pending_confirmations(user_id=principal.user_id, now=now)
            await self._identity_repo.record_audit_log(
                actor_user_id=principal.user_id,
                action="order_constraints_updated",
                resource_type="order_constraint",
                resource_id=str(constraint.id),
                request_id=request_id,
                redacted_metadata={"constraint_version": constraint.version},
            )
            await self._session.flush()
            await self._session.refresh(constraint)

        if payload.unsupported_allergens:
            profile = await self._identity_repo.record_unverified_allergens(
                user_id=principal.user_id,
                allergens=payload.unsupported_allergens,
                now=datetime.now(UTC),
            )

        effective = resolve_effective_constraints(profile=profile, order_constraint=constraint)
        view = await self._build_cart_view(
            principal=principal,
            cart=cart,
            constraint=constraint,
            effective=effective,
        )
        await self._store_idempotency(
            user_id=principal.user_id,
            operation="set_order_constraints",
            idempotency_key=payload.idempotency_key,
            request_digest=req_digest,
            response_status=200,
            response_body=view.model_dump(mode="json"),
        )
        await self._session.commit()
        return view

    async def add_to_cart(
        self,
        *,
        principal: AuthPrincipal,
        payload: AddToCartRequest,
        request_id: str | None,
    ) -> CartViewResponse:
        req_digest = _canonical_digest(payload.model_dump(exclude={"idempotency_key"}))
        await self._repo.lock_user_row(principal.user_id)

        replayed = await self._check_idempotency(
            user_id=principal.user_id,
            operation="add_to_cart",
            idempotency_key=payload.idempotency_key,
            request_digest=req_digest,
        )
        if replayed is not None:
            return CartViewResponse.model_validate(replayed)

        cart = await self._repo.get_or_create_active_cart(principal.user_id, for_update=True)
        constraint = await self._repo.get_order_constraint(
            user_id=principal.user_id,
            cart_id=cart.id,
            for_update=True,
        )
        profile = await self._identity_repo.get_profile(principal.user_id)
        effective = resolve_effective_constraints(profile=profile, order_constraint=constraint)

        dish = await self._repo.get_dish_with_restaurant(payload.dish_id)
        if dish is None:
            raise DishNotFoundError(f"Dish {payload.dish_id!r} was not found.")
        if not dish.restaurant_is_open:
            raise RestaurantClosedError()
        if not dish.is_available:
            raise DishUnavailableError()

        if cart.restaurant_id is not None and cart.restaurant_id != dish.restaurant_id:
            raise CartRestaurantConflictError(
                "Active cart already belongs to another restaurant.",
                details={
                    "current_restaurant_id": cart.restaurant_id,
                    "requested_restaurant_id": dish.restaurant_id,
                },
            )
        if (
            effective.mandatory_restaurant_id is not None
            and effective.mandatory_restaurant_id != dish.restaurant_id
        ):
            raise CartRestaurantConflictError(
                "Dish does not belong to the required restaurant.",
                details={
                    "mandatory_restaurant_id": effective.mandatory_restaurant_id,
                    "requested_restaurant_id": dish.restaurant_id,
                },
            )

        # Evaluate delivery serviceability and ETA before adding to cart
        existing_rows = await self._repo.get_cart_items_with_catalogue(cart.id)
        eta_minutes: int | None = None
        if profile is not None and profile.city:
            location = await resolve_delivery_location(
                session=self._session,
                principal=principal,
                profile=profile,
                requested_city=None,
            )
            dist_km = haversine_km(
                location.latitude,
                location.longitude,
                dish.restaurant_lat,
                dish.restaurant_lng,
            )
            max_prep = max([dish.prep_time_minutes, *(r.dish_prep_minutes for r in existing_rows)])
            eta_minutes = estimate_eta(
                straight_line_distance_km=dist_km,
                prep_time_minutes=max_prep,
                average_speed_kmh=self._settings.eta_average_speed_kmh,
                route_multiplier=self._settings.eta_route_multiplier,
                is_approximate=location.is_approximate,
            ).delivery_eta_minutes
            validate_delivery_serviceability(
                location=location,
                restaurant_name=dish.restaurant_name,
                restaurant_city=dish.restaurant_city,
                eta_minutes=eta_minutes,
            )
        elif effective.max_eta_minutes is not None:
            location = await resolve_delivery_location(
                session=self._session,
                principal=principal,
                profile=profile,
                requested_city=dish.restaurant_city,
            )
            dist_km = haversine_km(
                location.latitude,
                location.longitude,
                dish.restaurant_lat,
                dish.restaurant_lng,
            )
            max_prep = max([dish.prep_time_minutes, *(r.dish_prep_minutes for r in existing_rows)])
            eta_minutes = estimate_eta(
                straight_line_distance_km=dist_km,
                prep_time_minutes=max_prep,
                average_speed_kmh=self._settings.eta_average_speed_kmh,
                route_multiplier=self._settings.eta_route_multiplier,
                is_approximate=location.is_approximate,
            ).delivery_eta_minutes

        # Single-dish safety & ETA check (budget checked on aggregate cart below)
        elig = evaluate_dish_eligibility(
            restaurant_is_open=dish.restaurant_is_open,
            dish_is_available=dish.is_available,
            dish_dietary_category=dish.dietary_category,
            dish_is_jain_friendly=dish.is_jain_friendly,
            dish_allergens=dish.allergens,
            dish_price_paise=dish.price_paise,
            eta_minutes=eta_minutes,
            constraints=dc_replace(effective, max_price_paise=None),
        )
        if not elig.is_eligible:
            raise PolicyViolationError(
                elig.rejection_reason or "Dish violates active policy constraints.",
                error_code=elig.rejection_code or "POLICY_VIOLATION",
            )

        existing_item = next(
            (r.item for r in existing_rows if r.item.dish_id == dish.dish_id),
            None,
        )
        new_qty = (existing_item.quantity if existing_item else 0) + payload.quantity
        if new_qty > 50:
            raise InvalidQuantityError("Maximum quantity per dish in a cart is 50.")

        other_total = sum(
            r.current_price_paise * r.item.quantity
            for r in existing_rows
            if r.item.dish_id != dish.dish_id
        )
        proposed_total = other_total + (dish.price_paise * new_qty)
        if not is_price_within_limit(
            proposed_total,
            effective.max_price_paise,
            effective.price_comparison,
        ):
            raise PolicyViolationError(
                "This item would exceed the explicit order budget.",
                error_code="BUDGET_EXCEEDED",
                details={
                    "current_total_paise": sum(
                        r.current_price_paise * r.item.quantity for r in existing_rows
                    ),
                    "proposed_total_paise": proposed_total,
                    "maximum_budget_paise": effective.max_price_paise,
                },
            )

        if cart.restaurant_id is None:
            cart.restaurant_id = dish.restaurant_id

        if existing_item is not None:
            existing_item.quantity = new_qty
            existing_item.unit_price_paise = dish.price_paise
        else:
            new_item = CartItem(
                id=uuid.uuid4(),
                cart_id=cart.id,
                restaurant_id=dish.restaurant_id,
                dish_id=dish.dish_id,
                quantity=payload.quantity,
                unit_price_paise=dish.price_paise,
            )
            self._session.add(new_item)

        cart.version += 1
        now = datetime.now(UTC)
        await self._repo.invalidate_pending_confirmations(user_id=principal.user_id, now=now)
        await self._identity_repo.record_audit_log(
            actor_user_id=principal.user_id,
            action="cart_item_added",
            resource_type="cart",
            resource_id=str(cart.id),
            request_id=request_id,
            redacted_metadata={"dish_id": dish.dish_id, "cart_version": cart.version},
        )
        await self._session.flush()

        view = await self._build_cart_view(
            principal=principal,
            cart=cart,
            constraint=constraint,
            effective=effective,
        )
        await self._store_idempotency(
            user_id=principal.user_id,
            operation="add_to_cart",
            idempotency_key=payload.idempotency_key,
            request_digest=req_digest,
            response_status=200,
            response_body=view.model_dump(mode="json"),
        )
        await self._session.commit()
        return view

    async def update_cart_item(
        self,
        *,
        principal: AuthPrincipal,
        item_or_dish_id: str,
        payload: UpdateCartItemRequest,
        request_id: str | None,
    ) -> CartViewResponse:
        if payload.quantity == 0:
            return await self.remove_from_cart(
                principal=principal,
                item_or_dish_id=item_or_dish_id,
                expected_cart_version=payload.expected_cart_version,
                idempotency_key=payload.idempotency_key,
                request_id=request_id,
            )

        req_digest = _canonical_digest(
            {"target": item_or_dish_id, **payload.model_dump(exclude={"idempotency_key"})}
        )
        await self._repo.lock_user_row(principal.user_id)

        replayed = await self._check_idempotency(
            user_id=principal.user_id,
            operation="update_cart_item",
            idempotency_key=payload.idempotency_key,
            request_digest=req_digest,
        )
        if replayed is not None:
            return CartViewResponse.model_validate(replayed)

        cart = await self._repo.get_active_cart(principal.user_id, for_update=True)
        if cart is None:
            raise CartItemNotFoundError()
        if (
            payload.expected_cart_version is not None
            and cart.version != payload.expected_cart_version
        ):
            raise CartVersionConflictError(
                details={
                    "expected_version": payload.expected_cart_version,
                    "actual_version": cart.version,
                }
            )

        target_item = await self._repo.find_cart_item(
            cart_id=cart.id,
            item_or_dish_id=item_or_dish_id,
            for_update=True,
        )
        if target_item is None:
            raise CartItemNotFoundError()

        constraint = await self._repo.get_order_constraint(
            user_id=principal.user_id,
            cart_id=cart.id,
            for_update=True,
        )
        profile = await self._identity_repo.get_profile(principal.user_id)
        effective = resolve_effective_constraints(profile=profile, order_constraint=constraint)

        if payload.quantity == target_item.quantity:
            view = await self._build_cart_view(
                principal=principal,
                cart=cart,
                constraint=constraint,
                effective=effective,
            )
            await self._store_idempotency(
                user_id=principal.user_id,
                operation="update_cart_item",
                idempotency_key=payload.idempotency_key,
                request_digest=req_digest,
                response_status=200,
                response_body=view.model_dump(mode="json"),
            )
            await self._session.commit()
            return view

        is_increase = payload.quantity > target_item.quantity
        rows = await self._repo.get_cart_items_with_catalogue(cart.id)
        target_row = next(r for r in rows if r.item.id == target_item.id)

        if is_increase:
            if not target_row.restaurant_is_open:
                raise RestaurantClosedError()
            if not target_row.dish_is_available:
                raise DishUnavailableError()
            elig = evaluate_dish_eligibility(
                restaurant_is_open=target_row.restaurant_is_open,
                dish_is_available=target_row.dish_is_available,
                dish_dietary_category=target_row.dish_dietary_category,
                dish_is_jain_friendly=target_row.dish_is_jain_friendly,
                dish_allergens=target_row.dish_allergens,
                dish_price_paise=target_row.current_price_paise,
                eta_minutes=None,
                constraints=EffectiveConstraints(
                    effective_diet=effective.effective_diet,
                    restricted_allergens=effective.restricted_allergens,
                    max_price_paise=None,
                    price_comparison=effective.price_comparison,
                    default_budget_paise=effective.default_budget_paise,
                    max_eta_minutes=effective.max_eta_minutes,
                ),
            )
            if not elig.is_eligible:
                raise PolicyViolationError(
                    elig.rejection_reason or "Dish violates active policy constraints.",
                    error_code=elig.rejection_code or "POLICY_VIOLATION",
                )
            proposed_total = sum(
                (target_row.current_price_paise * payload.quantity)
                if r.item.id == target_item.id
                else (r.current_price_paise * r.item.quantity)
                for r in rows
            )
            if not is_price_within_limit(
                proposed_total,
                effective.max_price_paise,
                effective.price_comparison,
            ):
                raise PolicyViolationError(
                    "Updating quantity would exceed the explicit order budget.",
                    error_code="BUDGET_EXCEEDED",
                    details={
                        "current_total_paise": sum(
                            r.current_price_paise * r.item.quantity for r in rows
                        ),
                        "proposed_total_paise": proposed_total,
                        "maximum_budget_paise": effective.max_price_paise,
                    },
                )

        target_item.quantity = payload.quantity
        target_item.unit_price_paise = target_row.current_price_paise
        cart.version += 1
        now = datetime.now(UTC)
        await self._repo.invalidate_pending_confirmations(user_id=principal.user_id, now=now)
        await self._identity_repo.record_audit_log(
            actor_user_id=principal.user_id,
            action="cart_item_updated",
            resource_type="cart",
            resource_id=str(cart.id),
            request_id=request_id,
            redacted_metadata={"item_id": str(target_item.id), "quantity": payload.quantity},
        )
        await self._session.flush()

        view = await self._build_cart_view(
            principal=principal,
            cart=cart,
            constraint=constraint,
            effective=effective,
        )
        await self._store_idempotency(
            user_id=principal.user_id,
            operation="update_cart_item",
            idempotency_key=payload.idempotency_key,
            request_digest=req_digest,
            response_status=200,
            response_body=view.model_dump(mode="json"),
        )
        await self._session.commit()
        return view

    async def remove_from_cart(
        self,
        *,
        principal: AuthPrincipal,
        item_or_dish_id: str,
        expected_cart_version: int | None = None,
        idempotency_key: str | None = None,
        request_id: str | None = None,
    ) -> CartViewResponse:
        req_digest = _canonical_digest(
            {"target": item_or_dish_id, "expected_cart_version": expected_cart_version}
        )
        await self._repo.lock_user_row(principal.user_id)

        replayed = await self._check_idempotency(
            user_id=principal.user_id,
            operation="remove_from_cart",
            idempotency_key=idempotency_key,
            request_digest=req_digest,
        )
        if replayed is not None:
            return CartViewResponse.model_validate(replayed)

        cart = await self._repo.get_active_cart(principal.user_id, for_update=True)
        if cart is None:
            raise CartItemNotFoundError()
        if expected_cart_version is not None and cart.version != expected_cart_version:
            raise CartVersionConflictError(
                details={"expected_version": expected_cart_version, "actual_version": cart.version}
            )

        target_item = await self._repo.find_cart_item(
            cart_id=cart.id,
            item_or_dish_id=item_or_dish_id,
            for_update=True,
        )
        if target_item is None:
            raise CartItemNotFoundError()

        await self._session.delete(target_item)
        await self._session.flush()

        remaining = await self._repo.get_cart_items_with_catalogue(cart.id)
        if not remaining:
            # Empty active cart becomes restaurant-unbound while retaining order constraints
            cart.restaurant_id = None

        cart.version += 1
        now = datetime.now(UTC)
        await self._repo.invalidate_pending_confirmations(user_id=principal.user_id, now=now)
        await self._identity_repo.record_audit_log(
            actor_user_id=principal.user_id,
            action="cart_item_removed",
            resource_type="cart",
            resource_id=str(cart.id),
            request_id=request_id,
            redacted_metadata={"removed_target": item_or_dish_id, "cart_version": cart.version},
        )

        constraint = await self._repo.get_order_constraint(
            user_id=principal.user_id,
            cart_id=cart.id,
            for_update=False,
        )
        profile = await self._identity_repo.get_profile(principal.user_id)
        effective = resolve_effective_constraints(profile=profile, order_constraint=constraint)

        view = await self._build_cart_view(
            principal=principal,
            cart=cart,
            constraint=constraint,
            effective=effective,
        )
        await self._store_idempotency(
            user_id=principal.user_id,
            operation="remove_from_cart",
            idempotency_key=idempotency_key,
            request_digest=req_digest,
            response_status=200,
            response_body=view.model_dump(mode="json"),
        )
        await self._session.commit()
        return view
