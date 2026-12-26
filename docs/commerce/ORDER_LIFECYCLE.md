# Order Lifecycle & Simulator

## Finite-State Machine
Implemented in `app/modules/orders/state_machine.py` with O(1) lookup:
- `PLACED` -> `ACCEPTED` | `CANCELLED`
- `ACCEPTED` -> `PREPARING` | `CANCELLED`
- `PREPARING` -> `OUT_FOR_DELIVERY`
- `OUT_FOR_DELIVERY` -> `DELIVERED`
- `DELIVERED` and `CANCELLED` are terminal states.

## Accelerated Demonstration Schedule
Configurable in `Settings`:
- `SIM_PLACED_TO_ACCEPTED_SECONDS=5`
- `SIM_ACCEPTED_TO_PREPARING_SECONDS=5`
- `SIM_PREPARING_TO_OUT_FOR_DELIVERY_SECONDS=15`
- `SIM_OUT_FOR_DELIVERY_TO_DELIVERED_SECONDS=20`

Customer-facing `estimated_eta_minutes` remains separate from this accelerated simulator schedule.

## Durable Worker Coordination
`OrderSimulatorWorker` (`app/workers/order_simulator.py`) polls `process_due_order_transitions()` using `SELECT ... FOR UPDATE SKIP LOCKED` over `ix_orders_status_next_transition` for non-terminal orders where `next_transition_at <= now()`, ensuring multi-worker safety and restart recovery.
