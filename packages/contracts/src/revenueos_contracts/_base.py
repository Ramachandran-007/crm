"""Shared base model and constrained primitive types.

Pure module: only stdlib + pydantic. No I/O.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    StringConstraints,
)

from ._limits import MAX_JSON_DEPTH, MAX_SAFE_INTEGER

__all__ = [
    "ContractModel",
    "IntegerOnlyJsonObject",
    "OpaqueId",
    "PackRef",
    "Rfc3339Datetime",
    "SafeText",
    "SemVer",
    "Sha256Ref",
    "ShortText",
    "Slug",
    "UtcDatetime",
    "VersionedRef",
    "ensure_utc",
]

# ASCII control characters (C0 + DEL) and the C1 range. Newline and tab are
# permitted in free text only (see SafeText).
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
_CONTROL_CHARS_SINGLE_LINE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
# Unicode bidi overrides / isolates (Trojan Source style spoofing).
_BIDI_CHARS = re.compile("[\\u202a-\\u202e\\u2066-\\u2069]")
# Unpaired UTF-16 surrogates cannot be encoded as UTF-8 and are not I-JSON
# (REV-09, D-08): reject them in every text field, not only at parse time.
_SURROGATES = re.compile("[\\ud800-\\udfff]")


class ContractModel(BaseModel):
    """Base for every Revenue OS contract.

    - ``extra="forbid"``: unknown fields are a validation error (e.g. a
      client-supplied ``tenant_id`` is rejected, never silently dropped).
    - ``frozen``: contract instances are immutable values.
    - ``hide_input_in_errors``: validation errors never echo raw input, so
      user text / PII is not reflected into logs or error bodies.
    """

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        hide_input_in_errors=True,
        validate_default=True,
        str_strip_whitespace=False,
    )


def _check_free_text(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    if _CONTROL_CHARS.search(value):
        raise ValueError("must not contain control characters")
    if _BIDI_CHARS.search(value):
        raise ValueError("must not contain bidirectional override characters")
    if _SURROGATES.search(value):
        raise ValueError("must not contain unpaired surrogate code points")
    return value


def _check_single_line(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    if _CONTROL_CHARS_SINGLE_LINE.search(value):
        raise ValueError("must not contain control characters or line breaks")
    if _BIDI_CHARS.search(value):
        raise ValueError("must not contain bidirectional override characters")
    if _SURROGATES.search(value):
        raise ValueError("must not contain unpaired surrogate code points")
    return value


def ensure_utc(value: datetime) -> datetime:
    """Reject datetimes that are naive or not at UTC offset zero."""
    offset = value.utcoffset()
    if offset is None:
        raise ValueError("must be timezone-aware")
    if offset.total_seconds() != 0:
        raise ValueError("must be expressed in UTC (offset +00:00 / Z)")
    return value.astimezone(UTC)


# Multi-line human text (intent, approval text). Bounded per field.
SafeText = Annotated[str, AfterValidator(_check_free_text)]
# Single-line human text (labels, region names).
ShortText = Annotated[str, AfterValidator(_check_single_line)]

_SEMVER = r"(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})"

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,63}$")]
SemVer = Annotated[str, StringConstraints(pattern=rf"^{_SEMVER}$", max_length=20)]
# `pack_id@MAJOR.MINOR.PATCH`, e.g. `b2b_technology_services@0.1.0`.
PackRef = Annotated[
    str, StringConstraints(pattern=rf"^[a-z][a-z0-9_]{{1,63}}@{_SEMVER}$", max_length=90)
]
# Generic versioned identifier, e.g. `policy@0.1.0`, `policy/b2b_services.v1@0.1.0`.
VersionedRef = Annotated[
    str,
    StringConstraints(pattern=rf"^[a-z][a-z0-9_./-]{{0,63}}@{_SEMVER}$", max_length=90),
]
Sha256Ref = Annotated[str, StringConstraints(pattern=r"^sha256:[0-9a-f]{64}$")]
# Opaque server-issued identifier (principal subject, trace id). Never PII.
OpaqueId = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:@-]{0,127}$")
]


def _reject_non_text_datetime(value: object) -> object:
    # Numeric epoch values are silently accepted by pydantic; contracts require
    # an explicit RFC 3339 string (or a datetime object from trusted code).
    if isinstance(value, (int, float)):  # bool is a subclass of int
        # ValueError (not TypeError) so pydantic reports it as a validation error.
        raise ValueError("must be an RFC 3339 date-time string with offset")  # noqa: TRY004
    return value


# Timezone-aware datetime; naive values and numeric epochs are rejected.
Rfc3339Datetime = Annotated[AwareDatetime, BeforeValidator(_reject_non_text_datetime)]
# As above, and additionally normalized/required to be UTC.
UtcDatetime = Annotated[Rfc3339Datetime, AfterValidator(ensure_utc)]


# ---- free-form JSON objects under the contract-wide number rule (§8.2) ----------

_NUMBER_RULE_MESSAGE = (
    "JSON numbers must be integers within -(2^53-1)..2^53-1; fractional values are decimal strings"
)


def _check_integer_only_json(value: dict[str, Any]) -> dict[str, Any]:
    """Reject floats and unsafe integers anywhere inside a free-form object.

    Iterative and depth-bounded (``MAX_JSON_DEPTH``), so hostile or cyclic
    Python input cannot recurse or loop forever. Messages never echo input.
    """
    stack: list[tuple[Any, int]] = [(value, 1)]
    while stack:
        node, level = stack.pop()
        if isinstance(node, (dict, list)):
            if level > MAX_JSON_DEPTH:
                raise ValueError(f"must not be nested deeper than {MAX_JSON_DEPTH}")
            items = node.values() if isinstance(node, dict) else node
            stack.extend((item, level + 1) for item in items)
        elif isinstance(node, bool):
            continue
        elif isinstance(node, float) or (isinstance(node, int) and abs(node) > MAX_SAFE_INTEGER):
            # ValueError (not TypeError) so pydantic reports it as a validation error.
            raise ValueError(_NUMBER_RULE_MESSAGE)
    return value


# Free-form object (``ErrorV1.details``, ``EventEnvelopeV1.payload``) that obeys
# the contract-wide number rule: no JSON float can hide inside an ``Any``.
IntegerOnlyJsonObject = Annotated[dict[str, Any], AfterValidator(_check_integer_only_json)]
