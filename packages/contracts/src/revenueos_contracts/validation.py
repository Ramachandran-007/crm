"""Safe 422 bodies (REV-08) and validation-error classification (D-03, D-14).

``hide_input_in_errors=True`` only affects ``str(exc)``: ``exc.errors()`` and
``exc.json()`` still contain the rejected ``input`` (reproduced in S00 review,
REV-08). The API MUST build every 422 ``details`` with
``safe_validation_details`` and nothing else.
"""

from __future__ import annotations

import re
from functools import cache
from typing import Any, Final, Literal

from pydantic import ValidationError

from ._base import ContractModel
from .commands import GoalCommandV1
from .errors import UNSUPPORTED_GOAL_TYPE_ERROR_TYPE, ErrorCode
from .event_page import GoalEventsQueryV1, InvalidEventCursorError
from .idempotency import InvalidIdempotencyKeyError
from .jcs import CanonicalJsonError

__all__ = [
    "MAX_VALIDATION_DETAILS",
    "error_code_for_validation",
    "is_unsupported_goal_type",
    "safe_validation_details",
]

MAX_VALIDATION_DETAILS: Final = 50
_MAX_MSG_LEN: Final = 200
_REDACTED_LOC: Final = "*"
_SAFE_TYPE = re.compile(r"[a-z][a-z0-9_]{0,63}")
_GENERIC_MSG: Final = "Invalid value."


@cache
def _known_field_names() -> frozenset[str]:
    """Field names declared by this package's contract models."""
    names: set[str] = set()
    stack: list[type[ContractModel]] = [ContractModel]
    while stack:
        cls = stack.pop()
        stack.extend(cls.__subclasses__())
        if cls.__module__.startswith("revenueos_contracts."):
            names.update(cls.model_fields)
    return frozenset(names)


# Requests added in 0.4.0: only the model's own field names are echoed, so an
# unknown ``tenant_id`` or ``status`` in a command is "*" too (NEG-02). The S01
# request keeps the wider S01 rule. Keyed by ``ValidationError.title``.
_OWN_FIELD_NAMES: Final = {
    model.__name__: frozenset(model.model_fields) for model in (GoalCommandV1, GoalEventsQueryV1)
}


def _safe_loc(loc: tuple[int | str, ...], known: frozenset[str]) -> list[int | str]:
    # A segment is echoed only if it is a list index or a known field name: one
    # that some contract declares (e.g. "tenant_id", "currency"), or for the
    # requests in ``_OWN_FIELD_NAMES`` one that this model declares. A key the
    # client invented is client input and is replaced by "*", even if it looks
    # like an identifier.
    out: list[int | str] = []
    for part in loc[:16]:
        is_index = isinstance(part, int) and not isinstance(part, bool)
        out.append(part if is_index or (isinstance(part, str) and part in known) else _REDACTED_LOC)
    return out


def _input_fragments(value: Any) -> list[str]:
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, (str, int, float)):
        text = str(value)
        return [text] if len(text) >= 3 else []
    if isinstance(value, dict):
        return [f for k, v in value.items() for f in (*_input_fragments(k), *_input_fragments(v))]
    if isinstance(value, (list, tuple)):
        return [f for v in value for f in _input_fragments(v)]
    return []


def _safe_msg(msg: str, raw_input: Any) -> str:
    # Pydantic messages are built from the schema, not from input, but a
    # custom validator could interpolate a value. Defence in depth: if any
    # piece of the rejected input appears in the message, drop the message.
    if any(fragment in msg for fragment in _input_fragments(raw_input)):
        return _GENERIC_MSG
    return msg[:_MAX_MSG_LEN] if msg else _GENERIC_MSG


def safe_validation_details(
    exc: ValidationError | CanonicalJsonError | InvalidIdempotencyKeyError | InvalidEventCursorError,
    *,
    location: Literal["body", "path", "query"] = "body",
) -> list[dict[str, Any]]:
    """Return ``[{"loc": [...], "type": str, "msg": str}, ...]`` for a 422 body.

    ``loc`` starts with where the problem is: ``"body"`` (default for a model
    ``ValidationError``; always for ``CanonicalJsonError``), ``"path"`` /
    ``"query"`` (pass ``location=``; always for ``InvalidEventCursorError``), or
    ``"header"`` (``Idempotency-Key``).

    Never includes ``input``, ``ctx`` or ``url``. ``loc`` segments that are not
    list indices or field names declared by a contract are replaced by ``"*"``.
    Messages that contain any rejected input are replaced by a generic text.
    At most 50 entries.
    """
    if isinstance(exc, CanonicalJsonError):
        return [{"loc": ["body"], "type": exc.reason.value, "msg": str(exc)}]
    if isinstance(exc, InvalidIdempotencyKeyError):
        return [
            {
                "loc": ["header", "idempotency_key"],
                "type": "idempotency_key_invalid",
                "msg": "Idempotency-Key must be 8-128 characters from [A-Za-z0-9_-].",
            }
        ]
    if isinstance(exc, InvalidEventCursorError):
        # Identical to the entry for a cursor that fails in ``parse_goal_events_query``.
        return [
            {"loc": ["query", "cursor"], "type": "value_error", "msg": f"Value error, {exc}"}
        ]
    if not isinstance(exc, ValidationError):
        raise TypeError("safe_validation_details expects a validation error")
    known = _OWN_FIELD_NAMES.get(exc.title) or _known_field_names()
    details: list[dict[str, Any]] = []
    for err in exc.errors(include_url=False, include_context=False, include_input=True):
        err_type = err.get("type", "")
        details.append(
            {
                "loc": [location, *_safe_loc(tuple(err.get("loc", ())), known)],
                "type": err_type if _SAFE_TYPE.fullmatch(err_type) else "invalid",
                "msg": _safe_msg(str(err.get("msg", "")), err.get("input")),
            }
        )
        if len(details) >= MAX_VALIDATION_DETAILS:
            break
    return details


def is_unsupported_goal_type(exc: ValidationError) -> bool:
    """True if the error set contains the D-14 ``unsupported_goal_type`` error."""
    return any(
        err.get("type") == UNSUPPORTED_GOAL_TYPE_ERROR_TYPE and tuple(err.get("loc", ())) == ("goal_type",)
        for err in exc.errors(include_url=False, include_context=False, include_input=False)
    )


def error_code_for_validation(
    exc: ValidationError | CanonicalJsonError | InvalidIdempotencyKeyError | InvalidEventCursorError,
) -> ErrorCode:
    """422 code for a validation failure.

    ``unsupported_goal_type`` if the body's ``goal_type`` is a string outside
    the S01 allowlist (even if other fields are also invalid: the goal cannot
    be accepted in this release whatever else is fixed); otherwise
    ``validation_failed``.
    """
    if isinstance(exc, ValidationError) and is_unsupported_goal_type(exc):
        return ErrorCode.UNSUPPORTED_GOAL_TYPE
    return ErrorCode.VALIDATION_FAILED
