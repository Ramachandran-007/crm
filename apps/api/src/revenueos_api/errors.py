"""API errors -> ``ErrorV1`` bodies (docs/contracts/HTTP_ERRORS.md). No FastAPI import.

Every message is a fixed sentence per code (never built from input). ``reason`` is a short
machine word for SERVER LOGS only; it is never put in a response (D-04).

Every code emitted comes from ``revenueos_contracts.ErrorCode`` and every HTTP status from
``http_status_for`` (D-03), with no exception. 405 is ``method_not_allowed`` (Q-66 (ADR-Q7) owner
override, contracts 0.3.1); it always carries an ``Allow`` header listing the methods the matched
route serves (``requires_allow_header``). The interim ``not_found`` mapping is retired.
"""

from __future__ import annotations

from typing import Any, Final

from revenueos_contracts import ErrorCode, ErrorV1, http_status_for, requires_allow_header, requires_retry_after

__all__ = [
    "RETRY_AFTER_SECONDS",
    "WWW_AUTHENTICATE",
    "ApiError",
    "error_body",
    "error_headers",
]

RETRY_AFTER_SECONDS: Final = 2  # delta-seconds; within 1..60 (S01-SEC-49) and 1..300 (ERR)
WWW_AUTHENTICATE: Final = 'Bearer realm="revenueos"'  # one fixed value for every 401 (SAME_BODY)

MESSAGES: Final[dict[ErrorCode, str]] = {
    ErrorCode.UNAUTHENTICATED: "Authentication required.",
    ErrorCode.FORBIDDEN: "The request is not permitted.",
    ErrorCode.NOT_FOUND: "Resource not found.",
    ErrorCode.METHOD_NOT_ALLOWED: "Method not allowed for this resource.",
    ErrorCode.IDEMPOTENCY_KEY_CONFLICT: "The Idempotency-Key was already used for a different request.",
    # S02 (contracts 0.4.0, D-34): the command route only.
    ErrorCode.VERSION_CONFLICT: "The goal has changed since the version you sent. Read it again.",
    ErrorCode.INVALID_TRANSITION: "The goal cannot make this change from its current state.",
    ErrorCode.PAYLOAD_TOO_LARGE: "The request body is too large.",
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: "Content-Type must be application/json without content encoding.",
    ErrorCode.VALIDATION_FAILED: "The request is invalid.",
    ErrorCode.UNSUPPORTED_GOAL_TYPE: "This goal type is not supported in this release.",
    ErrorCode.RATE_LIMITED: "Too many requests. Retry later.",
    ErrorCode.SPEND_CAP_REACHED: "A spending limit has been reached. Retry later.",
    ErrorCode.INTERNAL_ERROR: "Internal error.",
    ErrorCode.DEPENDENCY_UNAVAILABLE: "A dependency is temporarily unavailable. Retry later.",
}

class ApiError(Exception):
    """A request ends with an ``ErrorV1`` response.

    The HTTP status is always the contract mapping of ``code`` (``http_status_for``). A code that
    requires an ``Allow`` header (405) without one is a programming error: refused here.
    """

    def __init__(
        self,
        code: ErrorCode,
        *,
        reason: str,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.code = ErrorCode(code)
        self.reason = reason
        self.details = details
        self.status = http_status_for(self.code)
        self.message = MESSAGES[self.code]
        self.headers = dict(headers or {})
        if requires_allow_header(self.code) and not self.headers.get("Allow"):
            raise ValueError("a method_not_allowed error needs a non-empty Allow header")
        super().__init__(f"{self.code.value}:{reason}")


def error_body(
    code: ErrorCode, request_id: str, *, message: str | None = None, details: dict[str, Any] | None = None
) -> bytes:
    body = ErrorV1(code=code, message=message or MESSAGES[ErrorCode(code)], request_id=request_id, details=details)
    text: str = body.model_dump_json()
    return text.encode("utf-8")


def error_headers(code: ErrorCode) -> dict[str, str]:
    headers: dict[str, str] = {}
    if ErrorCode(code) is ErrorCode.UNAUTHENTICATED:
        headers["WWW-Authenticate"] = WWW_AUTHENTICATE
    if requires_retry_after(code):
        headers["Retry-After"] = str(RETRY_AFTER_SECONDS)
    return headers
