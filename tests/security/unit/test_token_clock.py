"""S01-SEC-33 (SEC-003, D-11): exact token time boundaries with an injected clock (unit, QA-owned).

Black-box at the function boundary H-SEC-7: ``revenueos_api.tokens.verify_synthetic_token(token, *,
now, config)``. QA builds its own verifier config with a FRESH Ed25519 key (never the committed
synthetic key) and ``example-*`` identifiers, and signs tokens with QA's own signer
(``security._tokens.sign_eddsa``). The backend's own token tests do not count for this row (Q-93 (QA Q14)).

Rules (D-11): with skew S (0 <= S <= MAX_SKEW_SECONDS), reject if now > exp + S, now < nbf - S,
iat > now + S, or exp - iat > MAX_LIFETIME_SECONDS (900).
"""

from __future__ import annotations

import os
import uuid

import pytest

if os.environ.get("REVENUEOS_REQUIRE_IMPLEMENTATION") == "1":
    import revenueos_api.tokens as tokens  # hard failure in gate mode
else:
    tokens = pytest.importorskip("revenueos_api.tokens", reason="S01 implementation not available: revenueos_api not installed")

from .._tokens import sign_eddsa

pytestmark = [pytest.mark.security, pytest.mark.S01_SEC_33]

T = 1_800_000_000  # fixed instant; the clock is injected, never read
ISS, AUD, KID = "example-issuer-clock", "example-audience-clock", "example-kid-clock"


@pytest.fixture(scope="module")
def signer(tmp_path_factory):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from revenueos_api.keys import load_verification_key

    priv = Ed25519PrivateKey.generate()
    pem = priv.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    path = tmp_path_factory.mktemp("clock") / "fresh_public.pem"
    path.write_bytes(pem)
    return priv, load_verification_key(path)


def _config(signer, skew: int, max_lifetime: int | None = None):
    _, vkey = signer
    return tokens.TokenVerifierConfig(
        key=vkey, issuer=ISS, audience=AUD, kid=KID, skew_seconds=skew,
        max_lifetime_seconds=tokens.MAX_LIFETIME_SECONDS if max_lifetime is None else max_lifetime,
    )


def _token(signer, *, iat: int, nbf: int, exp: int) -> str:
    priv, _ = signer
    claims = {
        "iss": ISS, "aud": AUD, "sub": "qa-clock", "tenant_id": str(uuid.uuid4()), "roles": ["business_owner"],
        "iat": iat, "nbf": nbf, "exp": exp, "jti": str(uuid.uuid4()),
    }
    return sign_eddsa({"alg": "EdDSA", "typ": "JWT", "kid": KID}, claims, priv)


def _ok(signer, skew: int, token: str, now: int) -> bool:
    try:
        tokens.verify_synthetic_token(token, now=now, config=_config(signer, skew))
        return True
    except tokens.AuthenticationError:
        return False


def test_constants() -> None:
    """MAX_SKEW_SECONDS <= 60 and MAX_LIFETIME_SECONDS == 900 (D-11)."""
    assert type(tokens.MAX_SKEW_SECONDS) is int and 0 <= tokens.MAX_SKEW_SECONDS <= 60
    assert tokens.MAX_LIFETIME_SECONDS == 900


def test_config_refuses_out_of_range(signer) -> None:
    """A skew above the maximum, or a lifetime above 900, cannot be configured."""
    with pytest.raises(ValueError):
        _config(signer, tokens.MAX_SKEW_SECONDS + 1)
    with pytest.raises(ValueError):
        _config(signer, 0, tokens.MAX_LIFETIME_SECONDS + 1)


@pytest.mark.parametrize("skew", [0, 1, 30, 60])
def test_exp_boundary(signer, skew: int) -> None:
    """exp = t: accepted at t + S, rejected at t + S + 1."""
    if skew > tokens.MAX_SKEW_SECONDS:
        pytest.fail(f"skew {skew} exceeds MAX_SKEW_SECONDS={tokens.MAX_SKEW_SECONDS}")
    tok = _token(signer, iat=T - 600, nbf=T - 600, exp=T)
    assert _ok(signer, skew, tok, T + skew)
    assert not _ok(signer, skew, tok, T + skew + 1)


@pytest.mark.parametrize("skew", [0, 1, 30, 60])
def test_nbf_boundary(signer, skew: int) -> None:
    """nbf = t: accepted at t - S, rejected at t - S - 1."""
    tok = _token(signer, iat=T - 10 - 2 * skew, nbf=T, exp=T + 600)
    assert _ok(signer, skew, tok, T - skew)
    assert not _ok(signer, skew, tok, T - skew - 1)


@pytest.mark.parametrize("skew", [0, 30, 60])
def test_iat_in_future_boundary(signer, skew: int) -> None:
    """iat = now + S accepted; iat = now + S + 1 rejected (issued in the future)."""
    now = T
    ok = _token(signer, iat=now + skew, nbf=now - 600, exp=now + skew + 600)
    bad = _token(signer, iat=now + skew + 1, nbf=now - 600, exp=now + skew + 601)
    assert _ok(signer, skew, ok, now)
    assert not _ok(signer, skew, bad, now)


@pytest.mark.parametrize("skew", [0, 30])
def test_lifetime_boundary(signer, skew: int) -> None:
    """exp - iat = 900 accepted; 901 rejected, whatever the skew."""
    assert _ok(signer, skew, _token(signer, iat=T, nbf=T, exp=T + 900), T)
    assert not _ok(signer, skew, _token(signer, iat=T, nbf=T, exp=T + 901), T)


def test_clock_must_be_int_seconds(signer) -> None:
    tok = _token(signer, iat=T, nbf=T, exp=T + 60)
    with pytest.raises(TypeError):
        tokens.verify_synthetic_token(tok, now=float(T), config=_config(signer, 0))
