"""Durable order status simulator processing due transitions with SKIP LOCKED."""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.config import Settings
from app.infrastructure.database.enums import OrderStatus
from app.modules.orders.repository import OrderRepository
from app.modules.orders.state_machine import (
    NEXT_SIMULATED_STATUS,
    compute_next_transition_at,
    validate_order_transition,
)
from sqlalchemy.ext.asyncio import AsyncSession


async def process_due_order_transitions(
    session: AsyncSession,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> int:
    """Claim due non-terminal orders and advance each by one deterministic FSM step."""
    current_time = now or datetime.now(UTC)
    repo = OrderRepository(session)
    due_orders = await repo.claim_due_orders_for_simulation(
        now=current_time,
        batch_size=settings.simulator_batch_size,
    )
    if not due_orders:
        return 0

    transitioned = 0
    for order in due_orders:
        current_status = OrderStatus(order.status)
        next_status = NEXT_SIMULATED_STATUS.get(current_status)
        if next_status is None:
            order.next_transition_at = None
            continue

        validate_order_transition(current_status, next_status)
        previous_status = order.status
        order.status = next_status.value

        if next_status == OrderStatus.DELIVERED:
            order.delivered_at = current_time
            order.next_transition_at = None
        else:
            order.next_transition_at = compute_next_transition_at(
                next_status,
                current_time,
                settings,
            )

        await repo.append_transition_events(
            order=order,
            previous_status=previous_status,
            new_status=next_status,
            event_source="order_simulator",
            metadata={"simulated": True},
        )
        transitioned += 1

    await session.commit()
    return transitioned
