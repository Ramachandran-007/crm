"""``Idempotency-Key`` header validation (blueprint §10.1/§10.2).

A key is 8-128 characters from ``[A-Za-z0-9_-]``. Uniqueness scope is
``(tenant_id, idempotency_key)`` where ``tenant_id`` comes only from the
authenticated principal (see docs/contracts/README.md).
"""

from __future__ import annotations

import re

__all__ = [
    "IDEMPOTENCY_KEY_MAX_LENGTH",
    "IDEMPOTENCY_KEY_MIN_LENGTH",
    "IDEMPOTENCY_KEY_PATTERN",
    "InvalidIdempotencyKeyError",
    "is_valid_idempotency_key",
    "validate_idempotency_key",
]

IDEMPOTENCY_KEY_MIN_LENGTH = 8
IDEMPOTENCY_KEY_MAX_LENGTH = 128
IDEMPOTENCY_KEY_PATTERN = r"^[A-Za-z0-9_-]{8,128}$"
_KEY_RE = re.compile(r"[A-Za-z0-9_-]{8,128}")


class InvalidIdempotencyKeyError(ValueError):
    """Raised when an Idempotency-Key is missing or malformed (-> HTTP 422)."""


def is_valid_idempotency_key(key: object) -> bool:
    return isinstance(key, str) and _KEY_RE.fullmatch(key) is not None


def validate_idempotency_key(key: object) -> str:
    """Return ``key`` unchanged if valid, else raise ``InvalidIdempotencyKeyError``.

    No trimming, case-folding or normalization is performed: the header value
    must already be exactly valid. The error message never echoes the value.
    """
    if not isinstance(key, str):
        raise InvalidIdempotencyKeyError("Idempotency-Key is required and must be a string")
    if _KEY_RE.fullmatch(key) is None:
        raise InvalidIdempotencyKeyError(
            "Idempotency-Key must be 8-128 characters from [A-Za-z0-9_-]"
        )
    return key
