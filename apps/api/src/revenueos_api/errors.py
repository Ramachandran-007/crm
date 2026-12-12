"""API errors -> ``ErrorV1`` bodies (docs/contracts/HTTP_ERRORS.md). No FastAPI import.

Every message is a fixed sentence per code (never built from input). ``reason`` is a short
machine word for SERVER LOGS only; it is never put in a response (D-04).
"""

from __future__ import annotations

from typing import Any, Final

from revenueos_contracts import ErrorCode, ErrorV1, http_status_for, requires_retry_after

__all__ = [
    "METHOD_NOT_ALLOWED_MESSAGE",
    "RETRY_AFTER_SECONDS",
    "ApiError",
    "error_body",
    "error_headers",
]

RETRY_AFTER_SECONDS: Final = 2  # delta-seconds, within 1..60 (S01-SEC-49) and 1..300 (ERR)
WWW_AUTHENTICATE: Final = 'Bearer realm="revenueos"'  # one fixed value for every 401 (SAME_BODY)

MESSAGES: Final[dict[ErrorCode, str]] = {
    ErrorCode.UNAUTHENTICATED: "Authentication required.",
    ErrorCode.FORBIDDEN: "The request is not permitted.",
    ErrorCode.NOT_FOUND: "Resource not found.",
    ErrorCode.IDEMPOTENCY_KEY_CONFLICT: "The Idempotency-Key was already used for a different request.",
    ErrorCode.PAYLOAD_TOO_LARGE: "The request body is too large.",
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: "Content-Type must be application/json without content encoding.",
    ErrorCode.VALIDATION_FAILED: "The request is invalid.",
    ErrorCode.UNSUPPORTED_GOAL_TYPE: "This goal type is not supported in this release.",
    ErrorCode.RATE_LIMITED: "Too many requests. Retry later.",
    ErrorCode.INTERNAL_ERROR: "Internal error.",
    ErrorCode.DEPENDENCY_UNAVAILABLE: "A dependency is temporarily unavailable. Retry later.",
}
# ADR-Q7: D-03 has no 405 code. HTTP_ERRORS.md forbids codes outside ErrorCode, so a 405 carries
# ErrorV1 code ``not_found`` (the method does not exist on this resource) and an ``Allow`` header.
METHOD_NOT_ALLOWED_MESSAGE: Final = "Method not allowed for this resource."


class ApiError(Exception):
    """A request ends with an ``ErrorV1`` response.

    ``status`` defaults to the D-03 mapping of ``code``; it differs only for 405 (ADR-Q7).
    """

    def __init__(
        self,
        code: ErrorCode,
        *,
        reason: str,
        details: dict[str, Any] | None = None,
        status: int | None = None,
        message: str | None = None,
        headers: dict[str, str] | None = None,
        log_fields: dict[str, Any] | None = None,
    ) -> None:
        self.code = ErrorCode(code)
        self.reason = reason
        self.details = details
        self.status = status if status is not None else http_status_for(self.code)
        self.message = message or MESSAGES[self.code]
        self.headers = dict(headers or {})
        self.log_fields = dict(log_fields or {})
        super().__init__(f"{self.code.value}:{reason}")


def error_body(code: ErrorCode, request_id: str, *, message: str | None = None, details: dict | None = None) -> bytes:
    body = ErrorV1(code=code, message=message or MESSAGES[ErrorCode(code)], request_id=request_id, details=details)
    return body.model_dump_json().encode("utf-8")


def error_headers(code: ErrorCode) -> dict[str, str]:
    headers: dict[str, str] = {}
    if ErrorCode(code) is ErrorCode.UNAUTHENTICATED:
        headers["WWW-Authenticate"] = WWW_AUTHENTICATE
    if requires_retry_after(code):
        headers["Retry-After"] = str(RETRY_AFTER_SECONDS)
    return headers
