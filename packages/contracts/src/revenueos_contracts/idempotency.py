"""``Idempotency-Key`` header validation (blueprint §10.1/§10.2, ratified D-01/D-23).

A key is 8-128 characters from ``[A-Za-z0-9_-]``. Uniqueness scope is
``UNIQUE (tenant_id, idempotency_key)`` where ``tenant_id`` comes only from the
authenticated principal. Each record stores ``principal_id`` and the
``request_fingerprint`` (``hashing.request_fingerprint``). Same key with a
different principal OR a different fingerprint returns one identical 409
``idempotency_key_conflict`` body. Records are kept ``IDEMPOTENCY_RETENTION_DAYS``
(7, D-23) and hold only the fingerprint and a response summary, never the
request body.
"""

from __future__ import annotations

import re
from typing import Final

__all__ = [
    "IDEMPOTENCY_KEY_MAX_LENGTH",
    "IDEMPOTENCY_KEY_MIN_LENGTH",
    "IDEMPOTENCY_KEY_PATTERN",
    "IDEMPOTENCY_RETENTION_DAYS",
    "InvalidIdempotencyKeyError",
    "is_valid_idempotency_key",
    "validate_idempotency_key",
]

IDEMPOTENCY_RETENTION_DAYS: Final = 7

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
