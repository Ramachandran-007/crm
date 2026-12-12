"""Structured domain errors (blueprint §10.2, RFC 9457-style, no secrets)."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Any

from pydantic import Field

from ._base import ContractModel, OpaqueId, ShortText

__all__ = ["HTTP_STATUS_BY_ERROR_CODE", "ErrorCode", "ErrorV1", "http_status_for"]


class ErrorCode(StrEnum):
    UNAUTHENTICATED = "unauthenticated"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not_found"
    IDEMPOTENCY_CONFLICT = "idempotency_conflict"
    VALIDATION_FAILED = "validation_failed"


HTTP_STATUS_BY_ERROR_CODE: Mapping[ErrorCode, int] = MappingProxyType(
    {
        ErrorCode.UNAUTHENTICATED: 401,
        ErrorCode.FORBIDDEN: 403,
        ErrorCode.NOT_FOUND: 404,
        ErrorCode.IDEMPOTENCY_CONFLICT: 409,
        ErrorCode.VALIDATION_FAILED: 422,
    }
)


def http_status_for(code: ErrorCode | str) -> int:
    return HTTP_STATUS_BY_ERROR_CODE[ErrorCode(code)]


class ErrorV1(ContractModel):
    """Error body for every non-2xx response.

    ``message`` is a fixed, human-safe sentence chosen by the server; it must
    never contain stack traces, SQL, secrets, tokens, raw request bodies,
    tenant identifiers or other tenants' object existence.

    ``details`` is optional structured, non-sensitive context. For
    ``validation_failed`` it is ``{"errors": [{"loc": [...], "msg": "...",
    "type": "..."}]}`` (no ``input`` values echoed).
    """

    code: ErrorCode
    message: Annotated[ShortText, Field(min_length=1, max_length=500)]
    request_id: OpaqueId
    details: dict[str, Any] | None = None
