"""Centralized application exception hierarchy and REST error handlers."""

from __future__ import annotations

from contextvars import ContextVar

import structlog
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = structlog.get_logger(__name__)

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)
correlation_id_ctx: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def get_request_id() -> str | None:
    """Return the active request ID from contextvars."""
    return request_id_ctx.get()


class AppError(Exception):
    """Base exception for all controlled application errors."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_code: str = "INTERNAL_SERVER_ERROR"
    default_message: str = "An unexpected internal error occurred."
    retryable: bool = False

    def __init__(
        self,
        message: str | None = None,
        *,
        error_code: str | None = None,
        status_code: int | None = None,
        retryable: bool | None = None,
        details: dict[str, object] | None = None,
    ) -> None:
        self.message = message or self.default_message
        if error_code is not None:
            self.error_code = error_code
        if status_code is not None:
            self.status_code = status_code
        if retryable is not None:
            self.retryable = retryable
        self.details = details
        super().__init__(self.message)


class ValidationError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    error_code = "VALIDATION_ERROR"
    default_message = "The request contains invalid parameters."
    retryable = False


class AuthenticationError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "AUTHENTICATION_REQUIRED"
    default_message = "Authentication is required to access this resource."
    retryable = False


class AuthorizationError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "ACCESS_DENIED"
    default_message = "You do not have permission to perform this action."
    retryable = False


class ResourceNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "RESOURCE_NOT_FOUND"
    default_message = "The requested resource was not found."
    retryable = False


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "CONFLICT"
    default_message = "The request conflicts with the current resource state."
    retryable = False


class RateLimitExceededError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    error_code = "RATE_LIMIT_EXCEEDED"
    default_message = "Too many requests. Please try again later."
    retryable = True

    def __init__(
        self,
        message: str | None = None,
        *,
        retry_after_seconds: int = 1,
    ) -> None:
        self.retry_after_seconds = max(1, retry_after_seconds)
        super().__init__(message)


class ServiceUnavailableError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "SERVICE_UNAVAILABLE"
    default_message = "A required service is temporarily unavailable."
    retryable = True


class InternalServerError(AppError):
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_code = "INTERNAL_SERVER_ERROR"
    default_message = "An unexpected internal error occurred."
    retryable = False


def build_error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    retryable: bool,
    request_id: str | None,
    details: dict[str, object] | None = None,
) -> JSONResponse:
    """Build a consistent structured REST error response."""
    error_body: dict[str, object] = {
        "code": code,
        "message": message,
        "retryable": retryable,
    }
    if details is not None:
        error_body["details"] = details

    return JSONResponse(
        status_code=status_code,
        content={
            "success": False,
            "error": error_body,
            "request_id": request_id,
        },
    )


def _resolve_request_id(request: Request) -> str | None:
    return get_request_id() or getattr(request.state, "request_id", None)


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers for REST endpoints."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        request_id = _resolve_request_id(request)
        log_method = logger.error if exc.status_code >= 500 else logger.warning
        log_method(
            "application_error",
            error_code=exc.error_code,
            status_code=exc.status_code,
            exception_category=type(exc).__name__,
            request_id=request_id,
        )
        response = build_error_response(
            status_code=exc.status_code,
            code=exc.error_code,
            message=exc.message,
            retryable=exc.retryable,
            request_id=request_id,
            details=exc.details,
        )
        if isinstance(exc, RateLimitExceededError):
            response.headers["Retry-After"] = str(exc.retry_after_seconds)
        return response

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        request_id = _resolve_request_id(request)
        logger.warning(
            "request_validation_error",
            error_count=len(exc.errors()),
            exception_category="RequestValidationError",
            request_id=request_id,
        )
        return build_error_response(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="VALIDATION_ERROR",
            message="The request payload or parameters failed validation.",
            retryable=False,
            request_id=request_id,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        request_id = _resolve_request_id(request)
        code_map = {
            400: "BAD_REQUEST",
            401: "AUTHENTICATION_REQUIRED",
            403: "ACCESS_DENIED",
            404: "RESOURCE_NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            409: "CONFLICT",
            429: "RATE_LIMIT_EXCEEDED",
        }
        code = code_map.get(exc.status_code, "HTTP_ERROR")
        message = str(exc.detail) if exc.status_code < 500 else "An internal error occurred."
        logger.warning(
            "http_exception",
            error_code=code,
            status_code=exc.status_code,
            exception_category="StarletteHTTPException",
            request_id=request_id,
        )
        return build_error_response(
            status_code=exc.status_code,
            code=code,
            message=message,
            retryable=exc.status_code >= 500,
            request_id=request_id,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_exception(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        request_id = _resolve_request_id(request)
        logger.exception(
            "unhandled_exception",
            exception_category=type(exc).__name__,
            request_id=request_id,
        )
        return build_error_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal error occurred.",
            retryable=False,
            request_id=request_id,
        )
