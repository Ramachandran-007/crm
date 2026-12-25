"""Request checks that do not need FastAPI (unit-testable): body cap, media type, key, ids, 422s.

Each function implements one step of ``revenueos_contracts.ERROR_CHECK_ORDER`` and raises
``ApiError`` with that step's code. Nothing here touches the database.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import AsyncIterator, Sequence
from datetime import datetime
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError
from pydantic_core import PydanticCustomError
from pydantic_core import ValidationError as CoreValidationError

from revenueos_contracts import (
    DEFAULT_MAX_BODY_BYTES,
    MAX_VALIDATION_DETAILS,
    CanonicalJsonError,
    ErrorCode,
    GoalCommand,
    GoalCommandV1,
    GoalCreateV1,
    GoalEventsQuery,
    InvalidEventCursorError,
    InvalidIdempotencyKeyError,
    check_deadline_window,
    error_code_for_validation,
    parse_goal_events_query,
    parse_json_strict,
    safe_validation_details,
    validate_idempotency_key,
)

from .errors import ApiError

__all__ = [
    "MAX_BODY_BYTES",
    "check_declared_length",
    "check_media_type",
    "command_named_in",
    "cursor_beyond_end_error",
    "goal_id_or_none",
    "idempotency_key_from",
    "parse_body",
    "parse_goal_id",
    "read_body_capped",
    "validate_command",
    "validate_events_query",
    "validate_goal",
    "validation_api_error",
]

MAX_BODY_BYTES: Final = DEFAULT_MAX_BODY_BYTES  # D-21: 64 KiB, before JSON parsing

_UUID_TEXT = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
_DIGITS = re.compile(r"[0-9]{1,20}")


class _GoalIdPath(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    goal_id: Annotated[str, StringConstraints(pattern=_UUID_TEXT, max_length=36)]


def validation_api_error(
    exc: ValidationError | CanonicalJsonError | InvalidIdempotencyKeyError,
    *,
    location: Literal["body", "path", "query"] = "body",
    reason: str = "validation_failed",
) -> ApiError:
    """422 with ``details = {"errors": safe_validation_details(exc)}`` (REV-08); code chosen by
    ``error_code_for_validation`` (``unsupported_goal_type`` wins over ``validation_failed``)."""
    code = error_code_for_validation(exc)
    details = {"errors": safe_validation_details(exc, location=location)}
    if code is ErrorCode.UNSUPPORTED_GOAL_TYPE:
        reason = "unsupported_goal_type"
    return ApiError(code, reason=reason, details=details)


# -- step 1: body_size (413) ----------------------------------------------------------------
def check_declared_length(content_length: Sequence[str]) -> None:
    """Fast path: a declared ``Content-Length`` above the limit is 413 before reading a byte.

    This is NOT the enforcement (a declared length can lie, or be absent with chunked
    encoding): ``read_body_capped`` counts the bytes actually received (Q-72 (Q-10)).
    """
    for value in content_length:
        v = value.strip()
        if _DIGITS.fullmatch(v) and int(v) > MAX_BODY_BYTES:
            raise ApiError(ErrorCode.PAYLOAD_TOO_LARGE, reason="declared_length_over_limit")


async def read_body_capped(chunks: AsyncIterator[bytes]) -> bytes:
    """Read at most ``MAX_BODY_BYTES`` while streaming; one byte more stops the read with 413.

    Never buffers more than the limit plus one received chunk, never decompresses.
    """
    buf = bytearray()
    async for chunk in chunks:
        if not chunk:
            continue
        if len(buf) + len(chunk) > MAX_BODY_BYTES:
            raise ApiError(ErrorCode.PAYLOAD_TOO_LARGE, reason="body_over_limit")
        buf.extend(chunk)
    return bytes(buf)


# -- step 2: content_type (415) -------------------------------------------------------------
def check_media_type(content_type: Sequence[str], content_encoding: Sequence[str]) -> None:
    """415 unless exactly one ``Content-Type: application/json`` (optional ``charset=utf-8``)
    and no content coding other than ``identity`` (no decompression, S01-SEC-53 f)."""
    for enc in content_encoding:
        if enc.strip().lower() not in ("identity", ""):
            raise ApiError(ErrorCode.UNSUPPORTED_MEDIA_TYPE, reason="content_encoding")
    if len(content_type) != 1:
        raise ApiError(ErrorCode.UNSUPPORTED_MEDIA_TYPE, reason="content_type_missing_or_repeated")
    media, *params = content_type[0].split(";")
    if media.strip().lower() != "application/json":
        raise ApiError(ErrorCode.UNSUPPORTED_MEDIA_TYPE, reason="content_type")
    for param in params:
        name, sep, value = param.partition("=")
        if not sep or name.strip().lower() != "charset" or value.strip().strip('"').lower() != "utf-8":
            raise ApiError(ErrorCode.UNSUPPORTED_MEDIA_TYPE, reason="content_type_params")


# -- step 6: parse_canonical (422) ----------------------------------------------------------
def parse_body(raw: bytes) -> dict[str, Any]:
    """``parse_json_strict`` (I-JSON + the contract-wide number rule). 422 before any lookup."""
    try:
        body: dict[str, Any] = parse_json_strict(raw)
        return body
    except CanonicalJsonError as exc:
        raise validation_api_error(exc, reason=f"parse:{exc.reason.value}") from None


def idempotency_key_from(values: Sequence[str]) -> str:
    """Exactly one header, grammar ``^[A-Za-z0-9_-]{8,128}$``; otherwise 422 (no trimming)."""
    try:
        if len(values) != 1:
            raise InvalidIdempotencyKeyError("Idempotency-Key must be sent exactly once")
        key: str = validate_idempotency_key(values[0])
        return key
    except InvalidIdempotencyKeyError as exc:
        raise validation_api_error(exc, reason="idempotency_key_invalid") from None


# -- step 8: validation (422) ---------------------------------------------------------------
def _deadline_error() -> CoreValidationError:
    return CoreValidationError.from_exception_data(
        "GoalCreateV1",
        [
            {
                "type": PydanticCustomError(
                    "deadline_window", "deadline must be at least 5 minutes ahead and at most 366 days ahead"
                ),
                "loc": ("execution", "deadline"),
                "input": None,
            }
        ],
    )


def validate_goal(body: dict[str, Any], *, now: datetime) -> GoalCreateV1:
    """``GoalCreateV1`` validation plus the clock-dependent deadline window (contracts' rule).

    Every field error is listed (Pydantic collects them all); nothing is persisted.
    """
    try:
        goal = GoalCreateV1.model_validate(body)
    except ValidationError as exc:
        raise validation_api_error(exc) from None
    try:
        check_deadline_window(goal.execution.deadline, now)
    except ValueError:
        raise validation_api_error(_deadline_error(), reason="deadline_window") from None
    return goal


def parse_goal_id(raw: str) -> uuid.UUID:
    """Path id: canonical 8-4-4-4-12 hex text (either case), else 422 ``loc=["path","goal_id"]``."""
    try:
        _GoalIdPath.model_validate({"goal_id": raw})
    except ValidationError as exc:
        raise validation_api_error(exc, location="path", reason="goal_id_invalid") from None
    return uuid.UUID(raw)


# -- S02: command and event routes --------------------------------------------------------------
def goal_id_or_none(raw: str) -> uuid.UUID | None:
    """The path id if it is a UUID by the rule of ``parse_goal_id``, else ``None``."""
    try:
        return parse_goal_id(raw)
    except ApiError:
        return None


def command_named_in(body: dict[str, Any]) -> GoalCommand | None:
    """The command of a parsed but not yet validated body; ``None`` unless it is exactly one of the
    three strings. Step 6a looks at nothing else."""
    value = body.get("command")
    if not isinstance(value, str):
        return None
    try:
        return GoalCommand(value)
    except ValueError:
        return None


def _errors_of(exc: ApiError) -> list[dict[str, Any]]:
    return list((exc.details or {}).get("errors", []))


def _all_errors(errors: list[dict[str, Any]]) -> ApiError:
    return ApiError(
        ErrorCode.VALIDATION_FAILED, reason="validation_failed", details={"errors": errors[:MAX_VALIDATION_DETAILS]}
    )


def validate_command(raw_goal_id: str, body: dict[str, Any]) -> GoalCommandV1:
    """Step 8 of the command route: path id **and** body, every error listed in one 422."""
    errors: list[dict[str, Any]] = []
    try:
        parse_goal_id(raw_goal_id)
    except ApiError as exc:
        errors += _errors_of(exc)
    command: GoalCommandV1 | None = None
    try:
        command = GoalCommandV1.model_validate(body)
    except ValidationError as exc:
        errors += safe_validation_details(exc)
    if errors or command is None:
        raise _all_errors(errors)
    return command


def validate_events_query(raw_goal_id: str, pairs: Sequence[tuple[str, str]]) -> tuple[uuid.UUID, GoalEventsQuery]:
    """422 step of the event read: path id, ``limit`` and ``cursor``, every error listed in one 422.

    ``pairs`` is every decoded pair of the query string, repeated names included."""
    errors: list[dict[str, Any]] = []
    goal_id: uuid.UUID | None = None
    try:
        goal_id = parse_goal_id(raw_goal_id)
    except ApiError as exc:
        errors += _errors_of(exc)
    query: GoalEventsQuery | None = None
    try:
        query = parse_goal_events_query(pairs, goal_id=goal_id)
    except ValidationError as exc:
        errors += safe_validation_details(exc, location="query")
    if errors or goal_id is None or query is None:
        raise _all_errors(errors)
    return goal_id, query


def cursor_beyond_end_error() -> ApiError:
    """The one bad-cursor 422, for a position after the goal's last event (decided after the 404)."""
    details = {"errors": safe_validation_details(InvalidEventCursorError())}
    return ApiError(ErrorCode.VALIDATION_FAILED, reason="cursor_beyond_end", details=details)
