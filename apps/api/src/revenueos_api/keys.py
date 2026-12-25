"""Ed25519 verification-key loading and fingerprinting (D-11).

The loader accepts exactly these encodings of an Ed25519 PUBLIC key:

* PEM ``SubjectPublicKeyInfo`` (LF or CRLF line endings, surrounding whitespace allowed);
* DER ``SubjectPublicKeyInfo``;
* JWK ``{"kty": "OKP", "crv": "Ed25519", "x": "<base64url>"}`` (a JWK carrying the private
  ``d`` member is refused);
* the raw 32-byte public key.

Private keys, other key types and anything else are refused (fail closed). The fingerprint is
SHA-256 over the raw 32 public-key bytes, so every encoding of the same key has the same
fingerprint (S01-SEC-68 P10). Pure module: no FastAPI, no network.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
    load_der_public_key,
    load_pem_public_key,
)

__all__ = ["KeyLoadError", "VerificationKey", "load_verification_key", "parse_verification_key"]

_MAX_KEY_FILE_BYTES = 16 * 1024
_RAW_KEY_BYTES = 32


class KeyLoadError(ValueError):
    """The verification key could not be loaded as an Ed25519 public key. Never carries key bytes."""


@dataclass(frozen=True)
class VerificationKey:
    public_key: Ed25519PublicKey
    raw: bytes

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(self.raw).hexdigest()

    def __repr__(self) -> str:
        return f"VerificationKey(fingerprint_16={self.fingerprint[:16]!r})"


def _from_public(key: object) -> VerificationKey:
    if not isinstance(key, Ed25519PublicKey):
        raise KeyLoadError("verification key is not an Ed25519 public key")
    return VerificationKey(public_key=key, raw=key.public_bytes(Encoding.Raw, PublicFormat.Raw))


def _b64url_strict(value: str) -> bytes:
    padded = value + "=" * (-len(value) % 4)
    try:
        raw = base64.b64decode(padded, altchars=b"-_", validate=True)
    except (binascii.Error, ValueError):
        raise KeyLoadError("JWK x is not base64url") from None
    if base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii") != value:
        raise KeyLoadError("JWK x is not canonical base64url")
    return raw


def parse_verification_key(data: bytes) -> VerificationKey:
    """Parse one of the accepted encodings. Raises ``KeyLoadError``."""
    if not isinstance(data, bytes) or not data:
        raise KeyLoadError("verification key is empty")
    if len(data) > _MAX_KEY_FILE_BYTES:
        raise KeyLoadError("verification key file is too large")
    if len(data) == _RAW_KEY_BYTES:  # checked first: raw bytes may look like any text prefix
        return _from_public(Ed25519PublicKey.from_public_bytes(data))
    stripped = data.strip()
    if b"PRIVATE KEY" in stripped:
        raise KeyLoadError("a private key was supplied where a public verification key is required")
    if stripped.startswith(b"-----BEGIN"):
        normalised = stripped.replace(b"\r\n", b"\n") + b"\n"
        try:
            return _from_public(load_pem_public_key(normalised))
        except (ValueError, TypeError):
            raise KeyLoadError("PEM is not a valid public key") from None
    if stripped.startswith(b"{"):
        try:
            jwk = json.loads(stripped.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise KeyLoadError("JWK is not valid JSON") from None
        if not isinstance(jwk, dict):
            raise KeyLoadError("JWK must be a JSON object")
        if "d" in jwk:
            raise KeyLoadError("a private JWK was supplied where a public verification key is required")
        if jwk.get("kty") != "OKP" or jwk.get("crv") != "Ed25519" or not isinstance(jwk.get("x"), str):
            raise KeyLoadError("JWK must be kty=OKP, crv=Ed25519 with a string x")
        raw = _b64url_strict(jwk["x"])
        if len(raw) != _RAW_KEY_BYTES:
            raise KeyLoadError("JWK x must decode to 32 bytes")
        return _from_public(Ed25519PublicKey.from_public_bytes(raw))
    try:
        return _from_public(load_der_public_key(data))
    except (ValueError, TypeError):
        raise KeyLoadError("unrecognised verification key encoding") from None


def load_verification_key(path: str | Path) -> VerificationKey:
    p = Path(path)
    try:
        with p.open("rb") as fh:
            data = fh.read(_MAX_KEY_FILE_BYTES + 1)
    except OSError:
        raise KeyLoadError("verification key file cannot be read") from None
    return parse_verification_key(data)
