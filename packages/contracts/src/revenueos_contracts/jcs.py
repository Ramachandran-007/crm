"""Strict JSON parsing and RFC 8785 JSON Canonicalization Scheme (JCS).

Decision D-08 (docs/decisions/S01-ratified.md): request canonicalization is
RFC 8785 (JCS). Input must be I-JSON (RFC 7493, required by RFC 8785 §3.1):

- duplicate object member names are rejected;
- lone surrogates (raw or escaped, e.g. ``"\\ud800"``) are rejected;
- ``NaN`` / ``Infinity`` / ``-Infinity`` are rejected;
- **contract-wide number rule** (owner ruling, S01-ratified §8.2): every JSON
  number is an integer. Any number token containing ``.``, ``e`` or ``E``
  (``1.0``, ``0.0``, ``1e2``, ``1E0``, ``1e400`` ...) is rejected, ``-0`` is
  rejected, and integers outside ``±(2**53 - 1)`` are rejected. The check runs
  on the raw token text, never on a parsed float: RFC 8785 serializes ``5.0``
  and ``5`` identically, so accepting both would let two different request
  bodies share one fingerprint. Fractional values are decimal strings;
- nesting depth is limited to ``MAX_JSON_DEPTH`` (32);
- the top level must be a JSON object;
- no Unicode normalization is applied (NFC and NFD text hash differently).

Every rejection raises ``CanonicalJsonError`` (a ``ValueError``) whose
``error_code`` is ``validation_failed`` (HTTP 422, the ``parse_canonical`` step
of ``errors.ERROR_CHECK_ORDER``, i.e. before any idempotency lookup). Error
messages are fixed strings: they never echo any part of the input.

``jcs_canonicalize`` is a complete RFC 8785 serializer, but by default it also
applies the number rule (``allow_fractional=False``) so that no request hash
can be computed over a float. ``allow_fractional=True`` exists only for the
RFC 8785 conformance vectors; request hashing never uses it.

The 64 KiB body limit (D-21, HTTP 413) is enforced *before* parsing, by the
caller; ``parse_json_strict`` does not read a size limit.

Pure module: stdlib only. No I/O.
"""

from __future__ import annotations

import json
import math
from enum import StrEnum
from typing import Any, Final

from ._limits import MAX_JSON_DEPTH, MAX_SAFE_INTEGER
from .errors import ErrorCode

__all__ = [
    "MAX_JSON_DEPTH",
    "MAX_SAFE_INTEGER",
    "CanonicalJsonError",
    "CanonicalJsonReason",
    "jcs_canonicalize",
    "parse_json_strict",
]


class CanonicalJsonReason(StrEnum):
    """Machine-readable reason, safe to return as ``details.errors[].type``."""

    NOT_BYTES = "json_not_bytes"
    INVALID_UTF8 = "json_invalid_utf8"
    BYTE_ORDER_MARK = "json_byte_order_mark"
    INVALID_JSON = "json_invalid"
    DUPLICATE_KEY = "json_duplicate_key"
    LONE_SURROGATE = "json_lone_surrogate"
    NON_FINITE_NUMBER = "json_non_finite_number"
    NON_INTEGER_NUMBER = "json_non_integer_number"
    NEGATIVE_ZERO = "json_negative_zero"
    INTEGER_OUT_OF_RANGE = "json_integer_out_of_range"
    TOO_DEEP = "json_too_deep"
    NOT_AN_OBJECT = "json_not_an_object"
    UNSUPPORTED_TYPE = "json_unsupported_type"
    NON_STRING_KEY = "json_non_string_key"


_MESSAGES: Final[dict[CanonicalJsonReason, str]] = {
    CanonicalJsonReason.NOT_BYTES: "Request body must be raw bytes.",
    CanonicalJsonReason.INVALID_UTF8: "Request body is not valid UTF-8.",
    CanonicalJsonReason.BYTE_ORDER_MARK: "Request body must not start with a byte order mark.",
    CanonicalJsonReason.INVALID_JSON: "Request body is not valid JSON.",
    CanonicalJsonReason.DUPLICATE_KEY: "JSON object contains a duplicate member name.",
    CanonicalJsonReason.LONE_SURROGATE: "JSON string contains an unpaired surrogate.",
    CanonicalJsonReason.NON_FINITE_NUMBER: "JSON number must be finite.",
    CanonicalJsonReason.NON_INTEGER_NUMBER: (
        "JSON numbers must be integers (no '.', 'e' or 'E'); send fractional values as decimal strings."
    ),
    CanonicalJsonReason.NEGATIVE_ZERO: "JSON number -0 is not allowed.",
    CanonicalJsonReason.INTEGER_OUT_OF_RANGE: (
        "JSON integer is outside the range -(2^53-1) to 2^53-1."
    ),
    CanonicalJsonReason.TOO_DEEP: f"JSON nesting depth exceeds {MAX_JSON_DEPTH}.",
    CanonicalJsonReason.NOT_AN_OBJECT: "JSON body must be an object.",
    CanonicalJsonReason.UNSUPPORTED_TYPE: "Value is not representable as I-JSON.",
    CanonicalJsonReason.NON_STRING_KEY: "JSON object member names must be strings.",
}


class CanonicalJsonError(ValueError):
    """Body cannot be parsed or canonicalized. Maps to HTTP 422 ``validation_failed``.

    ``reason`` is a stable machine code; ``str(exc)`` is a fixed sentence that
    never contains any part of the input.
    """

    error_code: Final = ErrorCode.VALIDATION_FAILED

    def __init__(self, reason: CanonicalJsonReason) -> None:
        self.reason = reason
        super().__init__(_MESSAGES[reason])


# ---- strict parsing -------------------------------------------------------------


def check_json_depth(text: str, limit: int = MAX_JSON_DEPTH) -> None:
    """Reject nesting deeper than ``limit`` without recursion (module-internal, not exported).

    Runs before ``json.loads`` so that hostile input such as ``[[[[...`` can
    never reach the recursive decoder (no RecursionError / 5xx). Malformed
    JSON is left for the decoder to reject.
    """
    depth = 0
    in_string = False
    escaped = False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
            if depth > limit:
                raise CanonicalJsonError(CanonicalJsonReason.TOO_DEEP)
        elif ch in "]}":
            depth -= 1


def _is_surrogate(ch: str) -> bool:
    return "\ud800" <= ch <= "\udfff"


def _check_string(value: str) -> None:
    if any(_is_surrogate(ch) for ch in value):
        raise CanonicalJsonError(CanonicalJsonReason.LONE_SURROGATE)


def _object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        _check_string(key)
        if key in result:
            raise CanonicalJsonError(CanonicalJsonReason.DUPLICATE_KEY)
        if isinstance(value, str):
            _check_string(value)
        result[key] = value
    return result


def _reject_constant(_name: str) -> Any:
    raise CanonicalJsonError(CanonicalJsonReason.NON_FINITE_NUMBER)


def _parse_float(_text: str) -> float:
    # The stdlib decoder calls this hook with the RAW token text whenever the
    # token has a fraction or an exponent (``1.0``, ``1e2``, ``1E0``, ``-0.0``,
    # ``1e400``). The number rule rejects all of them before any float exists,
    # so ``5.0`` can never be canonicalized to ``5``.
    raise CanonicalJsonError(CanonicalJsonReason.NON_INTEGER_NUMBER)


def _parse_int(text: str) -> int:
    # Called with the RAW token text of an integer literal (``-?(0|[1-9]\d*)``).
    if text == "-0":
        raise CanonicalJsonError(CanonicalJsonReason.NEGATIVE_ZERO)
    # A safe integer has at most 16 digits; checking the length first avoids
    # converting huge digit strings (CPython also caps int() at 4300 digits).
    digits = text.lstrip("-")
    if len(digits) > 16:
        raise CanonicalJsonError(CanonicalJsonReason.INTEGER_OUT_OF_RANGE)
    value = int(text)
    if abs(value) > MAX_SAFE_INTEGER:
        raise CanonicalJsonError(CanonicalJsonReason.INTEGER_OUT_OF_RANGE)
    return value


def parse_json_strict(raw: bytes) -> dict[str, Any]:
    """Parse a request body as strict I-JSON and return the top-level object.

    Raises ``CanonicalJsonError`` (-> 422 ``validation_failed``) for invalid
    UTF-8, a byte order mark, malformed JSON, duplicate member names, lone
    surrogates (raw or ``\\uXXXX``-escaped), ``NaN``/``Infinity``, any number
    token containing ``.``/``e``/``E`` (``json_non_integer_number``), ``-0``
    (``json_negative_zero``), integers outside ``±(2**53-1)``, nesting depth
    above 32, or a top level that is not an object.

    The returned object therefore contains no ``float`` anywhere.
    """
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        raise CanonicalJsonError(CanonicalJsonReason.NOT_BYTES)
    data = bytes(raw)
    if data.startswith(b"\xef\xbb\xbf"):
        raise CanonicalJsonError(CanonicalJsonReason.BYTE_ORDER_MARK)
    try:
        # Strict codec: rejects overlong forms and encoded surrogates (ED A0 80).
        text = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise CanonicalJsonError(CanonicalJsonReason.INVALID_UTF8) from None
    check_json_depth(text)
    try:
        value = json.loads(
            text,
            object_pairs_hook=_object_pairs,
            parse_constant=_reject_constant,
            parse_float=_parse_float,
            parse_int=_parse_int,
        )
    except CanonicalJsonError:
        raise
    except (ValueError, RecursionError):
        raise CanonicalJsonError(CanonicalJsonReason.INVALID_JSON) from None
    if not isinstance(value, dict):
        raise CanonicalJsonError(CanonicalJsonReason.NOT_AN_OBJECT)
    # Strings inside arrays are not seen by the object hook; check them all.
    _validate_ijson(value, depth=1, allow_fractional=False)
    return value


# ---- RFC 8785 serialization -----------------------------------------------------

_ESCAPES: Final[dict[str, str]] = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\f": "\\f",
    "\r": "\\r",
}


def _serialize_string(value: str) -> str:
    # RFC 8785 §3.2.2.2: escape '"', '\\' and U+0000..U+001F (short forms where
    # they exist, otherwise \\u00xx in lowercase hex); everything else literal.
    out = ['"']
    for ch in value:
        esc = _ESCAPES.get(ch)
        if esc is not None:
            out.append(esc)
        elif ch < "\x20":
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _serialize_number(value: float) -> str:
    """ECMAScript Number::toString (ECMA-262 §7.1.12.1), as RFC 8785 §3.2.2.3 requires.

    ``repr(float)`` yields the shortest round-tripping decimal digits, which is
    exactly the digit string ECMAScript selects; only the layout differs.
    """
    if not math.isfinite(value):
        raise CanonicalJsonError(CanonicalJsonReason.NON_FINITE_NUMBER)
    if value == 0:
        return "0"  # also -0
    if value < 0:
        return "-" + _serialize_number(-value)
    text = float.__repr__(value)
    mantissa, _, exp_text = text.partition("e")
    exponent = int(exp_text) if exp_text else 0
    int_part, _, frac_part = mantissa.partition(".")
    digits = int_part + frac_part
    # value = 0.<digits> * 10**n
    n = len(int_part) + exponent
    stripped = digits.lstrip("0")
    n -= len(digits) - len(stripped)
    digits = stripped.rstrip("0")
    k = len(digits)
    if k <= n <= 21:
        return digits + "0" * (n - k)
    if 0 < n <= 21:
        return digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return "0." + "0" * (-n) + digits
    e = n - 1
    sign = "+" if e >= 0 else "-"
    head = digits if k == 1 else digits[0] + "." + digits[1:]
    return f"{head}e{sign}{abs(e)}"


def _utf16_sort_key(key: str) -> bytes:
    # RFC 8785 §3.2.3: sort member names by their UTF-16 code units.
    return key.encode("utf-16-be")


def _validate_ijson(value: Any, depth: int, *, allow_fractional: bool) -> None:
    """Iterative I-JSON check of an already-parsed value (types, strings, numbers, depth).

    With ``allow_fractional=False`` (the contract-wide number rule) any
    ``float`` is rejected, including ``1.0`` and ``-0.0``.
    """
    stack: list[tuple[Any, int]] = [(value, depth)]
    while stack:
        node, level = stack.pop()
        if isinstance(node, dict):
            if level > MAX_JSON_DEPTH:
                raise CanonicalJsonError(CanonicalJsonReason.TOO_DEEP)
            for key, item in node.items():
                if not isinstance(key, str):
                    raise CanonicalJsonError(CanonicalJsonReason.NON_STRING_KEY)
                _check_string(key)
                stack.append((item, level + 1))
        elif isinstance(node, list):
            if level > MAX_JSON_DEPTH:
                raise CanonicalJsonError(CanonicalJsonReason.TOO_DEEP)
            stack.extend((item, level + 1) for item in node)
        elif isinstance(node, str):
            _check_string(node)
        elif node is None or isinstance(node, bool):
            pass
        elif isinstance(node, int):
            if abs(node) > MAX_SAFE_INTEGER:
                raise CanonicalJsonError(CanonicalJsonReason.INTEGER_OUT_OF_RANGE)
        elif isinstance(node, float):
            if not math.isfinite(node):
                raise CanonicalJsonError(CanonicalJsonReason.NON_FINITE_NUMBER)
            if not allow_fractional:
                raise CanonicalJsonError(CanonicalJsonReason.NON_INTEGER_NUMBER)
        else:
            # tuples, sets, bytes, datetimes, Decimals ... are not I-JSON values.
            raise CanonicalJsonError(CanonicalJsonReason.UNSUPPORTED_TYPE)


def _serialize(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int):
        return str(int(value))  # |value| <= 2**53-1, so identical to Number::toString
    if isinstance(value, float):
        return _serialize_number(float(value))
    if isinstance(value, str):
        return _serialize_string(value)
    if isinstance(value, list):
        return "[" + ",".join(_serialize(item) for item in value) + "]"
    if isinstance(value, dict):
        members = sorted(value.items(), key=lambda kv: _utf16_sort_key(kv[0]))
        return "{" + ",".join(_serialize_string(k) + ":" + _serialize(v) for k, v in members) + "}"
    raise CanonicalJsonError(CanonicalJsonReason.UNSUPPORTED_TYPE)  # pragma: no cover


def jcs_canonicalize(value: Any, *, allow_fractional: bool = False) -> bytes:
    """Return the RFC 8785 canonical form of ``value`` as UTF-8 bytes.

    ``value`` must be built from ``dict`` (string keys), ``list``, ``str``,
    ``int`` (within ``±(2**53-1)``), ``bool`` and ``None``; a finite ``float``
    is accepted only with ``allow_fractional=True`` (RFC 8785 conformance
    vectors only; the contract-wide number rule forbids floats, raising
    ``json_non_integer_number``). Anything else raises ``CanonicalJsonError``.
    The value is validated in full before serialization, so recursion depth is
    bounded by 32.
    """
    _validate_ijson(value, depth=1, allow_fractional=allow_fractional)
    return _serialize(value).encode("utf-8")
