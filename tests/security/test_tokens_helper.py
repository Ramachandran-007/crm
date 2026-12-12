"""Self-tests of the QA token helper (S01_SECURITY_TEST_LIST §3.4, REV-13 fix).

Pure helper checks: no API, no DB, no implementation import. They prove that
``tamper_signature`` is deterministic and always yields a signature that no
longer verifies, which the S00 ``_tamper`` (flip the last base64url character)
did not (about 25% of tokens were left byte-identical).
"""

from __future__ import annotations

import base64
import json
import uuid

import pytest

from security._tokens import (
    TAMPER_BYTE_INDEX,
    TamperSelfCheckError,
    b64url_decode_strict,
    b64url_encode,
    default_claims,
    default_header,
    generate_ed25519,
    sign_eddsa,
    tamper_payload,
    tamper_signature,
    verify_eddsa,
)

pytestmark = [pytest.mark.security]


def _token(key) -> str:
    claims = default_claims(sub=f"p-{uuid.uuid4().hex[:8]}", tenant_id=str(uuid.uuid4()))
    return sign_eddsa(default_header("kid-selftest"), claims, key)


def test_tamper_signature_50_of_50_invalidate() -> None:
    key = generate_ed25519()
    pub = key.public_key()
    for _ in range(50):
        tok = _token(key)
        assert verify_eddsa(tok, pub), "control: freshly minted token must verify"
        bad = tamper_signature(tok)
        assert bad != tok
        old_sig = b64url_decode_strict(tok.split(".")[2])
        new_sig = b64url_decode_strict(bad.split(".")[2])
        diff = [i for i in range(64) if old_sig[i] != new_sig[i]]
        assert diff == [TAMPER_BYTE_INDEX], diff
        assert bad.split(".")[:2] == tok.split(".")[:2], "header/payload must be untouched"
        assert not verify_eddsa(bad, pub), "tampered token still verifies"


def test_tamper_signature_is_deterministic() -> None:
    tok = _token(generate_ed25519())
    assert tamper_signature(tok) == tamper_signature(tok)


def test_old_last_char_tamper_was_not_reliable() -> None:
    """Documents REV-13: changing only the last char can decode to identical bytes."""
    sig = bytes(range(64))
    seg = b64url_encode(sig)
    lenient = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))  # noqa: E731
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    collisions = [c for c in alphabet if c != seg[-1] and lenient(seg[:-1] + c) == lenient(seg)]
    assert len(collisions) == 15, collisions  # 4 of 6 bits in the last char are padding
    assert collisions, "expected the lenient decoder to collapse some last-character variants"
    for c in collisions:
        with pytest.raises(ValueError):
            b64url_decode_strict(seg[:-1] + c)  # the strict decoder rejects them


@pytest.mark.parametrize(
    "token",
    ["a.b", "a.b.c.d", "e30.e30.", "e30.e30." + b64url_encode(b"\x00" * 63), "e30.e30.!!!!"],
    ids=["2-segments", "4-segments", "empty-sig", "63-byte-sig", "not-base64"],
)
def test_tamper_signature_refuses_bad_input(token: str) -> None:
    with pytest.raises((TamperSelfCheckError, ValueError)):
        tamper_signature(token)


def test_tamper_payload_keeps_signature_and_breaks_verification() -> None:
    key = generate_ed25519()
    tok = _token(key)
    other_tenant = str(uuid.uuid4())
    bad = tamper_payload(tok, tenant_id=other_tenant)
    h, p, s = bad.split(".")
    assert (h, s) == (tok.split(".")[0], tok.split(".")[2])
    assert json.loads(b64url_decode_strict(p))["tenant_id"] == other_tenant
    assert not verify_eddsa(bad, key.public_key())
