"""Identity, authentication, and authorization exceptions."""

from __future__ import annotations

from app.core.exceptions import AuthenticationError, AuthorizationError


class TokenExpiredError(AuthenticationError):
    error_code = "TOKEN_EXPIRED"
    default_message = "The authentication token has expired."


class InvalidTokenError(AuthenticationError):
    error_code = "AUTHENTICATION_REQUIRED"
    default_message = "The provided authentication token is invalid."


class TokenRevokedError(AuthenticationError):
    error_code = "AUTHENTICATION_REQUIRED"
    default_message = "The authentication token has been revoked."


class InsufficientScopeError(AuthorizationError):
    error_code = "ACCESS_DENIED"
    default_message = "The credential lacks the required scope for this operation."


class AccountSuspendedError(AuthorizationError):
    error_code = "ACCESS_DENIED"
    default_message = "This account is not active."
