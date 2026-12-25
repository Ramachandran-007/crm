"""Structured domain errors (blueprint §10.2; ratified D-03, D-21, Q-70 (Q-8), Q-71 (Q-9), Q-66 (ADR-Q7)).

``ErrorCode`` is the D-03 set plus ``spend_cap_reached`` (Q-70 (Q-8), 429) and
``method_not_allowed`` (Q-66 (ADR-Q7) owner override, 405, sent with ``Allow``).
Clients MUST treat an unknown ``code`` as a generic failure for its HTTP
status, so adding a code is a MINOR change (docs/contracts/HTTP_ERRORS.md).

``ERROR_CHECK_ORDER`` is the Q-71 (Q-9) error precedence (supersedes the D-04 order),
preceded by the routing steps (404 / 405; contract 0.3.1; ADR question Q-96 (Q-14),
accepted by the owner in S01-ratified §8.5).

0.4.0 (S02-ratified D-34, D-43): ``version_conflict`` and ``invalid_transition``
(both 409), and ``COMMAND_CHECK_ORDER`` for ``POST /v1/goals/{goal_id}/commands``.
It is derived from ``ERROR_CHECK_ORDER``, which does not change.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Final, NamedTuple

from pydantic import Field

from ._base import ContractModel, IntegerOnlyJsonObject, OpaqueId, ShortText

__all__ = [
    "ALLOW_HEADER_ERROR_CODES",
    "COMMAND_CHECK_ORDER",
    "DEFAULT_MAX_BODY_BYTES",
    "ERROR_CHECK_ORDER",
    "HTTP_STATUS_BY_ERROR_CODE",
    "RETRY_AFTER_ERROR_CODES",
    "UNSUPPORTED_GOAL_TYPE_ERROR_TYPE",
    "ErrorCheck",
    "ErrorCode",
    "ErrorV1",
    "http_status_for",
    "requires_allow_header",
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
    METHOD_NOT_ALLOWED = "method_not_allowed"  # Q-66 (ADR-Q7) owner override (0.3.1): 405 + Allow
    IDEMPOTENCY_KEY_CONFLICT = "idempotency_key_conflict"
    VERSION_CONFLICT = "version_conflict"  # D-34 (0.4.0): expected_row_version is not current
    INVALID_TRANSITION = "invalid_transition"  # D-34 (0.4.0): current version, change not allowed
    PAYLOAD_TOO_LARGE = "payload_too_large"
    UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"
    VALIDATION_FAILED = "validation_failed"
    UNSUPPORTED_GOAL_TYPE = "unsupported_goal_type"
    RATE_LIMITED = "rate_limited"
    SPEND_CAP_REACHED = "spend_cap_reached"  # Q-70 (Q-8): hard spend cap breached (enforced from S04)
    INTERNAL_ERROR = "internal_error"
    DEPENDENCY_UNAVAILABLE = "dependency_unavailable"


HTTP_STATUS_BY_ERROR_CODE: Mapping[ErrorCode, int] = MappingProxyType(
    {
        ErrorCode.UNAUTHENTICATED: 401,
        ErrorCode.FORBIDDEN: 403,
        ErrorCode.NOT_FOUND: 404,
        ErrorCode.METHOD_NOT_ALLOWED: 405,
        ErrorCode.IDEMPOTENCY_KEY_CONFLICT: 409,
        ErrorCode.VERSION_CONFLICT: 409,
        ErrorCode.INVALID_TRANSITION: 409,
        ErrorCode.PAYLOAD_TOO_LARGE: 413,
        ErrorCode.UNSUPPORTED_MEDIA_TYPE: 415,
        ErrorCode.VALIDATION_FAILED: 422,
        ErrorCode.UNSUPPORTED_GOAL_TYPE: 422,
        ErrorCode.RATE_LIMITED: 429,
        ErrorCode.SPEND_CAP_REACHED: 429,
        ErrorCode.INTERNAL_ERROR: 500,
        ErrorCode.DEPENDENCY_UNAVAILABLE: 503,
    }
)

# Responses with these codes MUST carry a ``Retry-After`` header (delta-seconds).
RETRY_AFTER_ERROR_CODES: frozenset[ErrorCode] = frozenset(
    {ErrorCode.RATE_LIMITED, ErrorCode.SPEND_CAP_REACHED, ErrorCode.DEPENDENCY_UNAVAILABLE}
)


# Responses with these codes MUST carry an ``Allow`` header listing exactly the
# methods the matched route serves (RFC 9110 §15.5.6, §10.2.1). Q-66 (ADR-Q7).
ALLOW_HEADER_ERROR_CODES: frozenset[ErrorCode] = frozenset({ErrorCode.METHOD_NOT_ALLOWED})


class ErrorCheck(NamedTuple):
    """One step of the request check order (``ERROR_CHECK_ORDER``)."""

    step: str
    http_status: int
    codes: tuple[ErrorCode, ...]


# Q-71 (Q-9) error precedence (owner 2026-12-12; supersedes the D-04 order, S01-ratified §8.2),
# preceded by routing (contract 0.3.1; Q-66 (ADR-Q7) 405 code; placement: ADR question Q-96 (Q-14),
# accepted by the owner in §8.5).
#
# The API runs these checks in this order. The FIRST failing check wins and the
# response carries exactly ONE code. Later checks are not run, so a response
# never mixes codes. Within the final ``validation`` step every field error is
# listed in ``details.errors[]`` (``safe_validation_details``) and the code is
# chosen by ``error_code_for_validation`` (``unsupported_goal_type`` wins over
# ``validation_failed``).
#
# Kept from D-04: tenant status (403) is always checked before any idempotency
# lookup, so a suspended tenant can never replay a cached 202. 413 and 415 now
# come before authentication (accepted in §8.1(2): both limits are public).
#
# Routing (0.3.1; ADR question Q-96, accepted by the owner in §8.5): the route and the
# method are resolved from the request line ONLY, before any body byte is read.
# An unknown path or an unserved method is refused without reading, buffering or
# parsing the body, without authentication and without touching tenant state.
# The route set and each route's methods are public (this contract), like the
# 413/415 limits in §8.1(2). A path that matches no route is 404 for every method
# (never 405). ``not_found`` is ALSO the resource outcome after ``validation``
# (missing or other tenant's object), with the same body.
#
# Step contents (docs/contracts/HTTP_ERRORS.md §2):
#   route                        no route template matches the path (any method) -> 404
#   method                       the path matches but the method is not served -> 405 + Allow
#   body_size                    body > DEFAULT_MAX_BODY_BYTES, counted while streaming (D-21, Q-72 (Q-10))
#   content_type                 Content-Type is not application/json
#   authn                        missing/invalid/expired token, bad signature, unknown tenant (one body)
#   tenant_status_and_capability suspended/closed tenant, then missing capability (e.g. goal.create)
#   rate_and_spend               rate limit, then spend cap (Q-70 (Q-8)); both send Retry-After
#   parse_canonical              parse_json_strict (incl. the number rule), then Idempotency-Key syntax
#   idempotency                  read-only lookup: other principal or other fingerprint -> 409;
#                                same principal + same fingerprint -> replay the stored 202
#   validation                   GoalCreateV1 / path ids / deadline window; all errors listed
ERROR_CHECK_ORDER: tuple[ErrorCheck, ...] = (
    ErrorCheck("route", 404, (ErrorCode.NOT_FOUND,)),
    ErrorCheck("method", 405, (ErrorCode.METHOD_NOT_ALLOWED,)),
    ErrorCheck("body_size", 413, (ErrorCode.PAYLOAD_TOO_LARGE,)),
    ErrorCheck("content_type", 415, (ErrorCode.UNSUPPORTED_MEDIA_TYPE,)),
    ErrorCheck("authn", 401, (ErrorCode.UNAUTHENTICATED,)),
    ErrorCheck("tenant_status_and_capability", 403, (ErrorCode.FORBIDDEN,)),
    ErrorCheck("rate_and_spend", 429, (ErrorCode.RATE_LIMITED, ErrorCode.SPEND_CAP_REACHED)),
    ErrorCheck("parse_canonical", 422, (ErrorCode.VALIDATION_FAILED,)),
    ErrorCheck("idempotency", 409, (ErrorCode.IDEMPOTENCY_KEY_CONFLICT,)),
    ErrorCheck(
        "validation", 422, (ErrorCode.VALIDATION_FAILED, ErrorCode.UNSUPPORTED_GOAL_TYPE)
    ),
)


# ``POST /v1/goals/{goal_id}/commands`` (D-43; S02_COMMAND_CONTRACT.md §4.2).
#
# Built from ``ERROR_CHECK_ORDER`` so that the ratified steps cannot drift: the
# same steps in the same order, with four steps inserted. On this route the
# rate step never answers ``spend_cap_reached`` (that is for new goals) and the
# validation step never answers ``unsupported_goal_type`` (there is no goal_type).
#
#   command_authorization  may THIS principal send THIS command (resume by a
#                          supervisor or by security compliance -> 403)? The command
#                          is in the body, so this is the first point where it can be
#                          asked, and it comes before the idempotency lookup, so that
#                          no stored resume answer is replayed to such a principal
#   resource               unknown goal or another tenant's goal, one identical 404
#   row_version            expected_row_version is not the current version. Before
#                          ``transition``: the caller judged a state that is gone
#   transition             ``commands.decide_goal_command`` refuses the change
_COMMAND_STEPS_AFTER: Mapping[str, tuple[ErrorCheck, ...]] = MappingProxyType(
    {
        "parse_canonical": (ErrorCheck("command_authorization", 403, (ErrorCode.FORBIDDEN,)),),
        "validation": (
            ErrorCheck("resource", 404, (ErrorCode.NOT_FOUND,)),
            ErrorCheck("row_version", 409, (ErrorCode.VERSION_CONFLICT,)),
            ErrorCheck("transition", 409, (ErrorCode.INVALID_TRANSITION,)),
        ),
    }
)
_NOT_ON_COMMAND_ROUTE: frozenset[ErrorCode] = frozenset(
    {ErrorCode.SPEND_CAP_REACHED, ErrorCode.UNSUPPORTED_GOAL_TYPE}
)

COMMAND_CHECK_ORDER: tuple[ErrorCheck, ...] = tuple(
    check
    for ratified in ERROR_CHECK_ORDER
    for check in (
        ratified._replace(codes=tuple(c for c in ratified.codes if c not in _NOT_ON_COMMAND_ROUTE)),
        *_COMMAND_STEPS_AFTER.get(ratified.step, ()),
    )
)


def http_status_for(code: ErrorCode | str) -> int:
    """HTTP status for a known code. Raises ``ValueError`` for an unknown code:
    the server must never emit a code outside ``ErrorCode``."""
    return HTTP_STATUS_BY_ERROR_CODE[ErrorCode(code)]


def requires_retry_after(code: ErrorCode | str) -> bool:
    return ErrorCode(code) in RETRY_AFTER_ERROR_CODES


def requires_allow_header(code: ErrorCode | str) -> bool:
    """``True`` iff a response with ``code`` MUST carry an ``Allow`` header (405)."""
    return ErrorCode(code) in ALLOW_HEADER_ERROR_CODES


class ErrorV1(ContractModel):
    """Error body for every non-2xx response.

    ``message`` is a fixed, human-safe sentence chosen by the server; it must
    never contain stack traces, SQL, secrets, tokens, raw request bodies,
    tenant identifiers or other tenants' object existence.

    ``details`` is optional structured, non-sensitive context. For 422 codes
    it is ``{"errors": safe_validation_details(exc)}``: a list of
    ``{"loc", "type", "msg"}`` objects with no input values, no ``ctx`` and no
    ``url`` (REV-08). For every other code it is ``null``. It obeys the
    contract-wide number rule (no fractional numbers anywhere inside).

    The same shape is returned by the edge proxy for its own 413 (Q-72 (Q-10)).
    A 405 ``method_not_allowed`` body is sent with an ``Allow`` header
    (``requires_allow_header``) and ``details: null``.
    Precedence when several checks fail: ``ERROR_CHECK_ORDER``; on the command
    route ``COMMAND_CHECK_ORDER``.
    """

    code: ErrorCode
    message: Annotated[ShortText, Field(min_length=1, max_length=500)]
    request_id: OpaqueId
    details: IntegerOnlyJsonObject | None = None
