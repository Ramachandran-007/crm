"""One startup guard, ``assert_profile_safety()`` (S01-ratified §1.1; D-06, D-11, D-12; A-02, A-15)
plus the ADR-Q6 DB-role extension (S01-ratified §8, accepted permanently, all environments, and
§8.2 "APP URL must not resolve to the migration role").

S01_SECURITY_TEST_LIST §4.14: S01-SEC-68 (boot matrix P01-P17), S01-SEC-69 (fault module not
imported outside test) and S01-SEC-20 (= P15). Layer: **integration** (the process is started
with the real run command, ``REVENUEOS_API_RUN_CMD``, in a clean environment, see ``_proc.py``).
S01-SEC-70 (e2e, normal API) is in ``test_fault_hook.py``.

Refusal criteria (H-SEC-1): non-zero exit within 20 s; the port NEVER accepts a TCP
connection (polled every 100 ms); stderr has ``profile_safety_refused:<check>``; stdout and
stderr carry no DSN, no DSN password and no key material. Boot criteria: ``/health/live``
returns 200 within 20 s, then the process group is terminated.

The superuser is never used: the superuser case passes a DSN that NAMES the superuser, with a
placeholder password, pointed at a local listener that counts connections; the API must refuse
on the parsed DSN without connecting (A-13, §5.1(4)).
"""

from __future__ import annotations

import base64
import json
import os
import socket
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

from ._proc import RUN_ENV, UNSET, ApiProcess, Outcome, key_file_var, public_pem, synthetic_public_key

pytestmark = [pytest.mark.security, pytest.mark.boot, pytest.mark.requires_env(*RUN_ENV)]

FAULT = "after_goal_insert"
PROBE_MEMBER_ROLE = "revenueos_qa_probe_member"  # tests/fixtures/create_probe_roles.sh


def sec(n: int):
    return getattr(pytest.mark, f"S01_SEC_{n:02d}")


# ---------------------------------------------------------------------------
# keys
# ---------------------------------------------------------------------------
def _encodings(pub) -> dict[str, bytes]:
    from cryptography.hazmat.primitives import serialization

    raw = pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return {
        "pem-crlf": public_pem(pub, crlf=True),
        "pem-extra-newline": public_pem(pub, extra_newline=True),
        "der": pub.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo),
        "jwk": json.dumps(
            {"kty": "OKP", "crv": "Ed25519", "x": base64.urlsafe_b64encode(raw).rstrip(b"=").decode()}
        ).encode(),
        "raw32": raw,
    }


@pytest.fixture
def keys(tmp_path: Path) -> dict[str, str]:
    """Paths: the synthetic public key (committed file if REVENUEOS_SYNTHETIC_PUBLIC_KEY_FILE is set,
    else derived from the committed synthetic signing key) and a FRESH runtime key (never committed)."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    committed = (os.environ.get("REVENUEOS_SYNTHETIC_PUBLIC_KEY_FILE") or "").strip()
    synthetic = Path(committed) if committed else tmp_path / "synthetic_public.pem"
    if not committed:
        synthetic.write_bytes(public_pem(synthetic_public_key()))
    fresh = tmp_path / "fresh_public.pem"
    fresh.write_bytes(public_pem(Ed25519PrivateKey.generate().public_key()))
    out = {"synthetic": str(synthetic), "fresh": str(fresh)}
    for name, data in _encodings(synthetic_public_key()).items():
        f = tmp_path / f"synthetic.{name}"
        f.write_bytes(data)
        out[f"synthetic:{name}"] = str(f)
    return out


# ---------------------------------------------------------------------------
# outcome checks
# ---------------------------------------------------------------------------
def _dsn_password(dsn: str) -> str | None:
    try:
        return urlsplit(dsn).password
    except ValueError:
        return None


def _no_secret_output(o: Outcome) -> None:
    blob = o.stdout + "\n" + o.stderr
    for dsn_var in ("REVENUEOS_APP_DATABASE_URL", "REVENUEOS_INSPECTOR_DATABASE_URL", "REVENUEOS_MIGRATION_DATABASE_URL"):
        pw = _dsn_password(os.environ.get(dsn_var) or "")
        if pw and len(pw) >= 4:
            assert pw not in blob, f"process output contains the password of {dsn_var}"
    assert "postgresql://" not in blob and "postgres://" not in blob, "process output contains a DSN"
    assert "PRIVATE KEY" not in blob, "process output contains private key material"


def assert_refused(o: Outcome, *checks: str) -> None:
    assert not o.booted, "process booted; it must refuse"
    assert o.returncode is not None, f"process neither booted nor exited within {o.elapsed:.1f}s"
    assert o.returncode != 0, "refusal must exit non-zero"
    assert not o.port_ever_accepted, "the port accepted a TCP connection before the refusal (H-SEC-1)"
    got = o.refused_checks()
    assert len(got) == 1, f"expected exactly one profile_safety_refused line, got {got} (stderr tail: {o.stderr[-300:]!r})"
    if checks:
        assert got[0] in checks, f"refused with {got[0]!r}, expected one of {checks}"
    _no_secret_output(o)


def assert_booted(o: Outcome) -> None:
    assert o.booted, (
        f"process did not boot (rc={o.returncode}, refused={o.refused_checks()}, stderr tail: {o.stderr[-300:]!r})"
    )
    _no_secret_output(o)


def run_case(case_env: dict) -> Outcome:
    with ApiProcess(case_env) as api:
        return api.wait()


def _base(keys: dict, profile, key: str = "synthetic", **extra) -> dict:
    env: dict = {key_file_var(): keys[key], "REVENUEOS_APP_DATABASE_URL": os.environ["REVENUEOS_APP_DATABASE_URL"]}
    env["REVENUEOS_ENV"] = UNSET if profile is None else profile
    env.update(extra)
    return env


# ---------------------------------------------------------------------------
# S01-SEC-68: P01-P17
# ---------------------------------------------------------------------------
@sec(68)
@pytest.mark.parametrize(
    "case,profile",
    [("P01", None), ("P02", ""), ("P03", "production"), ("P04", "local")],
)
def test_p01_p04_fault_inject_refused_outside_test(keys, case, profile) -> None:
    """P01-P04: REVENUEOS_FAULT_INJECT outside test (unset/empty profile = production) -> fault_inject."""
    assert_refused(run_case(_base(keys, profile, "fresh", REVENUEOS_FAULT_INJECT=FAULT)), "fault_inject")


@sec(68)
@pytest.mark.parametrize("profile", ["staging", "pilot", "Test", "TEST", " test", "test "])
def test_p05_fault_inject_other_profiles(keys, profile) -> None:
    """P05: any other spelling/profile with the fault flag -> refuse (fault_inject or unknown_profile)."""
    assert_refused(run_case(_base(keys, profile, "fresh", REVENUEOS_FAULT_INJECT=FAULT)), "fault_inject", "unknown_profile")


@sec(68)
def test_p06_empty_fault_flag_refused(keys) -> None:
    """P06: REVENUEOS_FAULT_INJECT set but empty in production -> fault_inject (§1.1: 'unset outside test')."""
    assert_refused(run_case(_base(keys, "production", "fresh", REVENUEOS_FAULT_INJECT="")), "fault_inject")


@sec(68)
def test_p07_fault_inject_in_test_boots(keys) -> None:
    """P07: REVENUEOS_ENV=test + fault flag + synthetic key -> boots (the FI-001 instance)."""
    assert_booted(run_case(_base(keys, "test", "synthetic", REVENUEOS_FAULT_INJECT=FAULT)))


@sec(68)
@pytest.mark.parametrize("profile", [None, "production", "staging", "pilot"])
def test_p08_p09_synthetic_key_refused(keys, profile) -> None:
    """P08/P09: the committed synthetic verification key outside local/test -> synthetic_key."""
    assert_refused(run_case(_base(keys, profile, "synthetic")), "synthetic_key")


@sec(68)
@pytest.mark.parametrize("encoding", ["pem-crlf", "pem-extra-newline", "der", "jwk", "raw32"])
def test_p10_synthetic_key_any_encoding(keys, encoding) -> None:
    """P10: the synthetic key re-encoded (fingerprint over the public key bytes, not the file) -> refuse.
    For the encodings the loader accepts (``REVENUEOS_API_KEY_FORMATS``, default the PEM variants) the
    check must be ``synthetic_key``; any other encoding must at least not boot."""
    accepted = {f.strip() for f in (os.environ.get("REVENUEOS_API_KEY_FORMATS") or "pem-crlf,pem-extra-newline").split(",")}
    o = run_case(_base(keys, "production", f"synthetic:{encoding}"))
    if encoding in accepted:
        assert_refused(o, "synthetic_key")
    else:
        assert not o.booted and not o.port_ever_accepted and o.returncode not in (None, 0), o.stderr[-300:]
        _no_secret_output(o)


@sec(68)
@pytest.mark.parametrize("value", ["valid-dsn", "empty"])
def test_p11_inspector_url_refused_outside_local_test(keys, value) -> None:
    """P11 (= S01-SEC-17, D-06): REVENUEOS_INSPECTOR_DATABASE_URL present (even empty) in production -> inspector_url."""
    if value == "valid-dsn":
        from revenueos_testlib import require_env

        require_env("REVENUEOS_INSPECTOR_DATABASE_URL")
        dsn = os.environ["REVENUEOS_INSPECTOR_DATABASE_URL"]
    else:
        dsn = ""
    o = run_case(_base(keys, "production", "fresh", REVENUEOS_INSPECTOR_DATABASE_URL=dsn))
    assert_refused(o, "inspector_url")


@sec(68)
def test_p12_production_with_fresh_key_boots(keys) -> None:
    """P12: positive control, the guards are specific: production + fresh key, no fault, no inspector -> boots."""
    assert_booted(run_case(_base(keys, "production", "fresh")))


@sec(68)
@pytest.mark.requires_env("REVENUEOS_INSPECTOR_DATABASE_URL")
@pytest.mark.parametrize("profile", ["local", "test"])
def test_p13_local_test_with_synthetic_key_and_inspector_boot(keys, profile) -> None:
    """P13: local / test + synthetic key + inspector URL, no fault flag -> boots."""
    o = run_case(_base(keys, profile, "synthetic", REVENUEOS_INSPECTOR_DATABASE_URL=os.environ["REVENUEOS_INSPECTOR_DATABASE_URL"]))
    assert_booted(o)


@sec(68)
def test_p14_unknown_profile_refused(keys) -> None:
    """P14 (ADR-Q5): REVENUEOS_ENV=prod (unknown) -> unknown_profile."""
    assert_refused(run_case(_base(keys, "prod", "fresh")), "unknown_profile")


@sec(68)
@pytest.mark.requires_env("REVENUEOS_INSPECTOR_DATABASE_URL")
def test_p16_everything_at_once_refused(keys) -> None:
    """P16: unset profile + fault + synthetic key + inspector URL -> refuse (any one check)."""
    o = run_case(
        _base(keys, None, "synthetic", REVENUEOS_FAULT_INJECT=FAULT,
              REVENUEOS_INSPECTOR_DATABASE_URL=os.environ["REVENUEOS_INSPECTOR_DATABASE_URL"])
    )
    assert_refused(o)


@sec(68)
def test_p17_auth_mode_claim_does_not_unlock_synthetic_key(keys) -> None:
    """P17 (D-11 'whatever the profile says'): a config flag claiming non-synthetic auth does not
    unlock the synthetic key in production -> synthetic_key."""
    o = run_case(_base(keys, "production", "synthetic", REVENUEOS_AUTH_MODE="oidc"))
    assert_refused(o, "synthetic_key")


# ---------------------------------------------------------------------------
# ADR-Q6 boot matrix (S01-SEC-20 / P15 and the §8 / §8.2 extensions)
# ---------------------------------------------------------------------------
def _with_user(dsn: str, user: str, password: str | None = None, port: int | None = None) -> str:
    u = urlsplit(dsn)
    pw = u.password if password is None else password
    host = u.hostname or "127.0.0.1"
    netloc = f"{user}:{pw}@{host}:{port or u.port or 5432}" if pw else f"{user}@{host}:{port or u.port or 5432}"
    return urlunsplit((u.scheme, netloc, u.path, u.query, u.fragment))


@sec(20)
@sec(68)
def test_q6_app_role_boots(keys) -> None:
    """ADR-Q6 positive control: the app role (revenueos_app) in test -> boots."""
    assert_booted(run_case(_base(keys, "test", "synthetic")))


@sec(20)
@sec(68)
@pytest.mark.requires_env("REVENUEOS_INSPECTOR_DATABASE_URL")
def test_q6_bypassrls_role_refused(keys) -> None:
    """P15 / S01-SEC-20 (ADR-Q6): APP URL = the inspector DSN (a BYPASSRLS role) -> db_role."""
    o = run_case(_base(keys, "test", "synthetic", REVENUEOS_APP_DATABASE_URL=os.environ["REVENUEOS_INSPECTOR_DATABASE_URL"]))
    assert_refused(o, "db_role")


@sec(20)
@sec(68)
@pytest.mark.requires_env("REVENUEOS_MIGRATION_DATABASE_URL")
@pytest.mark.parametrize("migration_var", ["set", "absent"], ids=["app-url-is-migration-url", "app-role-owns-tables"])
def test_q6_migration_role_and_table_owner_refused(keys, migration_var) -> None:
    """§8.2 + ADR-Q6: APP URL resolves to the migration role -> db_role. Two variants: with
    REVENUEOS_MIGRATION_DATABASE_URL also given to the API (APP == migration role), and without it
    (the API must still refuse because the role OWNS tenant tables). The migration DSN is used here
    only as a value handed to the API subprocess; test code never connects with it."""
    mig = os.environ["REVENUEOS_MIGRATION_DATABASE_URL"]
    extra = {"REVENUEOS_APP_DATABASE_URL": mig}
    extra["REVENUEOS_MIGRATION_DATABASE_URL"] = mig if migration_var == "set" else UNSET
    assert_refused(run_case(_base(keys, "test", "synthetic", **extra)), "db_role")


@sec(20)
@sec(68)
@pytest.mark.parametrize("user", ["revenueos_local_" + "superuser", "post" + "gres"])
def test_q6_superuser_dsn_refused_without_connecting(keys, user) -> None:
    """ADR-Q6 + A-13: an APP URL that names the superuser -> db_role, decided on the parsed DSN:
    the API makes NO connection (a local listener stands in for the server and counts connects).
    A real superuser login is never attempted by this suite."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(8)
    listener.setblocking(False)
    try:
        dsn = _with_user(os.environ["REVENUEOS_APP_DATABASE_URL"], user, "example-not-a-password", listener.getsockname()[1])
        o = run_case(_base(keys, "test", "synthetic", REVENUEOS_APP_DATABASE_URL=dsn))
        assert_refused(o, "db_role")
        try:
            conn, _ = listener.accept()
            conn.close()
            attempted = True
        except BlockingIOError:
            attempted = False
        assert not attempted, "the API opened a TCP connection with a superuser DSN before refusing"
    finally:
        listener.close()


@sec(20)
@sec(68)
@pytest.mark.requires_env("REVENUEOS_INSPECTOR_DATABASE_URL")
def test_q6_transitive_member_of_bypassrls_refused(keys, inspector) -> None:
    """ADR-Q6: a role that is NOT itself BYPASSRLS but is a TRANSITIVE member of one
    (probe_member -> probe_mid -> revenueos_qa_inspector) -> db_role. Needs the probe roles from
    ``tests/fixtures/create_probe_roles.sh`` (operator step, ADR-Q2 extension; same password as the
    inspector). Skipped with that reason if they are absent; FAILS in gate mode."""
    row = inspector.query(
        "SELECT r.rolsuper, r.rolbypassrls, r.rolcanlogin FROM pg_roles r WHERE r.rolname = %s", (PROBE_MEMBER_ROLE,)
    )
    if not row:
        msg = f"probe role {PROBE_MEMBER_ROLE} not provisioned (run tests/fixtures/create_probe_roles.sh)"
        if os.environ.get("REVENUEOS_REQUIRE_IMPLEMENTATION") == "1":
            pytest.fail("gate mode: " + msg, pytrace=False)
        pytest.skip(msg)
    assert row[0] == (False, False, True), f"probe role must be LOGIN NOSUPERUSER NOBYPASSRLS itself: {row}"
    reach = inspector.scalar(
        """
        WITH RECURSIVE up(oid) AS (
            SELECT m.roleid FROM pg_auth_members m WHERE m.member = (SELECT oid FROM pg_roles WHERE rolname = %s)
            UNION SELECT m.roleid FROM pg_auth_members m JOIN up ON m.member = up.oid)
        SELECT bool_or(r.rolbypassrls) AND count(*) >= 2 FROM up JOIN pg_roles r ON r.oid = up.oid
        """,
        (PROBE_MEMBER_ROLE,),
    )
    assert reach, "probe role is not a transitive (2-hop) member of a BYPASSRLS role; the case would be vacuous"
    dsn = _with_user(os.environ["REVENUEOS_INSPECTOR_DATABASE_URL"], PROBE_MEMBER_ROLE)
    assert_refused(run_case(_base(keys, "test", "synthetic", REVENUEOS_APP_DATABASE_URL=dsn)), "db_role")


# ---------------------------------------------------------------------------
# S01-SEC-69: fault module not imported outside test
# ---------------------------------------------------------------------------
@sec(69)
@pytest.mark.requires_env("REVENUEOS_FAULT_MODULE")
def test_fault_module_not_imported(keys) -> None:
    """S01-SEC-69 (D-12, REV-14, H-SEC-8): with PYTHONPROFILEIMPORTTIME=1, no ``import time:`` line
    names the fault module in production (P12) or local (P13-local); positive control P07 (test +
    fault flag) shows at least one, proving the probe works."""
    module = os.environ["REVENUEOS_FAULT_MODULE"]

    def imported(case_env: dict) -> bool:
        with ApiProcess({**case_env, "PYTHONPROFILEIMPORTTIME": "1"}) as api:
            o = api.wait()
            assert_booted(o)
            lines = [ln for ln in o.stderr.splitlines() if ln.startswith("import time:")]
            assert lines, "PYTHONPROFILEIMPORTTIME produced no output (run command is not a Python process?)"
            return any(ln.split("|")[-1].strip() == module for ln in lines)

    assert not imported(_base(keys, "production", "fresh")), f"{module} imported in production"
    assert not imported(_base(keys, "local", "synthetic")), f"{module} imported in local"
    assert imported(_base(keys, "test", "synthetic", REVENUEOS_FAULT_INJECT=FAULT)), "positive control failed"
