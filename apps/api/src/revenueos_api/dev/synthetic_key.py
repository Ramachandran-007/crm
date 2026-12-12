"""Identity of the committed synthetic TEST-ONLY Ed25519 key (D-11).

The fingerprint is a hard-coded constant, NOT computed from the file at runtime, so the
startup guard still recognises the key if the file is removed, renamed or re-encoded.
A unit test asserts the constant equals the fingerprint of the committed file.

Fingerprint = lowercase hex SHA-256 over the RAW 32-byte Ed25519 public key
(RFC 8032 encoding), never over a file's bytes (S01-SEC-68 P10).
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

__all__ = [
    "SYNTHETIC_PRIVATE_KEY_PATH",
    "SYNTHETIC_PUBLIC_KEY_PATH",
    "SYNTHETIC_PUBLIC_KEY_SHA256",
    "SYNTHETIC_TOKEN_AUDIENCE",
    "SYNTHETIC_TOKEN_ISSUER",
    "SYNTHETIC_TOKEN_KID",
]

_DIR = Path(__file__).resolve().parent

SYNTHETIC_PUBLIC_KEY_SHA256: Final = "083c1a2cd84567929b31df5182ff8bdf0eba67dd79702a634c42cd27c056d679"
SYNTHETIC_PUBLIC_KEY_PATH: Final = _DIR / "SYNTHETIC_TEST_ONLY_ed25519_public_key.pem"
# Present in source/editable installs only (excluded from wheels).
SYNTHETIC_PRIVATE_KEY_PATH: Final = _DIR / "SYNTHETIC_TEST_ONLY_ed25519_PRIVATE_key.pem"

# Default pinned token parameters (overridable by REVENUEOS_TOKEN_ISSUER / _AUDIENCE / _KID).
SYNTHETIC_TOKEN_ISSUER: Final = "revenueos-synthetic-issuer"
SYNTHETIC_TOKEN_AUDIENCE: Final = "revenueos-api"
SYNTHETIC_TOKEN_KID: Final = "revenueos-synthetic-ed25519-2026-12"
