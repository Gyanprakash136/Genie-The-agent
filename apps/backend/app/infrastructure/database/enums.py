"""Domain enumerations and canonical database value sets."""

from __future__ import annotations

from enum import StrEnum

CANONICAL_ALLERGENS: tuple[str, ...] = (
    "dairy",
    "gluten",
    "soy",
    "peanut",
    "tree_nut",
    "egg",
    "shellfish",
)


class AccountType(StrEnum):
    REGISTERED = "registered"
    EVALUATION = "evaluation"


class AccountStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    DELETED = "deleted"


class UserRole(StrEnum):
    CUSTOMER = "CUSTOMER"
    RESTAURANT_OPERATOR = "RESTAURANT_OPERATOR"
    DELIVERY_PARTNER = "DELIVERY_PARTNER"
    ADMIN = "ADMIN"


class DietType(StrEnum):
    VEG = "veg"
    JAIN = "jain"
    EGGETARIAN = "eggetarian"
    NONVEG = "nonveg"


class DishDietaryCategory(StrEnum):
    VEG = "veg"
    EGG = "egg"
    NONVEG = "nonveg"


class TokenType(StrEnum):
    MCP_BEARER = "mcp_bearer"
    EVAL_BEARER = "eval_bearer"


class MembershipRole(StrEnum):
    OWNER = "owner"
    MANAGER = "manager"
    STAFF = "staff"


class MembershipStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    REVOKED = "revoked"


class CartStatus(StrEnum):
    ACTIVE = "active"
    CHECKED_OUT = "checked_out"
    ABANDONED = "abandoned"


class PriceComparison(StrEnum):
    LT = "lt"
    LTE = "lte"


class ApprovalStage(StrEnum):
    INITIAL_PENDING = "initial_pending"
    FIRST_APPROVED = "first_approved"
    SECOND_APPROVAL_REQUIRED = "second_approval_required"
    SECOND_APPROVED = "second_approved"
    CONSUMED = "consumed"
    INVALIDATED = "invalidated"
    EXPIRED = "expired"


class ChallengeStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    INVALIDATED = "invalidated"


class ApprovalDecision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"
    INVALIDATED = "invalidated"
    EXPIRED = "expired"


class OrderStatus(StrEnum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class PaymentStatus(StrEnum):
    CREATED = "created"
    PENDING = "pending"
    AUTHORIZED = "authorized"
    CAPTURED = "captured"
    FAILED = "failed"
    EXPIRED = "expired"
    REFUNDED = "refunded"


class WebhookProcessingStatus(StrEnum):
    RECEIVED = "received"
    PROCESSED = "processed"
    IGNORED = "ignored"
    FAILED = "failed"


class RefundStatus(StrEnum):
    REQUESTED = "requested"
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class RestaurantOperationStatus(StrEnum):
    PENDING_ACCEPTANCE = "pending_acceptance"
    ACCEPTED = "accepted"
    PREPARING = "preparing"
    READY_FOR_PICKUP = "ready_for_pickup"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class RiderAvailability(StrEnum):
    OFFLINE = "offline"
    AVAILABLE = "available"
    BUSY = "busy"


class DeliveryAssignmentStatus(StrEnum):
    ASSIGNED = "assigned"
    PICKED_UP = "picked_up"
    IN_TRANSIT = "in_transit"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class LocationSource(StrEnum):
    SIMULATED = "simulated"
    DEVICE_GPS = "device_gps"


class SupportTicketStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"


class SupportTicketPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class ConversationStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"
    SYSTEM = "system"


class ToolExecutionStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    DENIED = "denied"


class SecurityIncidentSource(StrEnum):
    USER_INPUT = "user_input"
    RESTAURANT_CONTENT = "restaurant_content"
    TOOL_ARGUMENT = "tool_argument"
    AUTH = "auth"


class SecuritySeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class SecurityReviewStatus(StrEnum):
    UNREVIEWED = "unreviewed"
    CONFIRMED_BENIGN = "confirmed_benign"
    CONFIRMED_MALICIOUS = "confirmed_malicious"


class OutboxStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    RETRY = "retry"
    PROCESSED = "processed"
    DEAD_LETTER = "dead_letter"
