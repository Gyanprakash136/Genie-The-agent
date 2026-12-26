"""Structured domain exceptions for order lifecycle, tracking, cancellation, and events."""

from __future__ import annotations

from app.core.exceptions import AppError, ConflictError, ResourceNotFoundError, ValidationError
from fastapi import status


class OrderNotFoundError(ResourceNotFoundError):
    error_code = "ORDER_NOT_FOUND"
    default_message = "The requested order was not found."


class OrderNotCancellableError(ConflictError):
    error_code = "ORDER_NOT_CANCELLABLE"
    default_message = "This order can no longer be cancelled after preparation has started."


class InvalidOrderTransitionError(ConflictError):
    error_code = "INVALID_ORDER_TRANSITION"
    default_message = "The requested order status transition is not permitted."


class OrderAlreadyCancelledError(ConflictError):
    error_code = "ORDER_ALREADY_CANCELLED"
    default_message = "This order has already been cancelled."


class InvalidEventCursorError(ValidationError):
    error_code = "INVALID_EVENT_CURSOR"
    default_message = "The supplied event cursor is invalid."


class EventStreamUnavailableError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "EVENT_STREAM_UNAVAILABLE"
    default_message = "The event stream is temporarily unavailable."
    retryable = True


class NotificationNotFoundError(ResourceNotFoundError):
    error_code = "NOTIFICATION_NOT_FOUND"
    default_message = "The requested notification was not found."
