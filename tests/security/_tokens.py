"""Synthetic JWS token helper for the S01 security suite (S01_SECURITY_TEST_LIST §3.4).

QA-owned. Imports no implementation code. Tokens are built BY HAND (base64url of
compact JSON) so the suite can also emit malformed and hostile headers that a JWT
library would refuse. Signing uses ``cryptography`` (pinned exactly in
``tests/requirements-test.txt``).

Inputs come from the environment (all optional until the API exists):
  REVENUEOS_SYNTHETIC_SIGNING_KEY_FILE   committed synthetic Ed25519 test private key (PEM), local/test only
  REVENUEOS_TOKEN_ISSUER / _AUDIENCE / _KID
  REVENUEOS_TOKEN_SKEW_SECONDS           (S)
  REVENUEOS_TOKEN_MAX_LIFETIME_SECONDS   (900)

Never print a token in an assertion message or in pytest output.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

ED25519_SIGNATURE_BYTES = 64
TAMPER_BYTE_INDEX = 32
TAMPER_XOR = 0x01


class TamperSelfCheckError(AssertionError):
    """The deterministic tamper did not actually change the signature (REV-13 guard)."""


# ---------------------------------------------------------------------------
# base64url, strict
# ---------------------------------------------------------------------------
def b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64url_decode_strict(segment: str) -> bytes:
    """Decode an unpadded base64url segment and require it to be CANONICAL.

    Re-encoding the decoded bytes must give back the identical string. A
    non-canonical segment (non-zero trailing bits, stray characters) is
    rejected, so two different strings can never silently decode to the
    same bytes (the REV-13 defect).
    """
    if not isinstance(segment, str) or not segment:
        raise ValueError("empty or non-string base64url segment")
    padded = segment + "=" * (-len(segment) % 4)
    try:
        raw = base64.b64decode(padded, altchars=b"-_", validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("segment is not strict base64url") from exc
    if b64url_encode(raw) != segment:
        raise ValueError("segment is not canonical base64url")
    return raw


def _compact_json(obj: Any) -> bytes:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


# ---------------------------------------------------------------------------
# Keys
# ---------------------------------------------------------------------------
def generate_ed25519():
    """Attacker / self-test key, generated at runtime, never written to the repo."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    return Ed25519PrivateKey.generate()


def load_synthetic_signing_key(path: str | None = None):
    """Load the committed synthetic Ed25519 private key named by the env var."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    path = path or os.environ.get("REVENUEOS_SYNTHETIC_SIGNING_KEY_FILE")
    if not path:
        raise LookupError("REVENUEOS_SYNTHETIC_SIGNING_KEY_FILE is not set")
    key = load_pem_private_key(Path(path).read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise TypeError("synthetic signing key must be Ed25519")
    return key


# ---------------------------------------------------------------------------
# Minting
# ---------------------------------------------------------------------------
def default_header(kid: str | None = None) -> dict[str, Any]:
    return {"alg": "EdDSA", "typ": "JWT", "kid": kid or os.environ.get("REVENUEOS_TOKEN_KID", "")}


def default_claims(*, sub: str, tenant_id: str, roles: list[str] | None = None, now: int | None = None) -> dict:
    now = int(time.time()) if now is None else now
    return {
        "iss": os.environ.get("REVENUEOS_TOKEN_ISSUER", ""),
        "aud": os.environ.get("REVENUEOS_TOKEN_AUDIENCE", ""),
        "sub": sub,
        "tenant_id": tenant_id,
        "roles": ["business_owner"] if roles is None else roles,
        "iat": now,
        "nbf": now,
        "exp": now + 600,
        "jti": str(uuid.uuid4()),
    }


def sign_eddsa(header: dict[str, Any], claims: dict[str, Any], key) -> str:
    signing_input = f"{b64url_encode(_compact_json(header))}.{b64url_encode(_compact_json(claims))}"
    signature = key.sign(signing_input.encode("ascii"))
    return f"{signing_input}.{b64url_encode(signature)}"


def verify_eddsa(token: str, public_key) -> bool:
    """Reference check used only by the helper self-tests (not by API tests)."""
    from cryptography.exceptions import InvalidSignature

    h, p, s = token.split(".")
    try:
        public_key.verify(b64url_decode_strict(s), f"{h}.{p}".encode("ascii"))
    except (InvalidSignature, ValueError):
        return False
    return True


# ---------------------------------------------------------------------------
# Tampering (REV-13 fix)
# ---------------------------------------------------------------------------
def tamper_signature(token: str) -> str:
    """Deterministically corrupt the signature segment of an Ed25519 JWS.

    Strict-decodes segment 3 (canonical input required), asserts it is 64
    bytes, XORs byte index 32 with 0x01 and re-encodes without padding. The
    self-check FAILS (never skips) unless both the decoded bytes and the
    encoded string changed. It never relies on the last character, which
    carries only 2 significant bits for a 64-byte value (REV-13).
    """
    parts = token.split(".")
    if len(parts) != 3:
        raise TamperSelfCheckError("token does not have exactly 3 segments")
    original = b64url_decode_strict(parts[2])
    if len(original) != ED25519_SIGNATURE_BYTES:
        raise TamperSelfCheckError(f"signature is {len(original)} bytes, expected {ED25519_SIGNATURE_BYTES}")
    mutated = bytearray(original)
    mutated[TAMPER_BYTE_INDEX] ^= TAMPER_XOR
    new_segment = b64url_encode(bytes(mutated))
    if b64url_decode_strict(new_segment) == original or new_segment == parts[2]:
        raise TamperSelfCheckError("tamper_signature did not change the signature")
    return ".".join((parts[0], parts[1], new_segment))


def tamper_payload(token: str, **changes: Any) -> str:
    """Edit claims in segment 2 WITHOUT re-signing; segments 1 and 3 unchanged."""
    h, p, s = token.split(".")
    claims = json.loads(b64url_decode_strict(p))
    claims.update(changes)
    new_p = b64url_encode(_compact_json(claims))
    if new_p == p:
        raise TamperSelfCheckError("tamper_payload did not change the payload")
    return f"{h}.{new_p}.{s}"
