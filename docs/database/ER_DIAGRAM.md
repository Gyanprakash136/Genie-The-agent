# Twiggy Genie — Entity Relationship Diagram

```mermaid
erDiagram
    users ||--o| user_profiles : has
    users ||--o{ addresses : owns
    users ||--o{ access_tokens : owns
    users ||--o{ restaurant_memberships : holds
    restaurants ||--o{ restaurant_memberships : scopes
    restaurants ||--o{ dishes : serves

    users ||--o{ carts : owns
    restaurants ||--o{ carts : scopes
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : references
    users ||--o{ order_constraints : sets
    carts ||--o| order_constraints : constrains

    carts ||--o{ checkout_confirmations : snapshots
    checkout_confirmations ||--o{ authorization_challenges : requires
    checkout_confirmations ||--o{ approval_events : records
    authorization_challenges ||--o{ approval_events : logs

    checkout_confirmations ||--o| orders : produces
    carts ||--o| orders : converts_to
    orders ||--o{ order_items : snapshots
    dishes ||--o{ order_items : referenced_by
    orders ||--o{ order_status_events : tracks

    orders ||--o{ payment_sessions : initiates
    payment_sessions ||--o{ payments : settles
    orders ||--o{ payments : paid_by
    payments ||--o{ refunds : refunds

    orders ||--o| restaurant_order_operations : fulfilled_by
    orders ||--o{ delivery_assignments : assigned_to
    riders ||--o{ delivery_assignments : executes
    delivery_assignments ||--o| delivery_routes : follows
    riders ||--o{ rider_location_events : emits

    users ||--o{ support_tickets : opens
    orders ||--o{ support_tickets : subject_of
    support_tickets ||--o{ support_ticket_events : logs

    users ||--o{ conversations : starts
    conversations ||--o{ conversation_messages : contains
    conversations ||--o{ tool_execution_logs : records
    conversations ||--o{ inference_usage : accounts

    security_model_versions ||--o{ security_incidents : classifies
    users ||--o| account_risk_states : has
    users ||--o{ notifications : receives
```
