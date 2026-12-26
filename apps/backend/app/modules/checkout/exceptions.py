"""Structured checkout and approval domain exceptions."""

from __future__ import annotations

from app.core.exceptions import ConflictError, ResourceNotFoundError, ValidationError


class CartEmptyError(ValidationError):
    error_code = "CART_EMPTY"
    default_message = "Cannot preview or place an order with an empty cart."


class CartNotActiveError(ConflictError):
    error_code = "CART_NOT_ACTIVE"
    default_message = "The active shopping cart is no longer active."


class CheckoutPriceChangedError(ConflictError):
    error_code = "CHECKOUT_PRICE_CHANGED"
    default_message = (
        "Catalogue prices changed since your preview; please generate a fresh preview."
    )


class BudgetExceededError(ValidationError):
    error_code = "BUDGET_EXCEEDED"
    default_message = "Order total exceeds your active spending limit."


class EtaConstraintExceededError(ValidationError):
    error_code = "ETA_CONSTRAINT_EXCEEDED"
    default_message = "Estimated delivery time exceeds your maximum ETA constraint."


class ConfirmationRequiredError(ValidationError):
    error_code = "CONFIRMATION_REQUIRED"
    default_message = "A valid checkout confirmation ID is required to place an order."


class ConfirmationInvalidError(ValidationError):
    error_code = "CONFIRMATION_INVALID"
    default_message = "The provided checkout confirmation is invalid."


class ConfirmationExpiredError(ConflictError):
    error_code = "CONFIRMATION_EXPIRED"
    default_message = "The checkout confirmation has expired; please generate a fresh preview."


class ConfirmationAlreadyUsedError(ConflictError):
    error_code = "CONFIRMATION_ALREADY_USED"
    default_message = "This checkout confirmation has already been used."


class ConfirmationInvalidatedError(ConflictError):
    error_code = "CONFIRMATION_INVALIDATED"
    default_message = (
        "The checkout confirmation was invalidated by a subsequent change; "
        "please generate a fresh preview."
    )


class SecondApprovalRequiredError(ConflictError):
    error_code = "SECOND_APPROVAL_REQUIRED"
    default_message = (
        "Orders exceeding INR 2,000 require an additional confirmation before placement."
    )


class ApprovalChallengeNotFoundError(ResourceNotFoundError):
    error_code = "APPROVAL_CHALLENGE_NOT_FOUND"
    default_message = "The requested approval challenge was not found."


class ApprovalExpiredError(ConflictError):
    error_code = "APPROVAL_EXPIRED"
    default_message = "The high-value approval challenge has expired; please preview again."


class ApprovalDeclinedError(ConflictError):
    error_code = "APPROVAL_DECLINED"
    default_message = "The high-value approval challenge was declined."


class OrderAlreadyPlacedError(ConflictError):
    error_code = "ORDER_ALREADY_PLACED"
    default_message = "An order has already been placed for this checkout."
