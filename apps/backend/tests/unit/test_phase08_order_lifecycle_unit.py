"""Phase 08 unit tests for order FSM, scheduling, retry backoff, notifications, and events."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from app.core.config import Settings
from app.infrastructure.database.enums import OrderStatus
from app.infrastructure.events.subscriber import parse_pubsub_message
from app.modules.orders.exceptions import (
    InvalidOrderTransitionError,
    OrderAlreadyCancelledError,
    OrderNotCancellableError,
)
from app.modules.orders.state_machine import (
    compute_next_transition_at,
    is_cancellable_status,
    is_terminal_status,
    validate_order_transition,
)
from app.workers.outbox_worker import build_notification_copy, compute_retry_delay_seconds


@pytest.mark.unit
def test_order_fsm_valid_and_invalid_transitions() -> None:
    # Valid progression & cancellation paths
    assert (
        validate_order_transition(OrderStatus.PLACED, OrderStatus.ACCEPTED) == OrderStatus.ACCEPTED
    )
    assert (
        validate_order_transition(OrderStatus.ACCEPTED, OrderStatus.PREPARING)
        == OrderStatus.PREPARING
    )
    assert (
        validate_order_transition(OrderStatus.PREPARING, OrderStatus.OUT_FOR_DELIVERY)
        == OrderStatus.OUT_FOR_DELIVERY
    )
    assert (
        validate_order_transition(OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED)
        == OrderStatus.DELIVERED
    )
    assert (
        validate_order_transition(OrderStatus.PLACED, OrderStatus.CANCELLED)
        == OrderStatus.CANCELLED
    )
    assert (
        validate_order_transition(OrderStatus.ACCEPTED, OrderStatus.CANCELLED)
        == OrderStatus.CANCELLED
    )

    # Invalid transitions & terminal protections
    with pytest.raises(InvalidOrderTransitionError):
        validate_order_transition(OrderStatus.PLACED, OrderStatus.PREPARING)
    with pytest.raises(InvalidOrderTransitionError):
        validate_order_transition(OrderStatus.DELIVERED, OrderStatus.PREPARING)
    with pytest.raises(InvalidOrderTransitionError):
        validate_order_transition(OrderStatus.CANCELLED, OrderStatus.OUT_FOR_DELIVERY)

    with pytest.raises(OrderNotCancellableError):
        validate_order_transition(OrderStatus.PREPARING, OrderStatus.CANCELLED)
    with pytest.raises(OrderNotCancellableError):
        validate_order_transition(OrderStatus.OUT_FOR_DELIVERY, OrderStatus.CANCELLED)
    with pytest.raises(OrderAlreadyCancelledError):
        validate_order_transition(OrderStatus.CANCELLED, OrderStatus.CANCELLED)


@pytest.mark.unit
def test_cancellation_terminal_and_scheduling_helpers() -> None:
    assert is_cancellable_status(OrderStatus.PLACED) is True
    assert is_cancellable_status(OrderStatus.ACCEPTED) is True
    assert is_cancellable_status(OrderStatus.PREPARING) is False
    assert is_cancellable_status(OrderStatus.DELIVERED) is False
    assert is_terminal_status(OrderStatus.DELIVERED) is True
    assert is_terminal_status(OrderStatus.CANCELLED) is True
    assert is_terminal_status(OrderStatus.PREPARING) is False

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        sim_placed_to_accepted_seconds=5,
        sim_accepted_to_preparing_seconds=7,
        sim_preparing_to_out_for_delivery_seconds=15,
        sim_out_for_delivery_to_delivered_seconds=20,
    )
    base = datetime(2026, 12, 25, 12, 0, 0, tzinfo=UTC)
    assert compute_next_transition_at(OrderStatus.PLACED, base, settings) == base + timedelta(
        seconds=5
    )
    assert compute_next_transition_at(OrderStatus.ACCEPTED, base, settings) == base + timedelta(
        seconds=7
    )
    assert compute_next_transition_at(OrderStatus.PREPARING, base, settings) == base + timedelta(
        seconds=15
    )
    assert compute_next_transition_at(
        OrderStatus.OUT_FOR_DELIVERY, base, settings
    ) == base + timedelta(seconds=20)
    assert compute_next_transition_at(OrderStatus.DELIVERED, base, settings) is None
    assert compute_next_transition_at(OrderStatus.CANCELLED, base, settings) is None


@pytest.mark.unit
def test_outbox_retry_delay_notification_copy_and_pubsub_parser() -> None:
    d1 = compute_retry_delay_seconds(attempt=1, base_delay=1.0, max_delay=10.0)
    d2 = compute_retry_delay_seconds(attempt=3, base_delay=1.0, max_delay=10.0)
    d_cap = compute_retry_delay_seconds(attempt=10, base_delay=1.0, max_delay=10.0)
    assert 1.0 <= d1 <= 1.2
    assert 4.0 <= d2 <= 4.8
    assert d_cap <= 10.0

    title, body = build_notification_copy("ORDER_ACCEPTED", "TWG-20261225-ABCD")
    assert "accepted" in title.lower()
    assert "TWG-20261225-ABCD" in body

    assert parse_pubsub_message(None) is None
    assert parse_pubsub_message({"type": "subscribe", "data": 1}) is None
    assert parse_pubsub_message({"type": "message", "data": "not-json"}) is None
    parsed = parse_pubsub_message(
        {"type": "message", "data": '{"order_id":"123","status":"ACCEPTED"}'}
    )
    assert parsed == {"order_id": "123", "status": "ACCEPTED"}
