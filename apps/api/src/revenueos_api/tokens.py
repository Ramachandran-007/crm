"""Synthetic bearer-token verifier (D-11, ROS-003). Pure module: no FastAPI, no DB, no network.

H-SEC-7 entry point: ``verify_synthetic_token(token, *, now, config=None) -> Principal``. It
raises ``AuthenticationError`` whose ``reason`` is for SERVER LOGS ONLY; every failure maps to
one identical 401 body (D-04). Constants: ``MAX_SKEW_SECONDS`` (60), ``MAX_LIFETIME_SECONDS`` (900).

Rules (restrictive defaults):

* Compact JWS with exactly three non-empty base64url segments, canonical encoding, total length
  at most ``MAX_TOKEN_CHARS``.
* Protected header: a strict JSON object whose members are a subset of ``{alg, typ, kid}``;
  ``alg`` is exactly ``"EdDSA"`` (``none``, HS*, RS*, ES*, any case variant: refused); ``kid``
  equals the pinned kid; ``typ`` absent or ``"JWT"``. ``jwk``/``jku``/``x5u``/``crit`` and every
  other member are refused, so no key is ever fetched or taken from the token (S01-SEC-28).
* Ed25519 signature (64 bytes) over ``ASCII(header "." payload)`` with the configured key. The
  claims are parsed only after the signature verified.
* Claims: a strict JSON object whose members are a subset of
  ``{iss, aud, sub, tenant_id, roles, iat, nbf, exp, jti}``; ``iss`` and ``aud`` are strings equal
  to the pinned values (an ``aud`` array is refused, Q-62 (ADR-Q3)); ``sub`` is an OpaqueId;
  ``tenant_id`` is a canonical lower-case UUID string, not nil; ``roles`` is an array of strings;
  ``iat``, ``nbf``, ``exp`` are required JSON integers (not booleans, strings or floats).
* Time, with skew ``S`` (``0 <= S <= MAX_SKEW_SECONDS``): reject if ``now > exp + S``,
  ``now < nbf - S`` or ``iat > now + S``; reject if ``exp - iat > max_lifetime`` (at most
  ``MAX_LIFETIME_SECONDS``); reject if ``exp <= iat`` or ``exp <= nbf``.
* Last check (D-47, S02_COMMAND_CONTRACT.md §3.1): reject a token whose roles hold ``agent`` and
  a human role (``agent_with_human_role``). Such a token cannot be attributed to either, so it is
  not a principal on any route. ``["agent"]`` alone still authenticates (and is then 403).

The tenant's existence and status are NOT checked here (that needs the DB; ``app`` does it
right after, and an unknown tenant gets the same 401 body).
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from cryptography.exceptions import InvalidSignature

from . import config as _cfg
from .capabilities import mixes_agent_and_human
from .config import MAX_LIFETIME_SECONDS, MAX_SKEW_SECONDS, Settings
from .dev.synthetic_key import SYNTHETIC_PUBLIC_KEY_PATH
from .keys import VerificationKey, load_verification_key

__all__ = [
    "MAX_LIFETIME_SECONDS",
    "MAX_SKEW_SECONDS",
    "MAX_TOKEN_CHARS",
    "AuthenticationError",
    "Principal",
    "TokenVerifierConfig",
    "principal_from_authorization",
    "verify_synthetic_token",
]

MAX_TOKEN_CHARS: Final = 4096
_MAX_SEGMENT_JSON_BYTES: Final = 2048
_SIGNATURE_BYTES: Final = 64
_MAX_ROLES: Final = 16
_MAX_ROLE_CHARS: Final = 64
_MAX_INT_CLAIM: Final = 2**53 - 1

_SEGMENT_RE = re.compile(r"[A-Za-z0-9_-]+")
# Scheme is case-insensitive (RFC 9110 §11.1); exactly one space; token68-ish charset for JWS.
_BEARER_RE = re.compile(r"[Bb][Ee][Aa][Rr][Ee][Rr] ([A-Za-z0-9._-]{1,4096})")
_OPAQUE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@-]{0,127}")
_CANONICAL_UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_ALLOWED_HEADER: Final = frozenset({"alg", "typ", "kid"})
_ALLOWED_CLAIMS: Final = frozenset({"iss", "aud", "sub", "tenant_id", "roles", "iat", "nbf", "exp", "jti"})


class AuthenticationError(Exception):
    """Authentication failed. ``reason`` is logged server-side only, never returned (D-04)."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class Principal:
    """Authenticated synthetic principal. ``tenant_id`` comes ONLY from here (A-01)."""

    sub: str
    tenant_id: uuid.UUID
    roles: frozenset[str]


@dataclass(frozen=True)
class TokenVerifierConfig:
    key: VerificationKey
    issuer: str
    audience: str
    kid: str
    skew_seconds: int
    max_lifetime_seconds: int

    def __post_init__(self) -> None:
        # Defence in depth for SR-08: the startup guard (check token_config) refuses first.
        if not (self.issuer.strip() and self.audience.strip() and self.kid.strip()):
            raise ValueError("issuer, audience and kid must be non-empty (D-11, SR-08)")
        if not (0 <= self.skew_seconds <= MAX_SKEW_SECONDS):
            raise ValueError("skew_seconds must be within 0..60 (D-11)")
        if not (1 <= self.max_lifetime_seconds <= MAX_LIFETIME_SECONDS):
            raise ValueError("max_lifetime_seconds must be within 1..900 (D-11)")

    @classmethod
    def from_settings(cls, settings: Settings, key: VerificationKey) -> TokenVerifierConfig:
        return cls(
            key=key,
            issuer=settings.token_issuer,
            audience=settings.token_audience,
            kid=settings.token_kid,
            skew_seconds=settings.token_skew_seconds,
            max_lifetime_seconds=settings.token_max_lifetime_seconds,
        )

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> TokenVerifierConfig:
        """Verifier config from the same ``REVENUEOS_TOKEN_*`` variables the API reads (no DSN needed)."""
        env = os.environ if env is None else env
        key_file = env.get("REVENUEOS_TOKEN_PUBLIC_KEY_FILE") or ""
        return cls(
            key=load_verification_key(key_file or SYNTHETIC_PUBLIC_KEY_PATH),
            # Synthetic defaults only in local/test (SR-08); elsewhere unset -> "" -> ValueError.
            issuer=_cfg.token_identity(env, _cfg.ISSUER_ENV),
            audience=_cfg.token_identity(env, _cfg.AUDIENCE_ENV),
            kid=_cfg.token_identity(env, _cfg.KID_ENV),
            skew_seconds=_cfg._int(env, "REVENUEOS_TOKEN_SKEW_SECONDS", _cfg.DEFAULT_SKEW_SECONDS, 0, MAX_SKEW_SECONDS),
            max_lifetime_seconds=_cfg._int(
                env, "REVENUEOS_TOKEN_MAX_LIFETIME_SECONDS", MAX_LIFETIME_SECONDS, 1, MAX_LIFETIME_SECONDS
            ),
        )


def _b64url_decode(segment: str) -> bytes:
    if not _SEGMENT_RE.fullmatch(segment):
        raise AuthenticationError("malformed_token")
    padded = segment + "=" * (-len(segment) % 4)
    try:
        raw = base64.b64decode(padded, altchars=b"-_", validate=True)
    except (binascii.Error, ValueError):
        raise AuthenticationError("malformed_token") from None
    if base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii") != segment:
        raise AuthenticationError("malformed_token")  # non-canonical encoding (REV-13 class)
    return raw


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate member")
        out[k] = v
    return out


def _reject_constant(_name: str) -> Any:
    raise ValueError("non-finite number")


def _strict_json_object(raw: bytes, reason: str) -> dict[str, Any]:
    if len(raw) > _MAX_SEGMENT_JSON_BYTES:
        raise AuthenticationError(reason)
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates, parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise AuthenticationError(reason) from None
    if not isinstance(value, dict):
        raise AuthenticationError(reason)
    return value


def _int_claim(claims: Mapping[str, Any], name: str) -> int:
    value = claims.get(name)
    if type(value) is not int or not (0 <= value <= _MAX_INT_CLAIM):
        raise AuthenticationError("bad_claims")
    return value


def verify_synthetic_token(token: str, *, now: int, config: TokenVerifierConfig | None = None) -> Principal:
    """Verify a synthetic EdDSA token at time ``now`` (Unix seconds, injectable clock)."""
    cfg = config if config is not None else TokenVerifierConfig.from_env()
    if type(now) is not int:
        raise TypeError("now must be an int (Unix seconds)")
    if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_CHARS or not token.isascii():
        raise AuthenticationError("malformed_token")
    parts = token.split(".")
    if len(parts) != 3 or not all(parts):
        raise AuthenticationError("malformed_token")
    h_seg, p_seg, s_seg = parts

    header = _strict_json_object(_b64url_decode(h_seg), "bad_header")
    if not set(header) <= _ALLOWED_HEADER:
        raise AuthenticationError("bad_header")
    if header.get("alg") != "EdDSA":
        raise AuthenticationError("unsupported_alg")
    if "typ" in header and header["typ"] != "JWT":
        raise AuthenticationError("bad_header")
    if not isinstance(header.get("kid"), str) or header["kid"] != cfg.kid:
        raise AuthenticationError("unknown_kid")

    signature = _b64url_decode(s_seg)
    if len(signature) != _SIGNATURE_BYTES:
        raise AuthenticationError("bad_signature")
    try:
        cfg.key.public_key.verify(signature, f"{h_seg}.{p_seg}".encode("ascii"))
    except InvalidSignature:
        raise AuthenticationError("bad_signature") from None

    claims = _strict_json_object(_b64url_decode(p_seg), "bad_claims")
    if not set(claims) <= _ALLOWED_CLAIMS:
        raise AuthenticationError("bad_claims")
    if not isinstance(claims.get("iss"), str) or claims["iss"] != cfg.issuer:
        raise AuthenticationError("issuer_mismatch")
    if not isinstance(claims.get("aud"), str) or claims["aud"] != cfg.audience:
        raise AuthenticationError("audience_mismatch")
    sub = claims.get("sub")
    if not isinstance(sub, str) or not _OPAQUE_ID_RE.fullmatch(sub):
        raise AuthenticationError("bad_claims")
    tid = claims.get("tenant_id")
    if not isinstance(tid, str) or not _CANONICAL_UUID_RE.fullmatch(tid):
        raise AuthenticationError("bad_claims")
    tenant_id = uuid.UUID(tid)
    if tenant_id.int == 0:
        raise AuthenticationError("bad_claims")
    roles = claims.get("roles")
    if (
        not isinstance(roles, list)
        or len(roles) > _MAX_ROLES
        or not all(isinstance(r, str) and 0 < len(r) <= _MAX_ROLE_CHARS for r in roles)
    ):
        raise AuthenticationError("bad_claims")
    if "jti" in claims and (not isinstance(claims["jti"], str) or not (0 < len(claims["jti"]) <= 128)):
        raise AuthenticationError("bad_claims")

    exp, iat, nbf = _int_claim(claims, "exp"), _int_claim(claims, "iat"), _int_claim(claims, "nbf")
    skew = cfg.skew_seconds
    if exp <= iat or exp <= nbf:
        raise AuthenticationError("bad_claims")
    if exp - iat > cfg.max_lifetime_seconds:
        raise AuthenticationError("lifetime_exceeded")
    if now > exp + skew:
        raise AuthenticationError("expired")
    if now < nbf - skew:
        raise AuthenticationError("not_yet_valid")
    if iat > now + skew:
        raise AuthenticationError("issued_in_future")

    role_set = frozenset(roles)
    if mixes_agent_and_human(role_set):
        raise AuthenticationError("agent_with_human_role")

    return Principal(sub=sub, tenant_id=tenant_id, roles=role_set)


def principal_from_authorization(values: Sequence[str], *, now: int, config: TokenVerifierConfig) -> Principal:
    """Authenticate from the list of ``Authorization`` header values (never the query string)."""
    if not values:
        raise AuthenticationError("missing_credentials")
    if len(values) != 1:
        raise AuthenticationError("malformed_authorization")
    match = _BEARER_RE.fullmatch(values[0])
    if match is None:
        raise AuthenticationError("malformed_authorization")
    return verify_synthetic_token(match.group(1), now=now, config=config)
