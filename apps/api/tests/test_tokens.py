"""verify_synthetic_token (H-SEC-7) and Authorization parsing. Negative cases first (D-11)."""

from __future__ import annotations

import hashlib
import hmac
import json

import pytest
from api_testkit import DROP, SKEW, TENANT_A, b64url, claims, compact
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from revenueos_api.dev.synthetic_key import SYNTHETIC_TOKEN_KID
from revenueos_api.tokens import (
    MAX_LIFETIME_SECONDS,
    MAX_SKEW_SECONDS,
    AuthenticationError,
    principal_from_authorization,
    verify_synthetic_token,
)

NOW = 1_800_000_000


def _reason(token: str, verifier, now: int = NOW) -> str:
    with pytest.raises(AuthenticationError) as info:
        verify_synthetic_token(token, now=now, config=verifier)
    return info.value.reason


def test_constants() -> None:
    assert MAX_SKEW_SECONDS <= 60
    assert MAX_LIFETIME_SECONDS == 900


def test_valid_token(sign, verifier) -> None:
    p = verify_synthetic_token(sign(claims(NOW)), now=NOW, config=verifier)
    assert p.tenant_id == TENANT_A and p.sub == "unit-principal-a1" and p.roles == {"business_owner"}


@pytest.mark.parametrize("alg", ["none", "None", "NONE", "nOnE", "HS256", "RS256", "ES256", "eddsa", "Ed25519"])
def test_algorithms_other_than_eddsa_are_refused(sign, verifier, alg: str) -> None:
    tok = sign(claims(NOW), header={"alg": alg, "typ": "JWT", "kid": SYNTHETIC_TOKEN_KID})
    assert _reason(tok, verifier) == "unsupported_alg"
    h, p, _ = tok.split(".")
    assert _reason(f"{h}.{p}.", verifier) == "malformed_token"  # empty signature segment


def test_hs256_with_public_key_as_secret_is_refused(verifier) -> None:
    pub = verifier.key.public_key
    for secret in (
        pub.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo),
        pub.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo),
        pub.public_bytes(Encoding.Raw, PublicFormat.Raw),
    ):
        si = f"{b64url(compact({'alg': 'HS256', 'kid': SYNTHETIC_TOKEN_KID}))}.{b64url(compact(claims(NOW)))}"
        tok = f"{si}.{b64url(hmac.new(secret, si.encode(), hashlib.sha256).digest())}"
        assert _reason(tok, verifier) == "unsupported_alg"


@pytest.mark.parametrize(
    "header,reason",
    [
        ({"alg": "EdDSA", "typ": "JWT"}, "unknown_kid"),
        ({"alg": "EdDSA", "kid": "attacker"}, "unknown_kid"),
        ({"alg": "EdDSA", "kid": "../../../../dev/null"}, "unknown_kid"),
        ({"alg": "EdDSA", "kid": SYNTHETIC_TOKEN_KID, "jku": "http://127.0.0.1:1/k"}, "bad_header"),
        ({"alg": "EdDSA", "kid": SYNTHETIC_TOKEN_KID, "x5u": "http://127.0.0.1:1/k"}, "bad_header"),
        ({"alg": "EdDSA", "kid": SYNTHETIC_TOKEN_KID, "jwk": {"kty": "OKP"}}, "bad_header"),
        ({"alg": "EdDSA", "kid": SYNTHETIC_TOKEN_KID, "crit": ["x-unknown"]}, "bad_header"),
        ({"alg": "EdDSA", "kid": SYNTHETIC_TOKEN_KID, "typ": "JWS"}, "bad_header"),
        ({"kid": SYNTHETIC_TOKEN_KID}, "unsupported_alg"),
    ],
)
def test_header_pinning(sign, verifier, header, reason: str) -> None:
    assert _reason(sign(claims(NOW), header=header), verifier) == reason


def test_foreign_key_and_tampering(sign, verifier) -> None:
    assert _reason(sign(claims(NOW), key=Ed25519PrivateKey.generate()), verifier) == "bad_signature"
    tok = sign(claims(NOW))
    h, p, s = tok.split(".")
    sig = bytearray(__import__("base64").urlsafe_b64decode(s + "=="))
    sig[32] ^= 0x01
    assert _reason(f"{h}.{p}.{b64url(bytes(sig))}", verifier) == "bad_signature"
    forged = b64url(compact(claims(NOW, tenant_id="019b1a00-5eed-7000-8000-00000000000b")))
    assert _reason(f"{h}.{forged}.{s}", verifier) == "bad_signature"
    assert _reason(f"{h}.{p}.{b64url(bytes(sig[:63]))}", verifier) == "bad_signature"


@pytest.mark.parametrize(
    "token",
    ["", "a", "a.b", "a.b.c.d", "a.b.c.d.e", "x" * 8192, "é.b.c", "a..c", "a.b.c=", "a.b.c+/"],
)
def test_malformed(verifier, token: str) -> None:
    assert _reason(token, verifier) in {"malformed_token", "bad_header"}


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"iss": "https://evil.example"}, "issuer_mismatch"),
        ({"iss": DROP}, "issuer_mismatch"),
        ({"iss": ["revenueos-synthetic-issuer"]}, "issuer_mismatch"),
        ({"aud": "other-service"}, "audience_mismatch"),
        ({"aud": DROP}, "audience_mismatch"),
        ({"aud": ["revenueos-api"]}, "audience_mismatch"),
        ({"aud": ["revenueos-api", "other"]}, "audience_mismatch"),
        ({"sub": DROP}, "bad_claims"),
        ({"sub": "has space"}, "bad_claims"),
        ({"tenant_id": DROP}, "bad_claims"),
        ({"tenant_id": "not-a-uuid"}, "bad_claims"),
        ({"tenant_id": [str(TENANT_A)]}, "bad_claims"),
        ({"tenant_id": 123}, "bad_claims"),
        ({"tenant_id": ""}, "bad_claims"),
        ({"tenant_id": str(TENANT_A).upper()}, "bad_claims"),
        ({"tenant_id": "00000000-0000-0000-0000-000000000000"}, "bad_claims"),
        ({"roles": DROP}, "bad_claims"),
        ({"roles": "business_owner"}, "bad_claims"),
        ({"capabilities": ["goal.create"]}, "bad_claims"),
        ({"exp": DROP}, "bad_claims"),
        ({"iat": None}, "bad_claims"),
        ({"nbf": "1800000000"}, "bad_claims"),
        ({"exp": True}, "bad_claims"),
        ({"exp": float(NOW + 600)}, "bad_claims"),
    ],
)
def test_claims(sign, verifier, changes, reason: str) -> None:
    assert _reason(sign(claims(NOW, **changes)), verifier) == reason


def test_duplicate_claim_keys_are_refused(private_key, verifier) -> None:
    hdr = b64url(compact({"alg": "EdDSA", "kid": SYNTHETIC_TOKEN_KID}))
    body = json.dumps(claims(NOW))[:-1] + ', "tenant_id": "019b1a00-5eed-7000-8000-00000000000b"}'
    si = f"{hdr}.{b64url(body.encode())}"
    tok = f"{si}.{b64url(private_key.sign(si.encode()))}"
    assert _reason(tok, verifier) == "bad_claims"


def test_time_boundaries_with_injected_clock(sign, verifier) -> None:
    t = NOW
    tok = sign(claims(t - 600, exp=t))
    verify_synthetic_token(tok, now=t + SKEW, config=verifier)
    assert _reason(tok, verifier, now=t + SKEW + 1) == "expired"
    tok = sign(claims(t, nbf=t, exp=t + 600))
    verify_synthetic_token(tok, now=t - SKEW, config=verifier)
    assert _reason(tok, verifier, now=t - SKEW - 1) == "not_yet_valid"
    verify_synthetic_token(sign(claims(t, exp=t + 900)), now=t, config=verifier)
    assert _reason(sign(claims(t, exp=t + 901)), verifier, now=t) == "lifetime_exceeded"
    assert _reason(sign(claims(t, iat=t - 600, exp=t + 301)), verifier, now=t) == "lifetime_exceeded"
    assert _reason(sign(claims(t, iat=t + SKEW + 5, nbf=t, exp=t + 600)), verifier, now=t) == "issued_in_future"


@pytest.mark.parametrize(
    "values,reason",
    [
        ([], "missing_credentials"),
        (["Bearer"], "malformed_authorization"),
        (["Bearer "], "malformed_authorization"),
        (["Basic dXNlcjpwYXNz"], "malformed_authorization"),
        (["Bearer  x.y.z"], "malformed_authorization"),
        (["Bearer not-a-real-token"], "malformed_token"),
    ],
)
def test_authorization_header(verifier, values, reason: str) -> None:
    with pytest.raises(AuthenticationError) as info:
        principal_from_authorization(values, now=NOW, config=verifier)
    assert info.value.reason == reason


def test_authorization_header_variants(sign, verifier) -> None:
    tok = sign(claims(NOW))
    assert principal_from_authorization([f"bearer {tok}"], now=NOW, config=verifier).tenant_id == TENANT_A
    for values in ([tok], [f"Bearer {tok}", "garbage"]):
        with pytest.raises(AuthenticationError):
            principal_from_authorization(values, now=NOW, config=verifier)
