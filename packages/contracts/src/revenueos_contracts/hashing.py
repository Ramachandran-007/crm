"""Canonical JSON, request hash and request fingerprint (D-01, D-08).

Canonicalization is RFC 8785 (JCS), implemented in ``jcs.py``. The algorithm
is frozen for v1: changing it invalidates every stored fingerprint.

- ``canonical_request_hash(body)``: SHA-256 hex of the JCS bytes of the body.
- ``request_fingerprint(method, route, body, path=None)``: SHA-256 hex of the JCS
  bytes of ``{"body_hash": canonical_request_hash(body), "method": method, "route":
  route}``. For a route template with parameters the hashed object gains one
  member, ``"path": {"goal_id": "<lower-case hyphenated uuid>"}`` (D-44).
  This is what ``goal_requests`` stores next to ``principal_id`` (D-01):
  same key + different principal OR different fingerprint -> one identical
  409 ``idempotency_key_conflict``.

``body`` is the object returned by ``parse_json_strict(raw_body)``, i.e. the
request exactly as sent, before Pydantic defaults are applied.

Number rule (S01-ratified §8.2): both functions refuse any ``float`` in
``body`` (``CanonicalJsonError`` ``json_non_integer_number``), even if the
caller skipped ``parse_json_strict``. RFC 8785 would serialize ``5.0`` and
``5`` identically, so a float must never reach the hash.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from typing import Any, Final
from uuid import UUID

from .jcs import jcs_canonicalize

__all__ = [
    "FINGERPRINT_METHOD_PATTERN",
    "FINGERPRINT_ROUTE_PATTERN",
    "canonical_json",
    "canonical_request_hash",
    "request_fingerprint",
]

# Upper-case HTTP method token, and a route TEMPLATE (e.g. "/v1/goals",
# "/v1/goals/{goal_id}/commands"): never a concrete path or a query string.
FINGERPRINT_METHOD_PATTERN: Final = r"^[A-Z]{3,16}$"
FINGERPRINT_ROUTE_PATTERN: Final = r"^(/[a-z0-9_.-]+|/\{[a-z][a-z0-9_]{0,63}\})+$"
_METHOD_RE = re.compile(FINGERPRINT_METHOD_PATTERN)
_ROUTE_RE = re.compile(FINGERPRINT_ROUTE_PATTERN)


def canonical_json(value: Any, *, allow_fractional: bool = False) -> str:
    """RFC 8785 canonical JSON text of ``value`` (see ``jcs.jcs_canonicalize``).

    Integer-only by default (contract-wide number rule); ``allow_fractional``
    is for RFC 8785 conformance vectors only.
    """
    return jcs_canonicalize(value, allow_fractional=allow_fractional).decode("utf-8")


def canonical_request_hash(body: dict[str, Any]) -> str:
    """Lowercase SHA-256 hex digest (64 chars) of the RFC 8785 bytes of ``body``.

    Raises ``TypeError`` if ``body`` is not a ``dict`` (a programming error:
    ``parse_json_strict`` already rejects non-object bodies) and
    ``CanonicalJsonError`` (-> 422) if it is not valid I-JSON or contains a
    ``float`` (number rule; never ``allow_fractional``).
    """
    if not isinstance(body, dict):
        raise TypeError("canonical_request_hash expects a JSON object (dict)")
    return hashlib.sha256(jcs_canonicalize(body)).hexdigest()


# Path ids: the canonical 8-4-4-4-12 text in either letter case, nothing else.
_UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_ROUTE_PARAM_RE = re.compile(r"\{([^{}]*)\}")


def _fingerprint_path(route: str, path: Mapping[str, UUID | str] | None) -> dict[str, str]:
    params = _ROUTE_PARAM_RE.findall(route)
    if len(set(params)) != len(params):
        raise ValueError("route must not repeat a path parameter")
    if path is not None and not params:
        raise ValueError("a route without path parameters takes no path")
    if params and (not isinstance(path, Mapping) or set(path) != set(params)):
        raise ValueError("path must have exactly the parameters of the route template")
    normalized: dict[str, str] = {}
    for name, value in (path or {}).items():
        text = str(value) if isinstance(value, UUID) else value
        if not isinstance(text, str) or _UUID_RE.fullmatch(text) is None:
            raise ValueError("path values must be UUIDs")
        normalized[name] = text.lower()
    return normalized


def request_fingerprint(
    method: str,
    route: str,
    body: dict[str, Any],
    path: Mapping[str, UUID | str] | None = None,
) -> str:
    """D-01 request fingerprint: method + route template + canonical body hash,
    and for a route with path parameters also the path ids (D-44).

    ``method``, ``route`` and the keys of ``path`` are server-controlled (the
    matched route template, not the raw path), so a malformed value raises
    ``ValueError`` as a programming error rather than a client 422.

    ``path`` must have exactly the ``{...}`` parameters of ``route``; a template
    without parameters takes no ``path``. A command body does not name its goal,
    so without this a key reused for a second goal would replay the first goal's
    answer. A caller that forgets the goal therefore fails, and never gets a
    fingerprint that is equal for all goals (SR-72).

    A UUID in any letter case gives the same fingerprint. A value that is not a
    UUID raises ``ValueError``: the idempotency step runs before the path id is
    validated, so the caller checks the id first and answers a key that is found
    with 409 **without** computing a fingerprint.
    """
    if not isinstance(method, str) or _METHOD_RE.fullmatch(method) is None:
        raise ValueError("method must be an upper-case HTTP method token")
    if not isinstance(route, str) or len(route) > 256 or _ROUTE_RE.fullmatch(route) is None:
        raise ValueError("route must be a route template such as /v1/goals")
    ids = _fingerprint_path(route, path)
    material: dict[str, Any] = {
        "body_hash": canonical_request_hash(body),
        "method": method,
        "route": route,
    }
    if ids:  # absent for routes without parameters: every S01 fingerprint is unchanged
        material["path"] = ids
    return hashlib.sha256(jcs_canonicalize(material)).hexdigest()
