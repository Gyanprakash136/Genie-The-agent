"""Search, ETA, and multi-objective recommendation orchestration service."""

from __future__ import annotations

from app.core.config import Settings
from app.infrastructure.database.enums import PriceComparison
from app.modules.cart.repository import CartRepository
from app.modules.identity.repository import IdentityRepository
from app.modules.identity.schemas import AuthPrincipal, normalize_city
from app.modules.policy.constraints import resolve_effective_constraints
from app.modules.policy.eligibility import evaluate_dish_eligibility
from app.modules.search.distance import haversine_km
from app.modules.search.eta import (
    MAX_SERVICEABLE_ETA_MINUTES,
    estimate_eta,
    resolve_delivery_location,
)
from app.modules.search.ranking import RankingWeights, compute_recommendation_score
from app.modules.search.repository import SearchRepository
from app.modules.search.schemas import (
    DishSearchRequest,
    LocationContext,
    RecommendedDish,
    RecommendedRestaurant,
    RestaurantSearchRequest,
    SearchDishesResponse,
    SearchRestaurantsResponse,
)
from app.modules.search.taxonomy import (
    classify_dish_category,
    compute_lexical_relevance,
    extract_requested_category,
)
from sqlalchemy.ext.asyncio import AsyncSession


def unit_price_ceiling(total_paise: int, quantity: int, comparison: PriceComparison) -> int:
    """Convert an integer-paise total budget to an inclusive per-unit ceiling."""
    return (total_paise - (1 if comparison == PriceComparison.LT else 0)) // quantity


class SearchService:
    """Deterministic search, ETA estimation, and recommendation ranking service."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._search_repo = SearchRepository(session)
        self._identity_repo = IdentityRepository(session)
        self._cart_repo = CartRepository(session)

    def _weights(self) -> RankingWeights:
        return RankingWeights(
            taste=self._settings.rank_weight_taste,
            rating=self._settings.rank_weight_rating,
            price=self._settings.rank_weight_price,
            eta=self._settings.rank_weight_eta,
            cuisine=self._settings.rank_weight_cuisine,
        )

    async def search_dishes(
        self,
        *,
        principal: AuthPrincipal,
        request: DishSearchRequest,
    ) -> SearchDishesResponse:
        profile = await self._identity_repo.get_profile(principal.user_id)
        active_cart = await self._cart_repo.get_active_cart(principal.user_id, for_update=False)
        order_constraint = (
            await self._cart_repo.get_order_constraint(
                user_id=principal.user_id,
                cart_id=active_cart.id,
                for_update=False,
            )
            if active_cart is not None
            else None
        )
        constraints = resolve_effective_constraints(
            profile=profile,
            order_constraint=order_constraint,
            request_diet=request.diet,
            request_allergens=request.restricted_allergens,
            request_max_price_paise=request.max_price_paise,
            request_price_comparison=request.price_comparison,
            request_max_eta_minutes=request.max_eta_minutes,
        )
        # Filter additions by remaining budget when an active cart already has items
        if (
            active_cart is not None
            and active_cart.restaurant_id is not None
            and constraints.max_price_paise is not None
        ):
            cart_rows = await self._cart_repo.get_cart_items_with_catalogue(active_cart.id)
            if cart_rows:
                current_subtotal = sum(r.current_price_paise * r.item.quantity for r in cart_rows)
                remaining = max(0, constraints.max_price_paise - current_subtotal)
                from dataclasses import replace

                constraints = replace(constraints, max_price_paise=remaining)
        if (
            request.city
            and request.address_id is None
            and request.lat is None
            and request.lng is None
        ):
            default_loc = await resolve_delivery_location(
                session=self._session,
                principal=principal,
                profile=profile,
                requested_city=None,
            )
            requested_norm = normalize_city(request.city)
            if default_loc.source == "default_address" and default_loc.city != requested_norm:
                return SearchDishesResponse(
                    items=[],
                    total_eligible=0,
                    limit=request.limit,
                    offset=request.offset,
                    location=LocationContext(
                        city=default_loc.city,
                        latitude=default_loc.latitude,
                        longitude=default_loc.longitude,
                        source=default_loc.source,
                        is_approximate=default_loc.is_approximate,
                    ),
                    diet_loosening_blocked=constraints.diet_loosening_blocked,
                    no_match_reason="delivery_location_conflict",
                    no_match_detail=(
                        f"Your default delivery address is in {default_loc.city}, "
                        f"which conflicts with searching {requested_norm}. "
                        "Please clarify your intended delivery location."
                    ),
                )

        location = await resolve_delivery_location(
            session=self._session,
            principal=principal,
            profile=profile,
            requested_city=request.city,
            address_id=request.address_id,
            request_lat=request.lat,
            request_lng=request.lng,
        )
        loc_ctx = LocationContext(
            city=location.city,
            latitude=location.latitude,
            longitude=location.longitude,
            source=location.source,
            is_approximate=location.is_approximate,
        )

        # Check ambiguous restaurant name if user named a restaurant without ID
        if request.restaurant_name and not request.restaurant_id:
            matches = await self._search_repo.find_matching_restaurants(
                city=location.city,
                name_query=request.restaurant_name,
            )
            if len(matches) > 1 and not any(
                m.name.lower() == request.restaurant_name.strip().lower() for m in matches
            ):
                return SearchDishesResponse(
                    items=[],
                    total_eligible=0,
                    limit=request.limit,
                    offset=request.offset,
                    location=loc_ctx,
                    diet_loosening_blocked=constraints.diet_loosening_blocked,
                    no_match_reason="ambiguous_match",
                    no_match_detail=(
                        f"Multiple restaurants match {request.restaurant_name!r}; "
                        "please clarify which restaurant you prefer."
                    ),
                    ambiguous_restaurants=matches,
                )

        requested_category = extract_requested_category(request.dish_name)
        repo_dish_name = None if requested_category is not None else request.dish_name
        repo_cuisine = (
            "Desserts"
            if requested_category == "dessert" and not request.cuisine
            else request.cuisine
        )

        candidates = await self._search_repo.fetch_dish_candidates(
            city=location.city,
            effective_diet=constraints.effective_diet,
            restricted_allergens=constraints.restricted_allergens,
            only_open=request.only_open,
            restaurant_id=request.restaurant_id,
            restaurant_name=request.restaurant_name,
            dish_name=repo_dish_name,
            cuisine=repo_cuisine,
            min_price_paise=request.min_price_paise,
            max_price_paise=(
                unit_price_ceiling(
                    constraints.max_price_paise, request.quantity, constraints.price_comparison
                )
                if constraints.max_price_paise is not None
                else None
            ),
            price_comparison=PriceComparison.LTE,
            min_rating=request.min_rating,
        )

        if not candidates:
            reason, detail = await self._search_repo.diagnose_empty_dish_search(
                city=location.city,
                restaurant_id=request.restaurant_id,
                restaurant_name=request.restaurant_name,
                dish_name=request.dish_name,
                cuisine=request.cuisine,
            )
            return SearchDishesResponse(
                items=[],
                total_eligible=0,
                limit=request.limit,
                offset=request.offset,
                location=loc_ctx,
                diet_loosening_blocked=constraints.diet_loosening_blocked,
                no_match_reason=reason,
                no_match_detail=detail,
            )

        # Compute Haversine distance once per distinct restaurant
        dist_by_restaurant: dict[str, float] = {}
        weights = self._weights()
        max_ref_price = (
            constraints.max_price_paise
            or constraints.default_budget_paise
            or max(c.price_paise for c in candidates)
        )
        max_ref_eta = constraints.max_eta_minutes or 60

        scored_items: list[RecommendedDish] = []
        eta_excluded_count = 0

        for cand in candidates:
            dist_km = dist_by_restaurant.get(cand.restaurant_id)
            if dist_km is None:
                dist_km = haversine_km(
                    location.latitude,
                    location.longitude,
                    cand.restaurant_lat,
                    cand.restaurant_lng,
                )
                dist_by_restaurant[cand.restaurant_id] = dist_km

            eta = estimate_eta(
                straight_line_distance_km=dist_km,
                prep_time_minutes=cand.prep_time_minutes,
                average_speed_kmh=self._settings.eta_average_speed_kmh,
                route_multiplier=self._settings.eta_route_multiplier,
                is_approximate=location.is_approximate,
            )
            if (
                eta.delivery_eta_minutes <= 0
                or eta.delivery_eta_minutes > MAX_SERVICEABLE_ETA_MINUTES
            ):
                eta_excluded_count += 1
                continue

            if requested_category is not None:
                if classify_dish_category(cand.dish_name, cand.cuisine) != requested_category:
                    continue

            elig = evaluate_dish_eligibility(
                restaurant_is_open=cand.restaurant_is_open if request.only_open else True,
                dish_is_available=cand.dish_is_available,
                dish_dietary_category=cand.dietary_category,
                dish_is_jain_friendly=cand.is_jain_friendly,
                dish_allergens=cand.allergens,
                dish_price_paise=cand.price_paise * request.quantity,
                eta_minutes=eta.delivery_eta_minutes,
                constraints=constraints,
            )
            if not elig.is_eligible:
                if elig.rejection_code == "ETA_EXCEEDED":
                    eta_excluded_count += 1
                continue

            lex_rel = compute_lexical_relevance(
                dish_name=cand.dish_name,
                restaurant_cuisine=cand.cuisine,
                query_dish_name=request.dish_name,
                requested_category=requested_category,
            )
            ranked = compute_recommendation_score(
                dish_rating=cand.dish_rating,
                restaurant_rating=cand.restaurant_rating,
                price_paise=cand.price_paise * request.quantity,
                max_reference_price_paise=max_ref_price,
                eta_minutes=eta.delivery_eta_minutes,
                max_reference_eta_minutes=max_ref_eta,
                dish_spice=cand.spice_level,
                spice_preference=request.spice_preference,
                restaurant_cuisine=cand.cuisine,
                preferred_cuisine=request.cuisine,
                weights=weights,
                effective_diet=constraints.effective_diet.value,
                restricted_allergens=constraints.restricted_allergens,
                within_explicit_price=constraints.max_price_paise is not None
                and request.quantity == 1,
                within_explicit_eta=constraints.max_eta_minutes is not None,
                lexical_relevance=lex_rel,
            )

            scored_items.append(
                RecommendedDish(
                    dish_id=cand.dish_id,
                    dish_name=cand.dish_name,
                    restaurant_id=cand.restaurant_id,
                    restaurant_name=cand.restaurant_name,
                    cuisine=cand.cuisine,
                    price_paise=cand.price_paise,
                    rating=cand.dish_rating,
                    restaurant_rating=cand.restaurant_rating,
                    spice_level=cand.spice_level,
                    dietary_category=cand.dietary_category,
                    is_jain_friendly=cand.is_jain_friendly,
                    declared_allergens=cand.allergens,
                    prep_time_minutes=cand.prep_time_minutes,
                    distance_km=eta.straight_line_distance_km,
                    estimated_route_km=eta.estimated_route_km,
                    estimated_travel_minutes=eta.estimated_travel_minutes,
                    estimated_eta_minutes=eta.delivery_eta_minutes,
                    is_eta_approximate=eta.is_approximate,
                    exceeds_default_budget=elig.exceeds_default_budget,
                    recommendation_score=ranked.score,
                    reasons=ranked.reasons
                    + (
                        [f"Total for {request.quantity} portions is within the order budget"]
                        if request.quantity > 1 and constraints.max_price_paise is not None
                        else []
                    ),
                )
            )

        if not scored_items and eta_excluded_count > 0:
            return SearchDishesResponse(
                items=[],
                total_eligible=0,
                limit=request.limit,
                offset=request.offset,
                location=loc_ctx,
                diet_loosening_blocked=constraints.diet_loosening_blocked,
                no_match_reason="eta_excluded",
                no_match_detail=(
                    f"Found {eta_excluded_count} matching dishes, but none can arrive "
                    f"within {constraints.max_eta_minutes} minutes."
                ),
            )

        # Deterministic sort with stable (restaurant_id, dish_id) tie-breaking
        if request.sort_by == "price_asc":
            scored_items.sort(
                key=lambda x: (
                    x.price_paise,
                    x.estimated_eta_minutes,
                    -x.rating,
                    x.restaurant_id,
                    x.dish_id,
                )
            )
        elif request.sort_by == "rating_desc":
            scored_items.sort(
                key=lambda x: (
                    -x.rating,
                    -x.restaurant_rating,
                    x.estimated_eta_minutes,
                    x.restaurant_id,
                    x.dish_id,
                )
            )
        elif request.sort_by == "eta_asc":
            scored_items.sort(
                key=lambda x: (
                    x.estimated_eta_minutes,
                    -x.rating,
                    x.price_paise,
                    x.restaurant_id,
                    x.dish_id,
                )
            )
        else:
            scored_items.sort(
                key=lambda x: (
                    -x.recommendation_score,
                    x.estimated_eta_minutes,
                    x.price_paise,
                    x.restaurant_id,
                    x.dish_id,
                )
            )

        total_eligible = len(scored_items)
        paged = scored_items[request.offset : request.offset + request.limit]
        return SearchDishesResponse(
            items=paged,
            total_eligible=total_eligible,
            limit=request.limit,
            offset=request.offset,
            location=loc_ctx,
            diet_loosening_blocked=constraints.diet_loosening_blocked,
        )

    async def search_restaurants(
        self,
        *,
        principal: AuthPrincipal,
        request: RestaurantSearchRequest,
    ) -> SearchRestaurantsResponse:
        profile = await self._identity_repo.get_profile(principal.user_id)
        location = await resolve_delivery_location(
            session=self._session,
            principal=principal,
            profile=profile,
            requested_city=request.city,
            address_id=request.address_id,
            request_lat=request.lat,
            request_lng=request.lng,
        )
        loc_ctx = LocationContext(
            city=location.city,
            latitude=location.latitude,
            longitude=location.longitude,
            source=location.source,
            is_approximate=location.is_approximate,
        )

        rows = await self._search_repo.fetch_restaurant_candidates(
            city=location.city,
            only_open=request.only_open,
            query=request.query,
            cuisine=request.cuisine,
            min_rating=request.min_rating,
        )
        if not rows:
            return SearchRestaurantsResponse(
                items=[],
                total_eligible=0,
                limit=request.limit,
                offset=request.offset,
                location=loc_ctx,
                no_match_reason="no_matching_restaurant",
                no_match_detail=f"No matching restaurants found in {location.city}.",
            )

        results: list[RecommendedRestaurant] = []
        eta_excluded = 0
        for row in rows:
            dist_km = haversine_km(
                location.latitude,
                location.longitude,
                row.latitude,
                row.longitude,
            )
            eta = estimate_eta(
                straight_line_distance_km=dist_km,
                prep_time_minutes=row.min_prep_minutes,
                average_speed_kmh=self._settings.eta_average_speed_kmh,
                route_multiplier=self._settings.eta_route_multiplier,
                is_approximate=location.is_approximate,
            )
            if (
                request.max_eta_minutes is not None
                and eta.delivery_eta_minutes > request.max_eta_minutes
            ):
                eta_excluded += 1
                continue
            results.append(
                RecommendedRestaurant(
                    restaurant_id=row.restaurant_id,
                    restaurant_name=row.restaurant_name,
                    city=row.city,
                    cuisine=row.cuisine,
                    rating=row.rating,
                    is_open=row.is_open,
                    open_hours=row.open_hours,
                    price_band=row.price_band,
                    distance_km=eta.straight_line_distance_km,
                    estimated_eta_minutes=eta.delivery_eta_minutes,
                    is_eta_approximate=eta.is_approximate,
                )
            )

        if not results and eta_excluded > 0:
            return SearchRestaurantsResponse(
                items=[],
                total_eligible=0,
                limit=request.limit,
                offset=request.offset,
                location=loc_ctx,
                no_match_reason="eta_excluded",
                no_match_detail=(
                    f"Found {eta_excluded} restaurants, but none can deliver within "
                    f"{request.max_eta_minutes} minutes."
                ),
            )

        results.sort(key=lambda r: (-r.rating, r.estimated_eta_minutes, r.restaurant_id))
        total = len(results)
        return SearchRestaurantsResponse(
            items=results[request.offset : request.offset + request.limit],
            total_eligible=total,
            limit=request.limit,
            offset=request.offset,
            location=loc_ctx,
        )
