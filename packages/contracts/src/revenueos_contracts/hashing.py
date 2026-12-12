"""Canonical JSON and request hashing for idempotency (blueprint §10.2).

The request hash binds an ``Idempotency-Key`` to the exact request body:
same key + same hash  -> replay the original response;
same key + different hash -> 409 ``idempotency_conflict``.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

__all__ = ["canonical_json", "canonical_request_hash"]


def canonical_json(value: Any) -> str:
    """Serialize ``value`` to canonical JSON text.

    Rules (frozen for ``v1``; changing them invalidates stored hashes):
    - object keys sorted (``sort_keys=True``), recursively;
    - no insignificant whitespace (``separators=(",", ":")``);
    - non-ASCII emitted as UTF-8, not ``\\uXXXX`` escapes (``ensure_ascii=False``);
    - ``NaN``/``Infinity`` rejected (``allow_nan=False``) -> ``ValueError``;
    - no Unicode normalization is applied: ``"é"`` (NFC) and ``"e\\u0301"``
      (NFD) hash differently by design.
    """
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def canonical_request_hash(body: dict[str, Any]) -> str:
    """Return the lowercase SHA-256 hex digest (64 chars) of ``canonical_json(body)``
    encoded as UTF-8.

    ``body`` must be the JSON object exactly as parsed from the request
    (``json.loads(raw_body)``), i.e. before Pydantic defaults are applied, so
    that the hash reflects what the client sent.
    """
    if not isinstance(body, dict):
        raise TypeError("canonical_request_hash expects a JSON object (dict)")
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
