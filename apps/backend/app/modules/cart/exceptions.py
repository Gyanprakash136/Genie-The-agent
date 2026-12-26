"""Structured policy and cart domain exceptions."""

from __future__ import annotations

from app.core.exceptions import AppError, ConflictError, ResourceNotFoundError, ValidationError
from fastapi import status


class CartRestaurantConflictError(ConflictError):
    error_code = "CART_RESTAURANT_CONFLICT"
    default_message = "Your active cart already contains items from a different restaurant."


class CartVersionConflictError(ConflictError):
    error_code = "CART_VERSION_CONFLICT"
    default_message = "The cart was modified concurrently; please refresh and retry."


class IdempotencyConflictError(ConflictError):
    error_code = "IDEMPOTENCY_CONFLICT"
    default_message = "This idempotency key was already used with a different request payload."


class CartItemNotFoundError(ResourceNotFoundError):
    error_code = "CART_ITEM_NOT_FOUND"
    default_message = "The requested cart item was not found."


class DishNotFoundError(ResourceNotFoundError):
    error_code = "DISH_NOT_FOUND"
    default_message = "The requested dish was not found."


class DishUnavailableError(ConflictError):
    error_code = "DISH_UNAVAILABLE"
    default_message = "This dish is currently unavailable."


class RestaurantClosedError(ConflictError):
    error_code = "RESTAURANT_CLOSED"
    default_message = "This restaurant is currently closed and cannot accept new items."


class InvalidQuantityError(ValidationError):
    error_code = "INVALID_QUANTITY"
    default_message = "Item quantity must be between 1 and 50."


class InvalidConstraintError(ValidationError):
    error_code = "INVALID_CONSTRAINT"
    default_message = "The requested constraint update is invalid."


class PolicyViolationError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    error_code = "POLICY_VIOLATION"
    default_message = "The requested operation violates an active food safety or budget policy."
