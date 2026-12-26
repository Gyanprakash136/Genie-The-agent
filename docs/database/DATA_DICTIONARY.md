# Twiggy Genie — Data Dictionary

Total tables in `twiggy` schema: **37**

## `twiggy.access_tokens`
**Purpose:** Irreversible digests of MCP and evaluation bearer tokens.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.users.id` | — |
| `token_digest` | `VARCHAR(128)` | NO | `—` | — | `—` | YES |
| `token_type` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `scopes` | `VARCHAR(64)[]` | NO | `'{}'::text[]` | — | `—` | — |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | NO | `—` | — | `—` | — |
| `revoked_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_access_tokens_token_digest` (token_digest)
**Foreign Keys:** `fk_access_tokens_user_id_users` (user_id -> twiggy.users.id)
**Check Constraints:** `ck_access_tokens_expires_after_creation`: `expires_at > created_at`; `ck_access_tokens_valid_token_type`: `token_type IN ('mcp_bearer', 'eval_bearer')`
**Indexes:** `ix_access_tokens_active_expires` (expires_at); `ix_access_tokens_user_id` (user_id)

## `twiggy.account_risk_states`
**Purpose:** Per-user advisory risk state.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `user_id` | `UUID` | NO | `—` | YES | `twiggy.users.id` | — |
| `restriction_level` | `VARCHAR(32)` | NO | `'none'` | — | `—` | — |
| `risk_score` | `NUMERIC(5, 4)` | NO | `0` | — | `—` | — |
| `last_incident_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_account_risk_states_user_id_users` (user_id -> twiggy.users.id)
**Check Constraints:** `ck_account_risk_states_valid_risk_score`: `risk_score >= 0 AND risk_score <= 1`

## `twiggy.addresses`
**Purpose:** Customer delivery addresses with validated coordinates and single-default invariant.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.users.id` | — |
| `label` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `address_line_1` | `VARCHAR(255)` | NO | `—` | — | `—` | — |
| `address_line_2` | `VARCHAR(255)` | YES | `—` | — | `—` | — |
| `landmark` | `VARCHAR(128)` | YES | `—` | — | `—` | — |
| `city` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `postal_code` | `VARCHAR(16)` | YES | `—` | — | `—` | — |
| `latitude` | `NUMERIC(9, 6)` | NO | `—` | — | `—` | — |
| `longitude` | `NUMERIC(9, 6)` | NO | `—` | — | `—` | — |
| `is_default` | `BOOLEAN` | NO | `false` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_addresses_user_id_users` (user_id -> twiggy.users.id)
**Check Constraints:** `ck_addresses_valid_longitude`: `longitude >= -180 AND longitude <= 180`; `ck_addresses_valid_latitude`: `latitude >= -90 AND latitude <= 90`
**Indexes:** `ix_addresses_user_city` (user_id, city); `uq_addresses_one_default_per_user` (user_id) [UNIQUE]

## `twiggy.approval_events`
**Purpose:** Append-only audit trail of checkout approval and challenge decisions.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `confirmation_id` | `UUID` | NO | `—` | — | `twiggy.checkout_confirmations.id` | — |
| `challenge_id` | `UUID` | YES | `—` | — | `twiggy.authorization_challenges.id` | — |
| `actor_user_id` | `UUID` | NO | `—` | — | `twiggy.users.id` | — |
| `approval_source` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `approval_stage` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `decision` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_approval_events_confirmation_id_checkout_confirmations` (confirmation_id -> twiggy.checkout_confirmations.id); `fk_approval_events_actor_user_id_users` (actor_user_id -> twiggy.users.id); `fk_approval_events_challenge_id_authorization_challenges` (challenge_id -> twiggy.authorization_challenges.id)
**Check Constraints:** `ck_approval_events_valid_decision`: `decision IN ('approved', 'rejected', 'invalidated', 'expired')`
**Indexes:** `ix_approval_events_confirmation_created` (confirmation_id, created_at)

## `twiggy.audit_logs`
**Purpose:** Append-only security and administrative audit trail.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `actor_user_id` | `UUID` | YES | `—` | — | `twiggy.users.id` | — |
| `action` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `resource_type` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `resource_id` | `VARCHAR(128)` | NO | `—` | — | `—` | — |
| `request_id` | `VARCHAR(128)` | YES | `—` | — | `—` | — |
| `redacted_metadata` | `JSONB` | YES | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_audit_logs_actor_user_id_users` (actor_user_id -> twiggy.users.id)
**Indexes:** `ix_audit_logs_actor_created` (actor_user_id, created_at); `ix_audit_logs_resource` (resource_type, resource_id)

## `twiggy.authorization_challenges`
**Purpose:** Second-factor approval challenges for high-value orders (> INR 2000).

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `confirmation_id` | `UUID` | NO | `—` | — | `twiggy.checkout_confirmations.id` | — |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.checkout_confirmations.user_id` | — |
| `challenge_purpose` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `approval_stage` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `challenge_digest` | `VARCHAR(128)` | YES | `—` | — | `—` | YES |
| `status` | `VARCHAR(32)` | NO | `'pending'` | — | `—` | — |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | NO | `—` | — | `—` | — |
| `resolved_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_authorization_challenges_challenge_digest` (challenge_digest)
**Foreign Keys:** `fk_auth_challenges_confirmation_user` (confirmation_id, user_id -> twiggy.checkout_confirmations.id, twiggy.checkout_confirmations.user_id)
**Check Constraints:** `ck_authorization_challenges_valid_status`: `status IN ('pending', 'approved', 'rejected', 'expired', 'invalidated')`; `ck_authorization_challenges_expires_after_creation`: `expires_at > created_at`
**Indexes:** `ix_auth_challenges_confirmation_status` (confirmation_id, status)

## `twiggy.cart_items`
**Purpose:** Cart line items with composite FKs enforcing single-restaurant consistency.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `cart_id` | `UUID` | NO | `—` | — | `twiggy.carts.id` | — |
| `restaurant_id` | `VARCHAR(32)` | NO | `—` | — | `twiggy.carts.restaurant_id, twiggy.dishes.restaurant_id` | — |
| `dish_id` | `VARCHAR(32)` | NO | `—` | — | `twiggy.dishes.id` | — |
| `quantity` | `INTEGER` | NO | `—` | — | `—` | — |
| `unit_price_paise` | `BIGINT` | NO | `—` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_cart_items_cart_dish` (cart_id, dish_id)
**Foreign Keys:** `fk_cart_items_cart_restaurant` (cart_id, restaurant_id -> twiggy.carts.id, twiggy.carts.restaurant_id); `fk_cart_items_dish_restaurant` (dish_id, restaurant_id -> twiggy.dishes.id, twiggy.dishes.restaurant_id)
**Check Constraints:** `ck_cart_items_valid_quantity`: `quantity >= 1 AND quantity <= 50`; `ck_cart_items_non_negative_unit_price`: `unit_price_paise >= 0`
**Indexes:** `ix_cart_items_cart_id` (cart_id)

## `twiggy.carts`
**Purpose:** Customer shopping cart with at-most-one-active-cart invariant.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.users.id` | — |
| `restaurant_id` | `VARCHAR(32)` | NO | `—` | — | `twiggy.restaurants.id` | — |
| `status` | `VARCHAR(32)` | NO | `'active'` | — | `—` | — |
| `version` | `INTEGER` | NO | `1` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_carts_id_restaurant` (id, restaurant_id); `uq_carts_id_user` (id, user_id); `uq_carts_id_user_restaurant` (id, user_id, restaurant_id)
**Foreign Keys:** `fk_carts_restaurant_id_restaurants` (restaurant_id -> twiggy.restaurants.id); `fk_carts_user_id_users` (user_id -> twiggy.users.id)
**Check Constraints:** `ck_carts_valid_status`: `status IN ('active', 'checked_out', 'abandoned')`; `ck_carts_positive_version`: `version >= 1`
**Indexes:** `ix_carts_user_status` (user_id, status); `uq_carts_one_active_per_user` (user_id) [UNIQUE]

## `twiggy.checkout_confirmations`
**Purpose:** Version-bound checkout confirmation snapshots and digests.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `confirmation_digest` | `VARCHAR(128)` | NO | `—` | — | `—` | YES |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.carts.user_id` | — |
| `cart_id` | `UUID` | NO | `—` | — | `twiggy.carts.id` | — |
| `restaurant_id` | `VARCHAR(32)` | NO | `—` | — | `twiggy.carts.restaurant_id` | — |
| `cart_version` | `INTEGER` | NO | `—` | — | `—` | — |
| `profile_version` | `INTEGER` | NO | `—` | — | `—` | — |
| `constraint_version` | `INTEGER` | NO | `—` | — | `—` | — |
| `delivery_snapshot` | `JSONB` | NO | `—` | — | `—` | — |
| `items_snapshot` | `JSONB` | NO | `—` | — | `—` | — |
| `total_paise` | `BIGINT` | NO | `—` | — | `—` | — |
| `approval_stage` | `VARCHAR(32)` | NO | `'initial_pending'` | — | `—` | — |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | NO | `—` | — | `—` | — |
| `consumed_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `invalidated_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_checkout_confirmations_id_user` (id, user_id); `uq_checkout_confirmations_confirmation_digest` (confirmation_digest); `uq_checkout_confirmations_id_user_rest` (id, user_id, restaurant_id)
**Foreign Keys:** `fk_checkout_confirmations_cart_user_rest` (cart_id, user_id, restaurant_id -> twiggy.carts.id, twiggy.carts.user_id, twiggy.carts.restaurant_id)
**Check Constraints:** `ck_checkout_confirmations_valid_approval_stage`: `approval_stage IN ('initial_pending', 'first_approved', 'second_approval_required', 'second_approved', 'consumed', 'invalidated', 'expired')`; `ck_checkout_confirmations_positive_profile_version`: `profile_version >= 1`; `ck_checkout_confirmations_expires_after_creation`: `expires_at > created_at`; `ck_checkout_confirmations_positive_constraint_version`: `constraint_version >= 1`; `ck_checkout_confirmations_not_both_consumed_and_invalidated`: `consumed_at IS NULL OR invalidated_at IS NULL`; `ck_checkout_confirmations_positive_cart_version`: `cart_version >= 1`; `ck_checkout_confirmations_non_negative_total`: `total_paise >= 0`
**Indexes:** `ix_checkout_confirmations_cart_id` (cart_id); `ix_checkout_confirmations_expires_at` (expires_at)

## `twiggy.conversation_messages`
**Purpose:** Ordered conversation messages with unique per-conversation sequence.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `conversation_id` | `UUID` | NO | `—` | — | `twiggy.conversations.id` | — |
| `role` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `content` | `TEXT` | NO | `—` | — | `—` | — |
| `sequence_number` | `INTEGER` | NO | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_conv_messages_conv_seq` (conversation_id, sequence_number)
**Foreign Keys:** `fk_conversation_messages_conversation_id_conversations` (conversation_id -> twiggy.conversations.id)
**Check Constraints:** `ck_conversation_messages_valid_role`: `role IN ('user', 'assistant', 'tool', 'system')`; `ck_conversation_messages_positive_sequence_number`: `sequence_number >= 1`
**Indexes:** `ix_conv_messages_conv_seq` (conversation_id, sequence_number)

## `twiggy.conversations`
**Purpose:** Customer conversation sessions with Genie.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.users.id` | — |
| `title` | `VARCHAR(200)` | YES | `—` | — | `—` | — |
| `status` | `VARCHAR(32)` | NO | `'active'` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_conversations_user_id_users` (user_id -> twiggy.users.id)
**Check Constraints:** `ck_conversations_valid_status`: `status IN ('active', 'archived')`
**Indexes:** `ix_conversations_user_updated` (user_id, updated_at)

## `twiggy.delivery_assignments`
**Purpose:** Order-to-rider assignments with partial unique indexes for active exclusivity.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `order_id` | `UUID` | NO | `—` | — | `twiggy.orders.id` | — |
| `rider_id` | `UUID` | NO | `—` | — | `twiggy.riders.id` | — |
| `status` | `VARCHAR(32)` | NO | `'assigned'` | — | `—` | — |
| `assigned_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `picked_up_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `delivered_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_delivery_assignments_order_id_orders` (order_id -> twiggy.orders.id); `fk_delivery_assignments_rider_id_riders` (rider_id -> twiggy.riders.id)
**Check Constraints:** `ck_delivery_assignments_valid_status`: `status IN ('assigned', 'picked_up', 'in_transit', 'delivered', 'cancelled')`
**Indexes:** `uq_delivery_one_active_order` (order_id) [UNIQUE]; `uq_delivery_one_active_rider` (rider_id) [UNIQUE]

## `twiggy.delivery_routes`
**Purpose:** Planned or simulated delivery route metadata.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `assignment_id` | `UUID` | NO | `—` | — | `twiggy.delivery_assignments.id` | YES |
| `distance_meters` | `INTEGER` | NO | `—` | — | `—` | — |
| `estimated_duration_seconds` | `INTEGER` | NO | `—` | — | `—` | — |
| `waypoints_json` | `JSONB` | NO | `—` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_delivery_routes_assignment_id` (assignment_id)
**Foreign Keys:** `fk_delivery_routes_assignment_id_delivery_assignments` (assignment_id -> twiggy.delivery_assignments.id)
**Check Constraints:** `ck_delivery_routes_non_negative_duration`: `estimated_duration_seconds >= 0`; `ck_delivery_routes_non_negative_distance`: `distance_meters >= 0`

## `twiggy.dishes`
**Purpose:** Dish catalogue preserving original dataset IDs, paise prices, and nullable allergen arrays.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `VARCHAR(32)` | NO | `—` | YES | `—` | — |
| `restaurant_id` | `VARCHAR(32)` | NO | `—` | — | `twiggy.restaurants.id` | — |
| `name` | `VARCHAR(200)` | NO | `—` | — | `—` | — |
| `dietary_category` | `VARCHAR(16)` | NO | `—` | — | `—` | — |
| `is_jain_friendly` | `BOOLEAN` | NO | `false` | — | `—` | — |
| `spice_level` | `VARCHAR(32)` | YES | `—` | — | `—` | — |
| `allergens` | `VARCHAR(32)[]` | YES | `—` | — | `—` | — |
| `price_paise` | `BIGINT` | NO | `—` | — | `—` | — |
| `prep_time_minutes` | `INTEGER` | NO | `—` | — | `—` | — |
| `rating` | `NUMERIC(3, 2)` | NO | `—` | — | `—` | — |
| `is_available` | `BOOLEAN` | NO | `true` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_dishes_id_restaurant` (id, restaurant_id)
**Foreign Keys:** `fk_dishes_restaurant_id_restaurants` (restaurant_id -> twiggy.restaurants.id)
**Check Constraints:** `ck_dishes_valid_allergens`: `allergens IS NULL OR allergens::text[] <@ ARRAY['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish']::text[]`; `ck_dishes_valid_dietary_category`: `dietary_category IN ('veg', 'egg', 'nonveg')`; `ck_dishes_non_negative_price`: `price_paise >= 0`; `ck_dishes_valid_prep_time`: `prep_time_minutes > 0 AND prep_time_minutes <= 240`; `ck_dishes_jain_requires_veg`: `NOT is_jain_friendly OR dietary_category = 'veg'`; `ck_dishes_valid_rating`: `rating >= 0 AND rating <= 5`
**Indexes:** `ix_dishes_allergens_gin` (allergens); `ix_dishes_diet_price` (dietary_category, price_paise); `ix_dishes_restaurant_available` (restaurant_id, is_available)

## `twiggy.inference_usage`
**Purpose:** Token and fractional-paise LLM inference cost accounting.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `conversation_id` | `UUID` | YES | `—` | — | `twiggy.conversations.id` | — |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.users.id` | — |
| `model_provider` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `model_identifier` | `VARCHAR(128)` | NO | `—` | — | `—` | — |
| `input_tokens` | `INTEGER` | YES | `—` | — | `—` | — |
| `output_tokens` | `INTEGER` | YES | `—` | — | `—` | — |
| `duration_ms` | `INTEGER` | NO | `—` | — | `—` | — |
| `cost_paise_exact` | `NUMERIC(14, 6)` | YES | `—` | — | `—` | — |
| `currency` | `VARCHAR(3)` | NO | `'INR'` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_inference_usage_user_id_users` (user_id -> twiggy.users.id); `fk_inference_usage_conversation_id_conversations` (conversation_id -> twiggy.conversations.id)
**Check Constraints:** `ck_inference_usage_non_negative_output_tokens`: `output_tokens IS NULL OR output_tokens >= 0`; `ck_inference_usage_non_negative_input_tokens`: `input_tokens IS NULL OR input_tokens >= 0`; `ck_inference_usage_non_negative_duration`: `duration_ms >= 0`; `ck_inference_usage_non_negative_cost`: `cost_paise_exact IS NULL OR cost_paise_exact >= 0`
**Indexes:** `ix_inference_usage_user_created` (user_id, created_at)

## `twiggy.notifications`
**Purpose:** Durable customer notifications backed by PostgreSQL.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.users.id` | — |
| `notification_type` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `resource_type` | `VARCHAR(64)` | YES | `—` | — | `—` | — |
| `resource_id` | `VARCHAR(128)` | YES | `—` | — | `—` | — |
| `title` | `VARCHAR(200)` | NO | `—` | — | `—` | — |
| `body` | `TEXT` | NO | `—` | — | `—` | — |
| `is_read` | `BOOLEAN` | NO | `false` | — | `—` | — |
| `read_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_notifications_user_id_users` (user_id -> twiggy.users.id)
**Indexes:** `ix_notifications_unread_user_created` (user_id, created_at)

## `twiggy.order_constraints`
**Purpose:** Structured safety and preference constraints bound to a user/cart.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.carts.user_id, twiggy.users.id` | — |
| `cart_id` | `UUID` | YES | `—` | — | `twiggy.carts.id` | — |
| `required_diet` | `VARCHAR(32)` | YES | `—` | — | `—` | — |
| `additional_allergens` | `VARCHAR(32)[]` | NO | `'{}'::text[]` | — | `—` | — |
| `max_budget_paise` | `BIGINT` | YES | `—` | — | `—` | — |
| `price_comparison` | `VARCHAR(8)` | YES | `—` | — | `—` | — |
| `max_eta_minutes` | `INTEGER` | YES | `—` | — | `—` | — |
| `spice_preference` | `VARCHAR(32)` | YES | `—` | — | `—` | — |
| `cuisine_preferences` | `VARCHAR(64)[]` | NO | `'{}'::text[]` | — | `—` | — |
| `version` | `INTEGER` | NO | `1` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_order_constraints_user_cart` (user_id, cart_id)
**Foreign Keys:** `fk_order_constraints_cart_user` (cart_id, user_id -> twiggy.carts.id, twiggy.carts.user_id); `fk_order_constraints_user_id_users` (user_id -> twiggy.users.id)
**Check Constraints:** `ck_order_constraints_valid_max_eta`: `max_eta_minutes IS NULL OR (max_eta_minutes > 0 AND max_eta_minutes <= 240)`; `ck_order_constraints_valid_additional_allergens`: `additional_allergens::text[] <@ ARRAY['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish']::text[]`; `ck_order_constraints_non_negative_max_budget`: `max_budget_paise IS NULL OR max_budget_paise >= 0`; `ck_order_constraints_valid_price_comparison`: `price_comparison IS NULL OR price_comparison IN ('lt', 'lte')`; `ck_order_constraints_positive_version`: `version >= 1`; `ck_order_constraints_valid_required_diet`: `required_diet IS NULL OR required_diet IN ('veg', 'jain', 'eggetarian', 'nonveg')`

## `twiggy.order_items`
**Purpose:** Immutable historical dish and price snapshots at checkout time.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `order_id` | `UUID` | NO | `—` | — | `twiggy.orders.id` | — |
| `dish_id` | `VARCHAR(32)` | NO | `—` | — | `twiggy.dishes.id` | — |
| `dish_name_snapshot` | `VARCHAR(200)` | NO | `—` | — | `—` | — |
| `dietary_category_snapshot` | `VARCHAR(16)` | NO | `—` | — | `—` | — |
| `is_jain_friendly_snapshot` | `BOOLEAN` | NO | `—` | — | `—` | — |
| `allergens_snapshot` | `VARCHAR(32)[]` | YES | `—` | — | `—` | — |
| `unit_price_paise` | `BIGINT` | NO | `—` | — | `—` | — |
| `quantity` | `INTEGER` | NO | `—` | — | `—` | — |
| `line_total_paise` | `BIGINT` | NO | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_order_items_order_id_orders` (order_id -> twiggy.orders.id); `fk_order_items_dish_id_dishes` (dish_id -> twiggy.dishes.id)
**Check Constraints:** `ck_order_items_valid_allergens_snapshot`: `allergens_snapshot IS NULL OR allergens_snapshot::text[] <@ ARRAY['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish']::text[]`; `ck_order_items_non_negative_unit_price`: `unit_price_paise >= 0`; `ck_order_items_positive_quantity`: `quantity >= 1`; `ck_order_items_valid_dietary_snapshot`: `dietary_category_snapshot IN ('veg', 'egg', 'nonveg')`; `ck_order_items_consistent_line_total`: `line_total_paise = unit_price_paise * quantity`
**Indexes:** `ix_order_items_order_id` (order_id)

## `twiggy.order_status_events`
**Purpose:** Append-only order lifecycle transition history.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `order_id` | `UUID` | NO | `—` | — | `twiggy.orders.id` | — |
| `previous_status` | `VARCHAR(32)` | YES | `—` | — | `—` | — |
| `new_status` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `event_source` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `metadata_json` | `JSONB` | YES | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_order_status_events_order_id_orders` (order_id -> twiggy.orders.id)
**Check Constraints:** `ck_order_status_events_valid_new_status`: `new_status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')`; `ck_order_status_events_valid_previous_status`: `previous_status IS NULL OR previous_status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')`
**Indexes:** `ix_order_status_events_order_created` (order_id, created_at)

## `twiggy.orders`
**Purpose:** Customer orders bound 1:1 to checked-out carts and consumed confirmations.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `order_number` | `VARCHAR(32)` | NO | `—` | — | `—` | YES |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.carts.user_id, twiggy.checkout_confirmations.user_id` | — |
| `restaurant_id` | `VARCHAR(32)` | NO | `—` | — | `twiggy.checkout_confirmations.restaurant_id, twiggy.carts.restaurant_id` | — |
| `cart_id` | `UUID` | NO | `—` | — | `twiggy.carts.id` | YES |
| `checkout_confirmation_id` | `UUID` | NO | `—` | — | `twiggy.checkout_confirmations.id` | YES |
| `status` | `VARCHAR(32)` | NO | `'PLACED'` | — | `—` | — |
| `subtotal_paise` | `BIGINT` | NO | `—` | — | `—` | — |
| `delivery_fee_paise` | `BIGINT` | NO | `0` | — | `—` | — |
| `total_paise` | `BIGINT` | NO | `—` | — | `—` | — |
| `delivery_snapshot` | `JSONB` | NO | `—` | — | `—` | — |
| `estimated_eta_minutes` | `INTEGER` | NO | `—` | — | `—` | — |
| `next_transition_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_orders_cart_id` (cart_id); `uq_orders_id_user` (id, user_id); `uq_orders_id_restaurant` (id, restaurant_id); `uq_orders_id_user_rest` (id, user_id, restaurant_id); `uq_orders_order_number` (order_number); `uq_orders_checkout_confirmation_id` (checkout_confirmation_id)
**Foreign Keys:** `fk_orders_confirmation_user_rest` (checkout_confirmation_id, user_id, restaurant_id -> twiggy.checkout_confirmations.id, twiggy.checkout_confirmations.user_id, twiggy.checkout_confirmations.restaurant_id); `fk_orders_cart_user_rest` (cart_id, user_id, restaurant_id -> twiggy.carts.id, twiggy.carts.user_id, twiggy.carts.restaurant_id)
**Check Constraints:** `ck_orders_total_equals_subtotal_plus_fee`: `total_paise = subtotal_paise + delivery_fee_paise`; `ck_orders_non_negative_subtotal`: `subtotal_paise >= 0`; `ck_orders_valid_eta`: `estimated_eta_minutes > 0 AND estimated_eta_minutes <= 360`; `ck_orders_non_negative_delivery_fee`: `delivery_fee_paise >= 0`; `ck_orders_valid_status`: `status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')`; `ck_orders_non_negative_total`: `total_paise >= 0`
**Indexes:** `ix_orders_status_next_transition` (status, next_transition_at); `ix_orders_user_created` (user_id, created_at)

## `twiggy.outbox_events`
**Purpose:** Transactional outbox for reliable asynchronous event processing.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `aggregate_type` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `aggregate_id` | `VARCHAR(128)` | NO | `—` | — | `—` | — |
| `event_type` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `payload` | `JSONB` | NO | `—` | — | `—` | — |
| `status` | `VARCHAR(32)` | NO | `'pending'` | — | `—` | — |
| `available_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `attempt_count` | `INTEGER` | NO | `0` | — | `—` | — |
| `processed_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `last_error` | `VARCHAR(500)` | YES | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Check Constraints:** `ck_outbox_events_non_negative_attempts`: `attempt_count >= 0`; `ck_outbox_events_valid_status`: `status IN ('pending', 'processing', 'retry', 'processed', 'dead_letter')`
**Indexes:** `ix_outbox_pending_due` (available_at, created_at)

## `twiggy.payment_sessions`
**Purpose:** Optional hosted checkout sessions separate from order state.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `order_id` | `UUID` | NO | `—` | — | `twiggy.orders.id` | — |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.orders.user_id` | — |
| `provider` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `provider_session_id` | `VARCHAR(128)` | NO | `—` | — | `—` | — |
| `amount_paise` | `BIGINT` | NO | `—` | — | `—` | — |
| `currency` | `VARCHAR(3)` | NO | `'INR'` | — | `—` | — |
| `status` | `VARCHAR(32)` | NO | `'created'` | — | `—` | — |
| `idempotency_key` | `VARCHAR(128)` | NO | `—` | — | `—` | YES |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | NO | `—` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_payment_sessions_idempotency_key` (idempotency_key); `uq_payment_sessions_provider_ref` (provider, provider_session_id)
**Foreign Keys:** `fk_payment_sessions_order_user` (order_id, user_id -> twiggy.orders.id, twiggy.orders.user_id)
**Check Constraints:** `ck_payment_sessions_valid_status`: `status IN ('created', 'pending', 'authorized', 'captured', 'failed', 'expired', 'refunded')`; `ck_payment_sessions_expires_after_creation`: `expires_at > created_at`; `ck_payment_sessions_non_negative_amount`: `amount_paise >= 0`
**Indexes:** `ix_payment_sessions_order_id` (order_id)

## `twiggy.payment_webhook_events`
**Purpose:** Deduplicated inbound payment provider webhook events.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `provider` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `provider_event_id` | `VARCHAR(128)` | NO | `—` | — | `—` | — |
| `event_type` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `processing_status` | `VARCHAR(32)` | NO | `'received'` | — | `—` | — |
| `payload_sanitized` | `JSONB` | NO | `—` | — | `—` | — |
| `processed_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_payment_webhook_events_provider_event` (provider, provider_event_id)
**Check Constraints:** `ck_payment_webhook_events_valid_processing_status`: `processing_status IN ('received', 'processed', 'ignored', 'failed')`

## `twiggy.payments`
**Purpose:** Optional authoritative payment records verified via webhooks.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `payment_session_id` | `UUID` | NO | `—` | — | `twiggy.payment_sessions.id` | — |
| `order_id` | `UUID` | NO | `—` | — | `twiggy.orders.id` | — |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.orders.user_id` | — |
| `provider` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `provider_payment_id` | `VARCHAR(128)` | NO | `—` | — | `—` | — |
| `amount_paise` | `BIGINT` | NO | `—` | — | `—` | — |
| `currency` | `VARCHAR(3)` | NO | `'INR'` | — | `—` | — |
| `status` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `verified_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_payments_provider_ref` (provider, provider_payment_id)
**Foreign Keys:** `fk_payments_order_user` (order_id, user_id -> twiggy.orders.id, twiggy.orders.user_id); `fk_payments_payment_session_id_payment_sessions` (payment_session_id -> twiggy.payment_sessions.id)
**Check Constraints:** `ck_payments_non_negative_amount`: `amount_paise >= 0`; `ck_payments_valid_status`: `status IN ('created', 'pending', 'authorized', 'captured', 'failed', 'expired', 'refunded')`
**Indexes:** `ix_payments_order_id` (order_id)

## `twiggy.refunds`
**Purpose:** Optional refund records linked to payments and orders.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `payment_id` | `UUID` | NO | `—` | — | `twiggy.payments.id` | — |
| `order_id` | `UUID` | NO | `—` | — | `twiggy.orders.id` | — |
| `provider` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `provider_refund_id` | `VARCHAR(128)` | YES | `—` | — | `—` | — |
| `amount_paise` | `BIGINT` | NO | `—` | — | `—` | — |
| `status` | `VARCHAR(32)` | NO | `'requested'` | — | `—` | — |
| `reason` | `VARCHAR(255)` | YES | `—` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_refunds_provider_ref` (provider, provider_refund_id)
**Foreign Keys:** `fk_refunds_order_id_orders` (order_id -> twiggy.orders.id); `fk_refunds_payment_id_payments` (payment_id -> twiggy.payments.id)
**Check Constraints:** `ck_refunds_valid_status`: `status IN ('requested', 'processing', 'succeeded', 'failed')`; `ck_refunds_positive_amount`: `amount_paise > 0`
**Indexes:** `ix_refunds_order_id` (order_id)

## `twiggy.restaurant_memberships`
**Purpose:** Operator-to-restaurant authorization bindings.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.users.id` | — |
| `restaurant_id` | `VARCHAR(32)` | NO | `—` | — | `twiggy.restaurants.id` | — |
| `membership_role` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `status` | `VARCHAR(32)` | NO | `'active'` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_restaurant_memberships_user_rest` (user_id, restaurant_id)
**Foreign Keys:** `fk_restaurant_memberships_user_id_users` (user_id -> twiggy.users.id); `fk_restaurant_memberships_restaurant_id_restaurants` (restaurant_id -> twiggy.restaurants.id)
**Check Constraints:** `ck_restaurant_memberships_valid_membership_role`: `membership_role IN ('owner', 'manager', 'staff')`; `ck_restaurant_memberships_valid_membership_status`: `status IN ('active', 'suspended', 'revoked')`
**Indexes:** `ix_restaurant_memberships_restaurant` (restaurant_id, status)

## `twiggy.restaurant_order_operations`
**Purpose:** Restaurant-scoped fulfillment state for future operator dashboard.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `order_id` | `UUID` | NO | `—` | — | `twiggy.orders.id` | YES |
| `restaurant_id` | `VARCHAR(32)` | NO | `—` | — | `twiggy.orders.restaurant_id` | — |
| `operator_user_id` | `UUID` | YES | `—` | — | `twiggy.users.id` | — |
| `status` | `VARCHAR(32)` | NO | `'pending_acceptance'` | — | `—` | — |
| `accepted_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `prep_started_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `estimated_ready_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `actual_ready_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `rejection_reason` | `VARCHAR(255)` | YES | `—` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_restaurant_order_operations_order_id` (order_id)
**Foreign Keys:** `fk_rest_ops_order_restaurant` (order_id, restaurant_id -> twiggy.orders.id, twiggy.orders.restaurant_id); `fk_restaurant_order_operations_operator_user_id_users` (operator_user_id -> twiggy.users.id)
**Check Constraints:** `ck_restaurant_order_operations_valid_status`: `status IN ('pending_acceptance', 'accepted', 'preparing', 'ready_for_pickup', 'rejected', 'cancelled')`
**Indexes:** `ix_rest_ops_restaurant_status` (restaurant_id, status)

## `twiggy.restaurants`
**Purpose:** Restaurant catalogue preserving original dataset IDs and availability.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `VARCHAR(32)` | NO | `—` | YES | `—` | — |
| `name` | `VARCHAR(200)` | NO | `—` | — | `—` | — |
| `city` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `cuisine` | `VARCHAR(128)` | NO | `—` | — | `—` | — |
| `rating` | `NUMERIC(3, 2)` | NO | `—` | — | `—` | — |
| `latitude` | `NUMERIC(9, 6)` | NO | `—` | — | `—` | — |
| `longitude` | `NUMERIC(9, 6)` | NO | `—` | — | `—` | — |
| `is_open` | `BOOLEAN` | NO | `true` | — | `—` | — |
| `raw_description` | `TEXT` | YES | `—` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Check Constraints:** `ck_restaurants_valid_rating`: `rating >= 0 AND rating <= 5`; `ck_restaurants_valid_latitude`: `latitude >= -90 AND latitude <= 90`; `ck_restaurants_valid_longitude`: `longitude >= -180 AND longitude <= 180`
**Indexes:** `ix_restaurants_city_cuisine` (city, cuisine); `ix_restaurants_city_open` (city, is_open)

## `twiggy.rider_location_events`
**Purpose:** Append-only rider location telemetry (simulated vs device GPS).

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `rider_id` | `UUID` | NO | `—` | — | `twiggy.riders.id` | — |
| `assignment_id` | `UUID` | YES | `—` | — | `twiggy.delivery_assignments.id` | — |
| `latitude` | `NUMERIC(9, 6)` | NO | `—` | — | `—` | — |
| `longitude` | `NUMERIC(9, 6)` | NO | `—` | — | `—` | — |
| `location_source` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `recorded_at` | `TIMESTAMP WITH TIME ZONE` | NO | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_rider_location_events_assignment_id_delivery_assignments` (assignment_id -> twiggy.delivery_assignments.id); `fk_rider_location_events_rider_id_riders` (rider_id -> twiggy.riders.id)
**Check Constraints:** `ck_rider_location_events_valid_latitude`: `latitude >= -90 AND latitude <= 90`; `ck_rider_location_events_valid_longitude`: `longitude >= -180 AND longitude <= 180`; `ck_rider_location_events_valid_location_source`: `location_source IN ('simulated', 'device_gps')`
**Indexes:** `ix_rider_location_events_rider_recorded` (rider_id, recorded_at)

## `twiggy.riders`
**Purpose:** Delivery partner profiles and availability.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `user_id` | `UUID` | YES | `—` | — | `twiggy.users.id` | YES |
| `display_name` | `VARCHAR(120)` | NO | `—` | — | `—` | — |
| `city` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `availability` | `VARCHAR(32)` | NO | `'offline'` | — | `—` | — |
| `current_latitude` | `NUMERIC(9, 6)` | YES | `—` | — | `—` | — |
| `current_longitude` | `NUMERIC(9, 6)` | YES | `—` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_riders_user_id` (user_id)
**Foreign Keys:** `fk_riders_user_id_users` (user_id -> twiggy.users.id)
**Check Constraints:** `ck_riders_valid_longitude`: `current_longitude IS NULL OR (current_longitude >= -180 AND current_longitude <= 180)`; `ck_riders_valid_availability`: `availability IN ('offline', 'available', 'busy')`; `ck_riders_valid_latitude`: `current_latitude IS NULL OR (current_latitude >= -90 AND current_latitude <= 90)`
**Indexes:** `ix_riders_city_availability` (city, availability)

## `twiggy.security_incidents`
**Purpose:** Security incidents separating user-input vs restaurant-content origins.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `user_id` | `UUID` | YES | `—` | — | `twiggy.users.id` | — |
| `restaurant_id` | `VARCHAR(32)` | YES | `—` | — | `twiggy.restaurants.id` | — |
| `source` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `category` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `severity` | `VARCHAR(16)` | NO | `—` | — | `—` | — |
| `detection_method` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `model_version_id` | `UUID` | YES | `—` | — | `twiggy.security_model_versions.id` | — |
| `risk_score` | `NUMERIC(5, 4)` | YES | `—` | — | `—` | — |
| `review_status` | `VARCHAR(32)` | NO | `'unreviewed'` | — | `—` | — |
| `request_id` | `VARCHAR(128)` | YES | `—` | — | `—` | — |
| `redacted_metadata` | `JSONB` | YES | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_security_incidents_model_version_id_security_model_versions` (model_version_id -> twiggy.security_model_versions.id); `fk_security_incidents_user_id_users` (user_id -> twiggy.users.id); `fk_security_incidents_restaurant_id_restaurants` (restaurant_id -> twiggy.restaurants.id)
**Check Constraints:** `ck_security_incidents_valid_source`: `source IN ('user_input', 'restaurant_content', 'tool_argument', 'auth')`; `ck_security_incidents_valid_severity`: `severity IN ('low', 'medium', 'high', 'critical')`; `ck_security_incidents_valid_review_status`: `review_status IN ('unreviewed', 'confirmed_benign', 'confirmed_malicious')`; `ck_security_incidents_valid_risk_score`: `risk_score IS NULL OR (risk_score >= 0 AND risk_score <= 1)`
**Indexes:** `ix_security_incidents_source_severity` (source, severity, created_at)

## `twiggy.security_model_versions`
**Purpose:** Registered Twiggy Shield classifier metadata.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `version_tag` | `VARCHAR(64)` | NO | `—` | — | `—` | YES |
| `threshold` | `NUMERIC(5, 4)` | NO | `—` | — | `—` | — |
| `metrics_json` | `JSONB` | YES | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_security_model_versions_version_tag` (version_tag)
**Check Constraints:** `ck_security_model_versions_valid_threshold`: `threshold >= 0 AND threshold <= 1`

## `twiggy.support_ticket_events`
**Purpose:** Append-only support ticket event timeline.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `ticket_id` | `UUID` | NO | `—` | — | `twiggy.support_tickets.id` | — |
| `actor_user_id` | `UUID` | YES | `—` | — | `twiggy.users.id` | — |
| `event_type` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `note` | `TEXT` | YES | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_support_ticket_events_actor_user_id_users` (actor_user_id -> twiggy.users.id); `fk_support_ticket_events_ticket_id_support_tickets` (ticket_id -> twiggy.support_tickets.id)
**Indexes:** `ix_support_ticket_events_ticket_created` (ticket_id, created_at)

## `twiggy.support_tickets`
**Purpose:** Customer support tickets with composite order ownership enforcement.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.users.id, twiggy.orders.user_id` | — |
| `order_id` | `UUID` | YES | `—` | — | `twiggy.orders.id` | — |
| `issue_category` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `status` | `VARCHAR(32)` | NO | `'open'` | — | `—` | — |
| `priority` | `VARCHAR(32)` | NO | `'medium'` | — | `—` | — |
| `assigned_operator_id` | `UUID` | YES | `—` | — | `twiggy.users.id` | — |
| `resolution` | `TEXT` | YES | `—` | — | `—` | — |
| `resolved_at` | `TIMESTAMP WITH TIME ZONE` | YES | `—` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_support_tickets_user_id_users` (user_id -> twiggy.users.id); `fk_support_tickets_order_user` (order_id, user_id -> twiggy.orders.id, twiggy.orders.user_id); `fk_support_tickets_assigned_operator_id_users` (assigned_operator_id -> twiggy.users.id)
**Check Constraints:** `ck_support_tickets_valid_status`: `status IN ('open', 'in_progress', 'resolved', 'closed')`; `ck_support_tickets_valid_priority`: `priority IN ('low', 'medium', 'high', 'urgent')`
**Indexes:** `ix_support_tickets_user_status` (user_id, status)

## `twiggy.tool_execution_logs`
**Purpose:** Sanitized telemetry for MCP and agent tool invocations.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `conversation_id` | `UUID` | YES | `—` | — | `twiggy.conversations.id` | — |
| `message_id` | `UUID` | YES | `—` | — | `twiggy.conversation_messages.id` | — |
| `user_id` | `UUID` | NO | `—` | — | `twiggy.users.id` | — |
| `tool_name` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `request_id` | `VARCHAR(128)` | NO | `—` | — | `—` | — |
| `status` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `duration_ms` | `INTEGER` | NO | `—` | — | `—` | — |
| `error_code` | `VARCHAR(64)` | YES | `—` | — | `—` | — |
| `redacted_metadata` | `JSONB` | YES | `—` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_tool_execution_logs_message_id_conversation_messages` (message_id -> twiggy.conversation_messages.id); `fk_tool_execution_logs_conversation_id_conversations` (conversation_id -> twiggy.conversations.id); `fk_tool_execution_logs_user_id_users` (user_id -> twiggy.users.id)
**Check Constraints:** `ck_tool_execution_logs_non_negative_duration`: `duration_ms >= 0`; `ck_tool_execution_logs_valid_status`: `status IN ('succeeded', 'failed', 'denied')`
**Indexes:** `ix_tool_logs_conv_created` (conversation_id, created_at); `ix_tool_logs_request_id` (request_id)

## `twiggy.user_profiles`
**Purpose:** Persistent dietary, allergen, city, and default budget preferences.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `user_id` | `UUID` | NO | `—` | YES | `twiggy.users.id` | — |
| `diet` | `VARCHAR(32)` | NO | `'veg'` | — | `—` | — |
| `restricted_allergens` | `VARCHAR(32)[]` | NO | `'{}'::text[]` | — | `—` | — |
| `default_budget_paise` | `BIGINT` | YES | `—` | — | `—` | — |
| `city` | `VARCHAR(64)` | NO | `—` | — | `—` | — |
| `version` | `INTEGER` | NO | `1` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Foreign Keys:** `fk_user_profiles_user_id_users` (user_id -> twiggy.users.id)
**Check Constraints:** `ck_user_profiles_positive_version`: `version >= 1`; `ck_user_profiles_valid_diet`: `diet IN ('veg', 'jain', 'eggetarian', 'nonveg')`; `ck_user_profiles_valid_restricted_allergens`: `restricted_allergens::text[] <@ ARRAY['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish']::text[]`; `ck_user_profiles_non_negative_budget`: `default_budget_paise IS NULL OR default_budget_paise >= 0`

## `twiggy.users`
**Purpose:** Internal user identity mapped from Supabase Auth or evaluation tokens.

| Column | PostgreSQL Type | Nullable | Default | PK | FK | Unique |
| --- | --- | --- | --- | --- | --- | --- |
| `id` | `UUID` | NO | `—` | YES | `—` | — |
| `supabase_user_id` | `UUID` | YES | `—` | — | `—` | YES |
| `account_type` | `VARCHAR(32)` | NO | `—` | — | `—` | — |
| `account_status` | `VARCHAR(32)` | NO | `'active'` | — | `—` | — |
| `role` | `VARCHAR(32)` | NO | `'CUSTOMER'` | — | `—` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | NO | `now()` | — | `—` | — |

**Unique Constraints:** `uq_users_supabase_user_id` (supabase_user_id)
**Check Constraints:** `ck_users_valid_account_type`: `account_type IN ('registered', 'evaluation')`; `ck_users_subject_matches_account_type`: `(account_type = 'registered' AND supabase_user_id IS NOT NULL) OR (account_type = 'evaluation' AND supabase_user_id IS NULL)`; `ck_users_eval_user_customer_only`: `account_type != 'evaluation' OR role = 'CUSTOMER'`; `ck_users_valid_account_status`: `account_status IN ('active', 'suspended', 'deleted')`; `ck_users_valid_role`: `role IN ('CUSTOMER', 'RESTAURANT_OPERATOR', 'DELIVERY_PARTNER', 'ADMIN')`
