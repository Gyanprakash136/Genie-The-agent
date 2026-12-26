"""Central ORM model registry ensuring Base.metadata discovers all domain tables."""

from __future__ import annotations

from app.infrastructure.events.models import Notification, OutboxEvent
from app.modules.cart.models import Cart, CartItem, OrderConstraint
from app.modules.catalogue.models import Dish, Restaurant
from app.modules.checkout.models import (
    ApprovalEvent,
    AuthorizationChallenge,
    CheckoutConfirmation,
)
from app.modules.conversations.models import (
    Conversation,
    ConversationMessage,
    InferenceUsage,
    ToolExecutionLog,
)
from app.modules.identity.models import (
    AccessToken,
    Address,
    RestaurantMembership,
    User,
    UserProfile,
)
from app.modules.logistics.models import (
    DeliveryAssignment,
    DeliveryRoute,
    Rider,
    RiderLocationEvent,
)
from app.modules.orders.models import Order, OrderItem, OrderStatusEvent
from app.modules.payments.models import (
    Payment,
    PaymentSession,
    PaymentWebhookEvent,
    Refund,
)
from app.modules.restaurants.models import RestaurantOrderOperation
from app.modules.security.models import (
    AccountRiskState,
    AuditLog,
    SecurityIncident,
    SecurityModelVersion,
)
from app.modules.support.models import SupportTicket, SupportTicketEvent

__all__ = [
    "AccessToken",
    "AccountRiskState",
    "Address",
    "ApprovalEvent",
    "AuditLog",
    "AuthorizationChallenge",
    "Cart",
    "CartItem",
    "CheckoutConfirmation",
    "Conversation",
    "ConversationMessage",
    "DeliveryAssignment",
    "DeliveryRoute",
    "Dish",
    "InferenceUsage",
    "Notification",
    "Order",
    "OrderConstraint",
    "OrderItem",
    "OrderStatusEvent",
    "OutboxEvent",
    "Payment",
    "PaymentSession",
    "PaymentWebhookEvent",
    "Refund",
    "Restaurant",
    "RestaurantMembership",
    "RestaurantOrderOperation",
    "Rider",
    "RiderLocationEvent",
    "SecurityIncident",
    "SecurityModelVersion",
    "SupportTicket",
    "SupportTicketEvent",
    "ToolExecutionLog",
    "User",
    "UserProfile",
]
