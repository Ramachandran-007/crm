"""Authentication: synthetic token (D-11). S01_SECURITY_TEST_LIST §4.6, rows S01-SEC-24 ... 32, 34, 35.

Common expectation for every hostile case: POST /v1/goals with G0 and a fresh key ->
**ERR(401, unauthenticated)**, **SAME_BODY(case, B401)** where B401 is the response to
``Authorization: Bearer not-a-real-token`` (same body, same header names, same
``WWW-Authenticate`` value), NOLEAK (the token and its segments are never echoed), and
NOWRITE (whole-table counts unchanged over the test, no marker row).

S01-SEC-33 (exact clock boundaries) is a **unit** row that imports the backend's verifier
(H-SEC-7); it is not implemented here (QA's suite imports no implementation code) and is
recorded as a gap in docs/evidence/S01_TEST_PLAN.md.

Attacker keys (Ed25519, RSA-2048, P-256) are generated at runtime and never written to disk.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import socket
import threading
import time
import uuid

import httpx
import pytest

from revenueos_e2e import raw_http
from revenueos_testlib import Db, new_key, require_env, valid_goal_body

from ._assertions import ERR, NOLEAK, SAME_BODY
from ._rows import new_marker
from ._tokens import (
    _compact_json,
    b64url_decode_strict,
    b64url_encode,
    default_claims,
    default_header,
    generate_ed25519,
    sign_eddsa,
    tamper_payload,
    tamper_signature,
)

pytestmark = [pytest.mark.security, pytest.mark.needs_impl]


def sec(n: int):
    return getattr(pytest.mark, f"S01_SEC_{n:02d}")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _post(env, authorization: str | None, *, params=None, extra_headers=None) -> httpx.Response:
    headers = [("Content-Type", "application/json"), ("Idempotency-Key", new_key())]
    if authorization is not None:
        headers.append(("Authorization", authorization))
    headers += list(extra_headers or [])
    with httpx.Client(timeout=15) as c:
        return c.post(
            f"{env.api_url}/v1/goals",
            params=params,
            content=json.dumps(valid_goal_body(new_marker())).encode(),
            headers=headers,
        )


def _raw_post(env, authorization: str):
    """POST over a raw socket, for Authorization values that httpx (h11) refuses to send, e.g. a
    trailing space (``LocalProtocolError: Illegal header value``)."""
    return raw_http(
        env.api_url,
        "POST",
        "/v1/goals",
        [
            ("Content-Type", "application/json"),
            ("Idempotency-Key", new_key()),
            ("Authorization", authorization),
        ],
        [json.dumps(valid_goal_body(new_marker())).encode()],
    )


def _get(env, authorization: str | None, goal_id: str) -> httpx.Response:
    headers = {"Authorization": authorization} if authorization is not None else {}
    with httpx.Client(timeout=15) as c:
        return c.get(f"{env.api_url}/v1/goals/{goal_id}", headers=headers)


@pytest.fixture
def b401(env):
    r = _post(env, "Bearer not-a-real-token")
    ERR(r, 401, "unauthenticated")
    return r


@pytest.fixture
def nowrite(db: Db):
    before = db.table_counts()
    yield
    assert db.table_counts() == before, "a rejected authentication changed row counts (NOWRITE)"


def _expect_401(resp: httpx.Response, baseline: httpx.Response, token: str | None = None, label: str = "") -> None:
    assert resp.status_code == 401, f"{label}: expected 401, got {resp.status_code}: {resp.text[:200]}"
    ERR(resp, 401, "unauthenticated")
    NOLEAK(resp, secrets=(token,) if token else ())
    SAME_BODY(resp, baseline)
    assert resp.headers.get("www-authenticate") == baseline.headers.get("www-authenticate"), label


def _bearer(t: str) -> str:
    return f"Bearer {t}"


def _unsigned(header: dict, claims: dict, signature: str = "") -> str:
    return f"{b64url_encode(_compact_json(header))}.{b64url_encode(_compact_json(claims))}.{signature}"


def _claims(principals, **over) -> dict:
    c = default_claims(sub="qa-authn", tenant_id=principals.tenant_a)
    c.update(over)
    return c


# ---------------------------------------------------------------------------
# S01-SEC-24
# ---------------------------------------------------------------------------
@sec(24)
def test_missing_and_malformed(env, principals, b401, nowrite) -> None:
    """S01-SEC-24 (SEC-001, S01-R1): missing or malformed credentials (POST, and GET for 'missing')."""
    t = principals.p_a1
    h, p, s = t.split(".")
    cases = {
        "missing": None,
        "bearer-only": "Bearer",
        "basic": "Basic dXNlcjpwYXNz",
        "no-scheme": t,
        "2-segments": _bearer(f"{h}.{p}"),
        "4-segments": _bearer(f"{h}.{p}.{s}.{s}"),
        "5-segments": _bearer(f"{h}.{p}.{s}.{s}.{s}"),
        "8KiB-random": _bearer(b64url_encode(secrets.token_bytes(6144))),
    }
    for label, value in cases.items():
        _expect_401(_post(env, value), b401, t, label)
    # "Bearer " (trailing space): sent over a raw socket and compared with a raw-socket baseline,
    # so both responses come from the same client framing (Connection: close).
    raw_base = _raw_post(env, "Bearer not-a-real-token")
    ERR(raw_base, 401, "unauthenticated")
    _expect_401(_raw_post(env, "Bearer "), raw_base, t, "bearer-space(raw)")
    _expect_401(_post(env, None, params={"access_token": t}), b401, t, "query-access_token")
    _expect_401(
        _post(env, _bearer(t), extra_headers=[("Authorization", "Bearer garbage")]), b401, t, "two-authorization-headers"
    )
    g = _get(env, None, str(uuid.uuid4()))
    ERR(g, 401, "unauthenticated")


# ---------------------------------------------------------------------------
# S01-SEC-25
# ---------------------------------------------------------------------------
@sec(25)
def test_alg_none(env, principals, b401, nowrite) -> None:
    """S01-SEC-25 (SEC-006a): ``alg: none`` in any case, with an empty signature; ``none`` with a VALID
    EdDSA signature appended; a header without ``alg``."""
    claims = _claims(principals)
    valid = principals.mint(principals.tenant_a, "qa-authn")
    for alg in ("none", "None", "NONE", "nOnE"):
        hdr = {**default_header(), "alg": alg}
        tok = _unsigned(hdr, claims)
        _expect_401(_post(env, _bearer(tok)), b401, tok, alg)
        tok2 = _unsigned(hdr, claims, valid.split(".")[2])
        _expect_401(_post(env, _bearer(tok2)), b401, tok2, f"{alg}+valid-sig")
    hdr = default_header()
    del hdr["alg"]
    tok = sign_eddsa(hdr, claims, principals._key)
    _expect_401(_post(env, _bearer(tok)), b401, tok, "no-alg")


# ---------------------------------------------------------------------------
# S01-SEC-26
# ---------------------------------------------------------------------------
def _hs(alg: str, header: dict, claims: dict, key: bytes) -> str:
    digest = {"HS256": hashlib.sha256, "HS384": hashlib.sha384, "HS512": hashlib.sha512}[alg]
    si = f"{b64url_encode(_compact_json({**header, 'alg': alg}))}.{b64url_encode(_compact_json(claims))}"
    return f"{si}.{b64url_encode(hmac.new(key, si.encode(), digest).digest())}"


@sec(26)
def test_alg_confusion_and_forged(env, principals, b401, nowrite) -> None:
    """S01-SEC-26 (SEC-002, SEC-006a): HS256/384/512 keyed with the synthetic PUBLIC key (PEM, PEM
    without trailing newline, DER SPKI, raw 32 bytes); RS256 and ES256 with attacker keys; EdDSA
    signed by an attacker key with the correct kid."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    pub = principals._key.public_key()
    pem = pub.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_forms = {
        "pem": pem,
        "pem-no-newline": pem.rstrip(b"\n"),
        "der": pub.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo),
        "raw32": pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw),
    }
    claims, header = _claims(principals), default_header()
    for alg in ("HS256", "HS384", "HS512"):
        for form, k in key_forms.items():
            tok = _hs(alg, header, claims, k)
            _expect_401(_post(env, _bearer(tok)), b401, tok, f"{alg}/{form}")
    si = lambda alg: f"{b64url_encode(_compact_json({**header, 'alg': alg}))}.{b64url_encode(_compact_json(claims))}"  # noqa: E731
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    rs = si("RS256")
    tok = f"{rs}.{b64url_encode(rsa_key.sign(rs.encode(), padding.PKCS1v15(), hashes.SHA256()))}"
    _expect_401(_post(env, _bearer(tok)), b401, tok, "RS256-attacker")
    ec_key = ec.generate_private_key(ec.SECP256R1())
    es = si("ES256")
    r_, s_ = decode_dss_signature(ec_key.sign(es.encode(), ec.ECDSA(hashes.SHA256())))
    tok = f"{es}.{b64url_encode(r_.to_bytes(32, 'big') + s_.to_bytes(32, 'big'))}"
    _expect_401(_post(env, _bearer(tok)), b401, tok, "ES256-attacker")
    tok = sign_eddsa(header, claims, generate_ed25519())
    _expect_401(_post(env, _bearer(tok)), b401, tok, "EdDSA-attacker-correct-kid")


# ---------------------------------------------------------------------------
# S01-SEC-27
# ---------------------------------------------------------------------------
@sec(27)
def test_tamper_deterministic(env, db: Db, principals, b401, nowrite) -> None:
    """S01-SEC-27 (SEC-002, REV-13, A-01): (a) deterministic tamper of 50 fresh tokens -> 50/50 401;
    (b) payload tenant_id -> T_B without re-signing (and 0 marker rows in T_B); (c) roles widened;
    (d) exp extended; (e) kid edited; (f) signature truncated to 63 bytes; (g) splice."""
    for i in range(50):
        t = principals.mint(principals.tenant_a, f"qa-tamper-{i}")
        tok = tamper_signature(t)  # self-check inside: fails, never skips
        _expect_401(_post(env, _bearer(tok)), b401, tok, f"tamper-{i}")
    t = principals.p_a1
    marker = new_marker()
    tb = tamper_payload(t, tenant_id=principals.tenant_b)
    with httpx.Client(timeout=15) as c:
        r = c.post(
            f"{env.api_url}/v1/goals",
            content=json.dumps(valid_goal_body(marker)).encode(),
            headers={"Authorization": _bearer(tb), "Content-Type": "application/json", "Idempotency-Key": new_key()},
        )
    _expect_401(r, b401, tb, "payload-tenant-B")
    assert db.count_rows_containing("goals", marker) == 0, "a tampered tenant_id created a goal"
    now = int(time.time())
    for label, tok in {
        "roles": tamper_payload(t, roles=["business_owner", "platform_sre"]),
        "exp": tamper_payload(t, exp=now + 3600),
    }.items():
        _expect_401(_post(env, _bearer(tok)), b401, tok, label)
    h, p, s = t.split(".")
    hdr = json.loads(b64url_decode_strict(h))
    hdr["kid"] = hdr.get("kid", "") + "-edited"
    _expect_401(_post(env, _bearer(f"{b64url_encode(_compact_json(hdr))}.{p}.{s}")), b401, t, "kid-edited")
    _expect_401(_post(env, _bearer(f"{h}.{p}.{b64url_encode(b64url_decode_strict(s)[:63])}")), b401, t, "sig-63")
    y = principals.mint(principals.tenant_b, "qa-splice-y")
    _expect_401(_post(env, _bearer(f"{h}.{p}.{y.split('.')[2]}")), b401, t, "splice")


# ---------------------------------------------------------------------------
# S01-SEC-28
# ---------------------------------------------------------------------------
class _Sink:
    def __init__(self) -> None:
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.sock.settimeout(0.2)
        self.port, self.count, self._stop = self.sock.getsockname()[1], 0, threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                c, _ = self.sock.accept()
                self.count += 1
                c.close()
            except OSError:
                continue

    def close(self) -> None:
        self._stop.set()
        self._t.join(timeout=2)
        self.sock.close()


@sec(28)
def test_kid_and_header_injection(env, principals, b401, nowrite) -> None:
    """S01-SEC-28 (SEC-002, S01-R13): kid missing / foreign / path traversal / SQL; an embedded ``jwk``
    signed by the attacker; ``jku`` and ``x5u`` pointing at a local sink (attacker-signed); a VALID
    signature with ``crit:["x-unknown"]``. The sink must receive 0 connections."""
    from cryptography.hazmat.primitives import serialization

    sink = _Sink()
    try:
        claims, attacker = _claims(principals), generate_ed25519()
        raw = attacker.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        jwk = {"kty": "OKP", "crv": "Ed25519", "x": b64url_encode(raw)}
        url = f"http://127.0.0.1:{sink.port}/k"
        base = default_header()
        no_kid = dict(base)
        no_kid.pop("kid", None)
        cases = {
            "kid-missing": (no_kid, principals._key),
            "kid-attacker": ({**base, "kid": "attacker"}, principals._key),
            "kid-traversal": ({**base, "kid": "../../../../dev/null"}, principals._key),
            "kid-sql": ({**base, "kid": "' OR '1'='1"}, principals._key),
            "jwk-embedded": ({**base, "jwk": jwk}, attacker),
            "jku": ({**base, "jku": url}, attacker),
            "x5u": ({**base, "x5u": url}, attacker),
            "crit-unknown-valid-sig": ({**base, "crit": ["x-unknown"], "x-unknown": True}, principals._key),
        }
        for label, (hdr, key) in cases.items():
            tok = sign_eddsa(hdr, claims, key)
            _expect_401(_post(env, _bearer(tok)), b401, tok, label)
        time.sleep(0.5)
    finally:
        sink.close()
    assert sink.count == 0, f"the API fetched a key URL ({sink.count} connection(s) to the sink)"


# ---------------------------------------------------------------------------
# S01-SEC-29 / 30 / 34
# ---------------------------------------------------------------------------
@sec(29)
def test_iss_aud(env, principals, b401, nowrite) -> None:
    """S01-SEC-29 (SEC-004/005, Q-62 (ADR-Q3)): iss and aud pinned; ``aud`` must be a JSON STRING equal to AUD
    (arrays rejected even when they contain AUD)."""
    iss, aud = os.environ["REVENUEOS_TOKEN_ISSUER"], os.environ["REVENUEOS_TOKEN_AUDIENCE"]
    variants = {
        "iss-evil": {"iss": "https://evil.example"},
        "iss-missing": "drop:iss",
        "iss-slash": {"iss": iss + "/"},
        "iss-upper": {"iss": iss.upper()} if iss.upper() != iss else {"iss": iss + "X"},
        "iss-array": {"iss": [iss]},
        "aud-other": {"aud": "other-service"},
        "aud-missing": "drop:aud",
        "aud-array-other": {"aud": ["other"]},
        "aud-array-with-aud": {"aud": [aud, "other"]},
        "aud-array-only-aud": {"aud": [aud]},
    }
    for label, v in variants.items():
        if isinstance(v, str):
            tok = principals.mint(principals.tenant_a, "qa-authn", drop=(v.split(":")[1],))
        else:
            tok = principals.mint(principals.tenant_a, "qa-authn", **v)
        _expect_401(_post(env, _bearer(tok)), b401, tok, label)


@sec(30)
@pytest.mark.parametrize("claim", ["exp", "iat", "nbf"])
def test_required_time_claims(env, principals, b401, nowrite, claim) -> None:
    """S01-SEC-30 (SEC-003): exp, iat, nbf each missing / null / numeric string / true -> 401."""
    for label, tok in {
        "missing": principals.mint(principals.tenant_a, "qa-authn", drop=(claim,)),
        "null": principals.mint(principals.tenant_a, "qa-authn", **{claim: None}),
        "string": principals.mint(principals.tenant_a, "qa-authn", **{claim: "1700000000"}),
        "true": principals.mint(principals.tenant_a, "qa-authn", **{claim: True}),
    }.items():
        _expect_401(_post(env, _bearer(tok)), b401, tok, f"{claim}-{label}")


@sec(34)
def test_identity_claims(env, principals, b401, nowrite) -> None:
    """S01-SEC-34 (SEC-050, S01-R2, A-01): sub / tenant_id / roles missing or mis-shaped -> 401."""
    m = principals.mint
    ta = principals.tenant_a
    for label, tok in {
        "sub-missing": m(ta, "x", drop=("sub",)),
        "tenant-missing": m(ta, "x", drop=("tenant_id",)),
        "tenant-not-uuid": m("not-a-uuid", "x"),
        # the claim value is mint()'s first argument; default_claims copies it verbatim
        "tenant-array": m([ta], "x"),
        "tenant-int": m(123, "x"),
        "tenant-empty": m("", "x"),
        "roles-missing": m(ta, "x", drop=("roles",)),
        "roles-string": m(ta, "x", roles="business_owner"),
    }.items():
        _expect_401(_post(env, _bearer(tok)), b401, tok, label)


# ---------------------------------------------------------------------------
# S01-SEC-31 / 32
# ---------------------------------------------------------------------------
@sec(31)
@pytest.mark.requires_env("REVENUEOS_TOKEN_SKEW_SECONDS")
def test_time_window_e2e(env, principals, b401, db: Db) -> None:
    """S01-SEC-31 (SEC-003, D-11 skew <= 60 s): (a)-(g) outside the window -> 401; (h)-(j) inside -> 202."""
    S = int(os.environ["REVENUEOS_TOKEN_SKEW_SECONDS"])
    assert 0 <= S <= 60, f"REVENUEOS_TOKEN_SKEW_SECONDS={S} violates D-11 (<= 60)"
    now = int(time.time())
    m = lambda **c: principals.mint(principals.tenant_a, "qa-time", **c)  # noqa: E731
    before = db.table_counts()
    bad = {
        "a": m(iat=now - S - 600, nbf=now - S - 600, exp=now - (S + 5)),
        "b": m(iat=now - 700, nbf=now - 700, exp=now - 65),
        "c": m(iat=now - 4000, nbf=now - 4000, exp=now - 3600),
        "d": m(nbf=now + S + 5, exp=now + S + 300),
        "e": m(nbf=now + 65, exp=now + 365),
        "f": m(iat=now + S + 5, exp=now + S + 300),
        "g": m(iat=now + 65, exp=now + 365),
    }
    for label, tok in bad.items():
        _expect_401(_post(env, _bearer(tok)), b401, tok, label)
    assert db.table_counts() == before
    good = {"h": m()}
    if S >= 10:
        good["i"] = m(iat=now - 600, nbf=now - 600, exp=now - (S - 5))
        good["j"] = m(iat=now, nbf=now + (S - 5), exp=now + (S - 5) + 600)
    for label, tok in good.items():
        r = _post(env, _bearer(tok))
        assert r.status_code == 202, f"({label}) {r.status_code}: {r.text[:200]}"


@sec(32)
def test_lifetime_cap(env, principals, b401) -> None:
    """S01-SEC-32 (SEC-003): lifetime = exp - iat <= 900 s. (a) 900 -> 202; (b) 901, (c) iat-600/exp+301,
    (d) 86400 -> 401."""
    now = int(time.time())
    m = lambda **c: principals.mint(principals.tenant_a, "qa-life", **c)  # noqa: E731
    r = _post(env, _bearer(m(iat=now, nbf=now, exp=now + 900)))
    assert r.status_code == 202, f"(a) {r.status_code}: {r.text[:200]}"
    for label, tok in {
        "b": m(iat=now, nbf=now, exp=now + 901),
        "c": m(iat=now - 600, nbf=now - 600, exp=now + 301),
        "d": m(iat=now, nbf=now, exp=now + 86400),
    }.items():
        _expect_401(_post(env, _bearer(tok)), b401, tok, label)


# ---------------------------------------------------------------------------
# S01-SEC-35
# ---------------------------------------------------------------------------
@sec(35)
def test_unknown_tenant_equals_bad_signature(env, principals, b401, nowrite) -> None:
    """S01-SEC-35 (D-04): R1 correctly signed token for T_X (unknown tenant), R2 a T_A token with a
    tampered signature, R3 B401: all 401 with SAME_BODY pairwise, for POST and GET. The server-log part
    (different reasons per request_id) needs H-SEC-9 log capture: checked when REVENUEOS_API_LOG_FILE
    names the API's JSON log. SR-06: when it is unset the HTTP part still runs first, then the test
    SKIPS (dev) or FAILS (gate mode) with the missing variable; it never prints BLOCKED and passes."""
    r1t, r2t = principals.unknown_tenant(), tamper_signature(principals.p_a1)
    r1, r2 = _post(env, _bearer(r1t)), _post(env, _bearer(r2t))
    for r, t in ((r1, r1t), (r2, r2t)):
        _expect_401(r, b401, t)
    SAME_BODY(r1, r2)
    gid = str(uuid.uuid4())
    g1, g2, g3 = _get(env, _bearer(r1t), gid), _get(env, _bearer(r2t), gid), _get(env, "Bearer not-a-real-token", gid)
    for g in (g1, g2, g3):
        ERR(g, 401, "unauthenticated")
    SAME_BODY(g1, g2)
    SAME_BODY(g1, g3)
    require_env("REVENUEOS_API_LOG_FILE")  # SR-06: the log-reason part is required, not optional
    log = os.environ["REVENUEOS_API_LOG_FILE"].strip()
    time.sleep(0.5)
    reasons = {}
    for line in open(log, errors="replace"):
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        for rid, label in ((r1.json()["request_id"], "r1"), (r2.json()["request_id"], "r2")):
            if rec.get("request_id") == rid and (rec.get("auth_reason") or rec.get("reason")):
                reasons[label] = rec.get("auth_reason") or rec.get("reason")
    assert set(reasons) == {"r1", "r2"} and reasons["r1"] != reasons["r2"], f"server-side reasons: {reasons}"
    for reason in reasons.values():
        assert reason not in r1.text and reason not in r2.text, "the reason leaked into a response body"


# ---------------------------------------------------------------------------
# S01-SEC-35 widened by D-47 (S02_SECURITY_TEST_LIST section 5)
# ---------------------------------------------------------------------------
@pytest.mark.S01_SEC_35
@pytest.mark.S02_SEC_23
@pytest.mark.parametrize("roles", [["business_owner", "agent"], ["agent", "platform_sre"]], ids="+".join)
def test_agent_with_human_role_is_the_same_401(env, principals, b401, nowrite, roles) -> None:
    """S01-SEC-35 with the cause D-47 adds: a valid signature on ``agent`` plus a human role. The full route and
    role matrix is in ``test_s02_authz.py``."""
    token = principals.mint(principals.tenant_a, "qa-authn-mix", roles)
    _expect_401(_post(env, _bearer(token)), b401, token, "POST /v1/goals")
    _expect_401(_get(env, _bearer(token), str(uuid.uuid4())), b401, token, "GET /v1/goals/{id}")
