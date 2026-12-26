"""O(1) finite-state machine and simulation timing schedule for order lifecycle."""

from __future__ import annotations

from datetime import datetime, timedelta

from app.core.config import Settings
from app.infrastructure.database.enums import OrderStatus
from app.modules.orders.exceptions import (
    InvalidOrderTransitionError,
    OrderAlreadyCancelledError,
    OrderNotCancellableError,
)

ALLOWED_ORDER_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.PLACED: frozenset({OrderStatus.ACCEPTED, OrderStatus.CANCELLED}),
    OrderStatus.ACCEPTED: frozenset({OrderStatus.PREPARING, OrderStatus.CANCELLED}),
    OrderStatus.PREPARING: frozenset({OrderStatus.OUT_FOR_DELIVERY}),
    OrderStatus.OUT_FOR_DELIVERY: frozenset({OrderStatus.DELIVERED}),
    OrderStatus.DELIVERED: frozenset(),
    OrderStatus.CANCELLED: frozenset(),
}

TERMINAL_ORDER_STATUSES: frozenset[OrderStatus] = frozenset(
    {OrderStatus.DELIVERED, OrderStatus.CANCELLED}
)

CANCELLABLE_ORDER_STATUSES: frozenset[OrderStatus] = frozenset(
    {OrderStatus.PLACED, OrderStatus.ACCEPTED}
)

NEXT_SIMULATED_STATUS: dict[OrderStatus, OrderStatus] = {
    OrderStatus.PLACED: OrderStatus.ACCEPTED,
    OrderStatus.ACCEPTED: OrderStatus.PREPARING,
    OrderStatus.PREPARING: OrderStatus.OUT_FOR_DELIVERY,
    OrderStatus.OUT_FOR_DELIVERY: OrderStatus.DELIVERED,
}

ORDER_STATUS_OUTBOX_EVENT_TYPE: dict[OrderStatus, str] = {
    OrderStatus.PLACED: "ORDER_PLACED",
    OrderStatus.ACCEPTED: "ORDER_ACCEPTED",
    OrderStatus.PREPARING: "ORDER_PREPARING",
    OrderStatus.OUT_FOR_DELIVERY: "ORDER_OUT_FOR_DELIVERY",
    OrderStatus.DELIVERED: "ORDER_DELIVERED",
    OrderStatus.CANCELLED: "ORDER_CANCELLED",
}


def validate_order_transition(current: str | OrderStatus, target: str | OrderStatus) -> OrderStatus:
    """Validate an order lifecycle transition in O(1) time."""
    current_enum = OrderStatus(current)
    target_enum = OrderStatus(target)
    if target_enum not in ALLOWED_ORDER_TRANSITIONS[current_enum]:
        if target_enum == OrderStatus.CANCELLED:
            if current_enum == OrderStatus.CANCELLED:
                raise OrderAlreadyCancelledError()
            raise OrderNotCancellableError(
                f"Order in status '{current_enum.value}' cannot be cancelled."
            )
        raise InvalidOrderTransitionError(
            f"Transition from '{current_enum.value}' to '{target_enum.value}' is not permitted."
        )
    return target_enum


def is_cancellable_status(status: str | OrderStatus) -> bool:
    """Return True if an order in the given status can be cancelled by the customer."""
    return OrderStatus(status) in CANCELLABLE_ORDER_STATUSES


def is_terminal_status(status: str | OrderStatus) -> bool:
    """Return True if the order status is terminal (DELIVERED or CANCELLED)."""
    return OrderStatus(status) in TERMINAL_ORDER_STATUSES


def simulation_delay_seconds(status: str | OrderStatus, settings: Settings) -> int | None:
    """Return the configured simulation delay in seconds before the next transition."""
    current_enum = OrderStatus(status)
    mapping = {
        OrderStatus.PLACED: settings.sim_placed_to_accepted_seconds,
        OrderStatus.ACCEPTED: settings.sim_accepted_to_preparing_seconds,
        OrderStatus.PREPARING: settings.sim_preparing_to_out_for_delivery_seconds,
        OrderStatus.OUT_FOR_DELIVERY: settings.sim_out_for_delivery_to_delivered_seconds,
    }
    return mapping.get(current_enum)


def compute_next_transition_at(
    status: str | OrderStatus,
    now: datetime,
    settings: Settings,
) -> datetime | None:
    """Compute next_transition_at for non-terminal simulated states, or None if terminal."""
    delay = simulation_delay_seconds(status, settings)
    if delay is None:
        return None
    return now + timedelta(seconds=delay)
