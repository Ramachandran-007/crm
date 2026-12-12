"""Structured domain errors (blueprint §10.2; ratified D-03, D-21).

``ErrorCode`` is exactly the D-03 set. Clients MUST treat an unknown ``code``
as a generic failure for its HTTP status, so adding a code is a MINOR change
(docs/contracts/HTTP_ERRORS.md).
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Any, Final

from pydantic import Field

from ._base import ContractModel, OpaqueId, ShortText

__all__ = [
    "DEFAULT_MAX_BODY_BYTES",
    "HTTP_STATUS_BY_ERROR_CODE",
    "RETRY_AFTER_ERROR_CODES",
    "UNSUPPORTED_GOAL_TYPE_ERROR_TYPE",
    "ErrorCode",
    "ErrorV1",
    "http_status_for",
    "requires_retry_after",
]

# D-21: default request body limit, enforced before JSON parsing (-> 413).
DEFAULT_MAX_BODY_BYTES: Final = 64 * 1024

# Pydantic error ``type`` raised for a goal_type outside the S01 allowlist
# (D-14). The API maps a ValidationError carrying it to 422
# ``unsupported_goal_type`` (see ``validation.error_code_for_validation``).
UNSUPPORTED_GOAL_TYPE_ERROR_TYPE: Final = "unsupported_goal_type"


class ErrorCode(StrEnum):
    UNAUTHENTICATED = "unauthenticated"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not_found"
    IDEMPOTENCY_KEY_CONFLICT = "idempotency_key_conflict"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"
    VALIDATION_FAILED = "validation_failed"
    UNSUPPORTED_GOAL_TYPE = "unsupported_goal_type"
    RATE_LIMITED = "rate_limited"
    INTERNAL_ERROR = "internal_error"
    DEPENDENCY_UNAVAILABLE = "dependency_unavailable"


HTTP_STATUS_BY_ERROR_CODE: Mapping[ErrorCode, int] = MappingProxyType(
    {
        ErrorCode.UNAUTHENTICATED: 401,
        ErrorCode.FORBIDDEN: 403,
        ErrorCode.NOT_FOUND: 404,
        ErrorCode.IDEMPOTENCY_KEY_CONFLICT: 409,
        ErrorCode.PAYLOAD_TOO_LARGE: 413,
        ErrorCode.UNSUPPORTED_MEDIA_TYPE: 415,
        ErrorCode.VALIDATION_FAILED: 422,
        ErrorCode.UNSUPPORTED_GOAL_TYPE: 422,
        ErrorCode.RATE_LIMITED: 429,
        ErrorCode.INTERNAL_ERROR: 500,
        ErrorCode.DEPENDENCY_UNAVAILABLE: 503,
    }
)

# Responses with these codes MUST carry a ``Retry-After`` header (delta-seconds).
RETRY_AFTER_ERROR_CODES: frozenset[ErrorCode] = frozenset(
    {ErrorCode.RATE_LIMITED, ErrorCode.DEPENDENCY_UNAVAILABLE}
)


def http_status_for(code: ErrorCode | str) -> int:
    """HTTP status for a known code. Raises ``ValueError`` for an unknown code:
    the server must never emit a code outside ``ErrorCode``."""
    return HTTP_STATUS_BY_ERROR_CODE[ErrorCode(code)]


def requires_retry_after(code: ErrorCode | str) -> bool:
    return ErrorCode(code) in RETRY_AFTER_ERROR_CODES


class ErrorV1(ContractModel):
    """Error body for every non-2xx response.

    ``message`` is a fixed, human-safe sentence chosen by the server; it must
    never contain stack traces, SQL, secrets, tokens, raw request bodies,
    tenant identifiers or other tenants' object existence.

    ``details`` is optional structured, non-sensitive context. For 422 codes
    it is ``{"errors": safe_validation_details(exc)}``: a list of
    ``{"loc", "type", "msg"}`` objects with no input values, no ``ctx`` and no
    ``url`` (REV-08). For every other code it is ``null``.
    """

    code: ErrorCode
    message: Annotated[ShortText, Field(min_length=1, max_length=500)]
    request_id: OpaqueId
    details: dict[str, Any] | None = None
