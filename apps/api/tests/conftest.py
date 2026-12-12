"""Backend-owned unit tests for revenueos_api (not the QA/security suites, D-07)."""

from __future__ import annotations

from typing import Any

import pytest
from api_testkit import SKEW, b64url, compact

from revenueos_api.dev.synthetic_key import (
    SYNTHETIC_PRIVATE_KEY_PATH,
    SYNTHETIC_PUBLIC_KEY_PATH,
    SYNTHETIC_TOKEN_AUDIENCE,
    SYNTHETIC_TOKEN_ISSUER,
    SYNTHETIC_TOKEN_KID,
)
from revenueos_api.keys import load_verification_key
from revenueos_api.tokens import TokenVerifierConfig


@pytest.fixture(scope="session")
def private_key():
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    return load_pem_private_key(SYNTHETIC_PRIVATE_KEY_PATH.read_bytes(), password=None)


@pytest.fixture(scope="session")
def verifier() -> TokenVerifierConfig:
    return TokenVerifierConfig(
        key=load_verification_key(SYNTHETIC_PUBLIC_KEY_PATH),
        issuer=SYNTHETIC_TOKEN_ISSUER,
        audience=SYNTHETIC_TOKEN_AUDIENCE,
        kid=SYNTHETIC_TOKEN_KID,
        skew_seconds=SKEW,
        max_lifetime_seconds=900,
    )


@pytest.fixture
def sign(private_key):
    def _sign(claim_set: dict[str, Any], header: dict[str, Any] | None = None, key=None) -> str:
        hdr = {"alg": "EdDSA", "typ": "JWT", "kid": SYNTHETIC_TOKEN_KID} if header is None else header
        signing_input = f"{b64url(compact(hdr))}.{b64url(compact(claim_set))}"
        sig = (key or private_key).sign(signing_input.encode("ascii"))
        return f"{signing_input}.{b64url(sig)}"

    return _sign
