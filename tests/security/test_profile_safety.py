"""One startup guard, ``assert_profile_safety()`` (S01-ratified §1.1; D-06, D-11, D-12; A-02, A-15)
plus the Q-65 (ADR-Q6) DB-role extension (S01-ratified §8, accepted permanently, all environments, and
§8.2 "APP URL must not resolve to the migration role").

S01_SECURITY_TEST_LIST §4.14: S01-SEC-68 (boot matrix P01-P21), S01-SEC-69 (fault module not
imported outside test), S01-SEC-20 (= P15, Q-65 (ADR-Q6) cases (a)-(e)), S01-SEC-81 (SR-08 token-config
matrix) and S01-SEC-86(c) (the retired ``TEST_`` DSN name is not an alias).

SR-08 (§8.4): outside local/test the API refuses (``token_config``) unless ``REVENUEOS_TOKEN_ISSUER``,
``_AUDIENCE`` and ``_KID`` are set to non-synthetic values. Every non-local/test case below that is not
about token configuration therefore gets runtime-generated ``example-*`` values (``REAL``), so its
refusal (or boot) is attributable to the check it is about. Layer: **integration** (the process is started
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
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

from ._connected_role import api_check, shared_rule
from ._proc import RUN_ENV, UNSET, ApiProcess, Outcome, key_file_var, public_pem, synthetic_public_key

pytestmark = [pytest.mark.security, pytest.mark.boot, pytest.mark.requires_env(*RUN_ENV)]

FAULT = "after_goal_insert"
PROBE_MEMBER_ROLE = "probe_member"  # tests/fixtures/create_probe_roles.sh (Q-84 (PROBE-01): prefix probe_)

TOKEN_VARS = {"iss": "REVENUEOS_TOKEN_ISSUER", "aud": "REVENUEOS_TOKEN_AUDIENCE", "kid": "REVENUEOS_TOKEN_KID"}
# H-SEC-13: the synthetic token identity (what local/test default to). Not secrets.
SYN = {"iss": "revenueos-synthetic-issuer", "aud": "revenueos-api", "kid": "revenueos-synthetic-ed25519-2026-12"}
# Runtime-generated, obviously non-production placeholders (``example-*`` only).
_RUN = uuid.uuid4().hex
REAL = {"iss": f"example-issuer-{_RUN}", "aud": f"example-audience-{_RUN}", "kid": f"example-kid-{_RUN}"}
NON_LOCAL_PROFILES = (None, "", "production", "staging", "pilot")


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
    for dsn_var in ("REVENUEOS_APP_DATABASE_URL", "REVENUEOS_INSPECTOR_DATABASE_URL", "REVENUEOS_MIGRATION_DATABASE_URL",
                    "REVENUEOS_RELAY_DATABASE_URL", "REVENUEOS_PURGE_DATABASE_URL"):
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


def _real_token_env() -> dict:
    return {TOKEN_VARS[c]: REAL[c] for c in TOKEN_VARS}


def _base(keys: dict, profile, key: str = "synthetic", **extra) -> dict:
    """Clean case env. Outside local/test the token identity defaults to ``REAL`` (SR-08), so only
    the check under test can refuse; ``extra`` overrides (UNSET removes a variable)."""
    env: dict = {key_file_var(): keys[key], "REVENUEOS_APP_DATABASE_URL": os.environ["REVENUEOS_APP_DATABASE_URL"]}
    env["REVENUEOS_ENV"] = UNSET if profile is None else profile
    if profile not in ("local", "test"):
        env.update(_real_token_env())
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
    """P12: positive control, the guards are specific: production + fresh key + non-synthetic token
    identity (``example-*``, SR-08), no fault, no inspector -> boots."""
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
    """P14 (Q-64 (ADR-Q5)): REVENUEOS_ENV=prod (unknown) -> unknown_profile."""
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
def test_p18_ci_is_an_unknown_profile(keys) -> None:
    """P18 (Q-64 (ADR-Q5), §8.4): ``REVENUEOS_ENV=ci`` is not a profile -> unknown_profile."""
    assert_refused(run_case(_base(keys, "ci", "fresh")), "unknown_profile")


@sec(68)
@pytest.mark.parametrize("point", ["rate_limited", "spend_cap_reached"])
@pytest.mark.parametrize("profile", ["production", "staging", "local"])
def test_p19_p20_forced_429_points_refused_outside_test(keys, profile, point) -> None:
    """P19/P20 (Q-90 (BE-Q1) condition 1): the forced-429 fault points outside the test profile -> fault_inject."""
    key = "synthetic" if profile == "local" else "fresh"
    assert_refused(run_case(_base(keys, profile, key, REVENUEOS_FAULT_INJECT=point)), "fault_inject")


@sec(68)
def test_p21_unknown_fault_point_refused_in_test(keys) -> None:
    """P21: test profile with an unsupported fault point -> fault_inject (never silently ignored)."""
    assert_refused(run_case(_base(keys, "test", "synthetic", REVENUEOS_FAULT_INJECT="not_a_point")), "fault_inject")


@sec(68)
def test_p17_auth_mode_claim_does_not_unlock_synthetic_key(keys) -> None:
    """P17 (D-11 'whatever the profile says'): a config flag claiming non-synthetic auth does not
    unlock the synthetic key in production -> synthetic_key."""
    o = run_case(_base(keys, "production", "synthetic", REVENUEOS_AUTH_MODE="oidc"))
    assert_refused(o, "synthetic_key")


# ---------------------------------------------------------------------------
# Q-65 (ADR-Q6) boot matrix (S01-SEC-20 / P15 and the §8 / §8.2 extensions)
#
# Since S02-SEC-19 the API starts only as ``revenueos_app``. The inspector, table-owner and probe_member cases below
# still have to be refused, but the NAME now refuses them before the server is asked. The rules about the connected role
# (BYPASSRLS, transitive membership, table ownership) are proven with ``revenueos_app`` itself in
# ``tests/throwaway/test_srq3_indirect_superuser.py::test_app_role_with_a_fault_is_refused_and_boots_without_it``,
# and by calling the check directly as each of these roles (``test_q6_connected_check_names_the_problem``, SR-101; the
# table owner in the same throwaway module).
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
    """Q-65 (ADR-Q6) positive control: the app role (revenueos_app) in test -> boots."""
    assert_booted(run_case(_base(keys, "test", "synthetic")))


@sec(20)
@sec(68)
@pytest.mark.requires_env("REVENUEOS_INSPECTOR_DATABASE_URL")
def test_q6_bypassrls_role_refused(keys) -> None:
    """P15 / S01-SEC-20 (Q-65 (ADR-Q6)): APP URL = the inspector DSN (a BYPASSRLS role) -> db_role."""
    o = run_case(_base(keys, "test", "synthetic", REVENUEOS_APP_DATABASE_URL=os.environ["REVENUEOS_INSPECTOR_DATABASE_URL"]))
    assert_refused(o, "db_role")


@sec(20)
@sec(68)
@pytest.mark.requires_env("REVENUEOS_MIGRATION_DATABASE_URL")
@pytest.mark.parametrize("migration_var", ["set", "absent"], ids=["app-url-is-migration-url", "app-role-owns-tables"])
def test_q6_migration_role_and_table_owner_refused(keys, migration_var) -> None:
    """§8.2 + Q-65 (ADR-Q6): APP URL resolves to the migration role -> db_role. Two variants: with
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
    """Q-65 (ADR-Q6) + A-13: an APP URL that names the superuser -> db_role, decided on the parsed DSN:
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
    """Q-65 (ADR-Q6): a role that is NOT itself BYPASSRLS but is a TRANSITIVE member of one
    (probe_member -> probe_mid -> revenueos_qa_inspector) -> db_role. Needs the probe roles from
    ``tests/fixtures/create_probe_roles.sh`` (operator step, Q-61 (ADR-Q2) extension; same password as the
    inspector; Q-84 (PROBE-01): ``probe_`` prefix, ``revenueos_test`` only, dropped by the operator teardown).
    Absent -> skipped with that reason (dev) / FAILS in gate mode (SR-06). Test code never connects as
    a probe role: only the API subprocess does."""
    row = inspector.query(
        "SELECT r.rolsuper, r.rolbypassrls, r.rolcanlogin FROM pg_roles r WHERE r.rolname = %s", (PROBE_MEMBER_ROLE,)
    )
    if not row:
        from revenueos_testlib import report_blocked

        report_blocked(f"probe role {PROBE_MEMBER_ROLE} not provisioned (operator step: tests/fixtures/create_probe_roles.sh)")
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


@sec(20)
@pytest.mark.S02_SEC_19
@pytest.mark.requires_env("REVENUEOS_INSPECTOR_DATABASE_URL")
@pytest.mark.parametrize(
    "who, shared, own",
    [("app", [], []),
     ("inspector", ["bypassrls"], ["not_the_app_role"]),
     ("probe_member", ["member_of_bypassrls", "role_membership"],
      ["member_of_superuser_or_bypassrls_role", "not_the_app_role"])],
)
def test_q6_connected_check_names_the_problem(who, shared, own) -> None:
    """SR-101 (binding for S01-SEC-20): both functions, connected as that role, name exactly these problems.
    ``shared`` is what ``assert_db_role_safe`` finds, which ``assert_db_role_check`` runs first; ``own`` is what the
    API's second line finds alone. The table owner's case runs on the throwaway stack only:
    ``tests/throwaway/test_srq3_indirect_superuser.py::test_table_owner_connected_check_names_the_problem``."""
    dsn = {
        "app": os.environ["REVENUEOS_APP_DATABASE_URL"],
        "inspector": os.environ["REVENUEOS_INSPECTOR_DATABASE_URL"],
        "probe_member": _with_user(os.environ["REVENUEOS_INSPECTOR_DATABASE_URL"], PROBE_MEMBER_ROLE),
    }[who]
    assert shared_rule(dsn) == shared
    assert api_check(dsn) == shared
    assert api_check(dsn, without_shared_rule=True) == own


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
    # Second positive control (§8.4, Q-90 (BE-Q1)): the forced-429 point also loads the module in test.
    assert imported(_base(keys, "test", "synthetic", REVENUEOS_FAULT_INJECT="rate_limited")), "positive control 2 failed"


# ---------------------------------------------------------------------------
# S01-SEC-81: SR-08 token-config refusal matrix
# ---------------------------------------------------------------------------
def _sr08_value(case: str, claim: str):
    syn = SYN[claim]
    return {
        "absent": UNSET,
        "empty": "",
        "whitespace": "   ",
        "synthetic": syn,
        "synthetic-padded": f"  {syn} ",
        "synthetic-case": syn.upper(),
    }[case]


def assert_token_config_refused(o: Outcome, configured: dict) -> None:
    assert_refused(o, "token_config")
    blob = o.stdout + "\n" + o.stderr
    for name, value in configured.items():
        v = value.strip() if isinstance(value, str) else ""
        if len(v) >= 6:
            assert v not in blob and v.casefold() not in blob.casefold(), f"process output echoes the configured {name}"


@sec(81)
@pytest.mark.parametrize("case", ["absent", "empty", "whitespace", "synthetic", "synthetic-padded", "synthetic-case"])
@pytest.mark.parametrize("claim", ["iss", "aud", "kid"])
@pytest.mark.parametrize("profile", [None, "production", "staging", "pilot"], ids=["unset", "production", "staging", "pilot"])
def test_sr08_token_config_refused(keys, profile, claim, case) -> None:
    """S01-SEC-81 (1)-(6): outside local/test, one of iss/aud/kid absent, empty, blank, synthetic,
    synthetic with padding, or synthetic in another case (Q-101 (SRQ-4)), the other two ``REAL`` -> exactly one
    ``profile_safety_refused:token_config``, non-zero exit, port never bound, values not echoed.
    A fresh key, no fault flag and no inspector URL, so no other check can be the reason."""
    value = _sr08_value(case, claim)
    env = _base(keys, profile, "fresh", **{TOKEN_VARS[claim]: value})
    configured = {k: v for k, v in env.items() if k in TOKEN_VARS.values() and v is not UNSET}
    assert_token_config_refused(run_case(env), configured)


@sec(81)
@pytest.mark.parametrize("claim", ["iss", "aud", "kid"])
def test_sr08_token_config_control_chars_fail_closed(keys, claim) -> None:
    """S01-SEC-81 (3), tab variant: a value of only tab/space characters. The API's config parser
    refuses non-printable characters before the profile-safety checks run, so the refusal line may be
    the config one instead of ``token_config``; what is asserted is fail-closed: no boot, non-zero
    exit, port never bound, no secret output."""
    o = run_case(_base(keys, "production", "fresh", **{TOKEN_VARS[claim]: " \t "}))
    assert not o.booted and o.returncode not in (None, 0) and not o.port_ever_accepted, o.stderr[-300:]
    _no_secret_output(o)


@sec(81)
@pytest.mark.parametrize("which", ["all-absent", "all-synthetic"])
@pytest.mark.parametrize("profile", [None, "production", "staging", "pilot"], ids=["unset", "production", "staging", "pilot"])
def test_sr08_token_config_all_refused(keys, profile, which) -> None:
    """S01-SEC-81 (7) all three absent, (8) all three synthetic -> token_config."""
    values = {TOKEN_VARS[c]: (UNSET if which == "all-absent" else SYN[c]) for c in TOKEN_VARS}
    env = _base(keys, profile, "fresh", **values)
    configured = {k: v for k, v in env.items() if k in TOKEN_VARS.values() and v is not UNSET}
    assert_token_config_refused(run_case(env), configured)


@sec(81)
def test_sr08_token_config_production_real_boots(keys) -> None:
    """S01-SEC-81 (9) positive control: production + fresh key + all three ``REAL`` -> boots."""
    assert_booted(run_case(_base(keys, "production", "fresh", **_real_token_env())))


@sec(81)
@pytest.mark.parametrize("profile", ["local", "test"])
def test_sr08_token_config_local_test_synthetic_boot(keys, profile) -> None:
    """S01-SEC-81 (10) positive control (= P13 without the inspector): local / test with all three
    synthetic values set explicitly -> boots."""
    values = {TOKEN_VARS[c]: SYN[c] for c in TOKEN_VARS}
    assert_booted(run_case(_base(keys, profile, "synthetic", **values)))


# S01-SEC-81, SR-19 (QA part): cross-field, key-fingerprint and compatibility-form variants
# ---------------------------------------------------------------------------
def _synthetic_fingerprint() -> str:
    """D-11 fingerprint of the committed synthetic key, computed QA-side: SHA-256 (hex) of the raw 32-byte
    Ed25519 public key (the identity the API's check 4 compares against)."""
    import hashlib

    from cryptography.hazmat.primitives import serialization

    raw = synthetic_public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return hashlib.sha256(raw).hexdigest()


def _fullwidth(value: str) -> str:
    """Compatibility form (SR-18): ASCII letters/digits/'-' as their fullwidth code points (NFKC folds back)."""
    return "".join(chr(ord(ch) + 0xFEE0) if "!" <= ch <= "~" else ch for ch in value)


_CROSS = [(c, o) for c in TOKEN_VARS for o in TOKEN_VARS if o != c]


@sec(81)
@pytest.mark.parametrize("variant", ["exact", "padded-cased"])
@pytest.mark.parametrize("claim,source", _CROSS, ids=[f"{c}=syn-{o}" for c, o in _CROSS])
@pytest.mark.parametrize("profile", [None, "production", "staging", "pilot"], ids=["unset", "production", "staging", "pilot"])
def test_sr08_token_config_cross_field_refused(keys, profile, claim, source, variant) -> None:
    """S01-SEC-81 cross-field (SR-19 (c)): the synthetic value of ANOTHER claim copied into this claim (e.g.
    ``iss`` = the synthetic kid), also padded and upper-cased (Q-101 (SRQ-4)), the other two ``REAL`` -> exactly one
    ``profile_safety_refused:token_config``; values not echoed. A synthetic identifier is refused in every slot."""
    value = SYN[source] if variant == "exact" else f"  {SYN[source].upper()} "
    env = _base(keys, profile, "fresh", **{TOKEN_VARS[claim]: value})
    configured = {k: v for k, v in env.items() if k in TOKEN_VARS.values() and v is not UNSET}
    assert_token_config_refused(run_case(env), configured)


@sec(81)
@pytest.mark.parametrize("form", ["hex", "hex-upper", "sha256-prefixed", "padded"])
@pytest.mark.parametrize("claim", ["iss", "aud", "kid"])
def test_sr08_token_config_key_fingerprint_refused(keys, claim, form) -> None:
    """S01-SEC-81 fingerprint (SR-19 (c)): the committed synthetic key's D-11 fingerprint (computed QA-side)
    used as ``iss``/``aud``/``kid`` (bare hex, upper-case, ``sha256:<hex>``, padded) in production with a FRESH
    key and the other two ``REAL`` -> ``token_config``. Positive control in the same test: a random 64-hex
    value of the same shape boots, so the refusal is about the synthetic fingerprint, not the shape."""
    fp = _synthetic_fingerprint()
    value = {"hex": fp, "hex-upper": fp.upper(), "sha256-prefixed": f"sha256:{fp}", "padded": f"  {fp}  "}[form]
    env = _base(keys, "production", "fresh", **{TOKEN_VARS[claim]: value})
    assert_token_config_refused(run_case(env), {TOKEN_VARS[claim]: value})
    other = uuid.uuid4().hex + uuid.uuid4().hex
    assert_booted(run_case(_base(keys, "production", "fresh", **{TOKEN_VARS[claim]: other})))


@sec(81)
@pytest.mark.parametrize("source", ["iss", "aud", "kid"])
@pytest.mark.parametrize("claim", ["iss", "aud", "kid"])
def test_sr08_token_config_compatibility_form_refused(keys, claim, source) -> None:
    """S01-SEC-81 / SR-18 (NFKC, §8.5 Q-101 (SRQ-4) "trimmed and case-folded"): a FULLWIDTH form of any synthetic
    identifier, in any slot, in production -> ``token_config``. (Before NFKC, the reviewer's R17 showed a
    fullwidth issuer booted in staging.)"""
    value = _fullwidth(SYN[source])
    assert value != SYN[source]
    env = _base(keys, "production", "fresh", **{TOKEN_VARS[claim]: value})
    assert_token_config_refused(run_case(env), {TOKEN_VARS[claim]: value})


@sec(81)
def test_sr08_token_config_audience_superstring_boots(keys) -> None:
    """S01-SEC-81 positive control (Q-94 (BE-Q5) (b), reviewer ruling §8.5 of the review): the synthetic AUDIENCE is
    refused only as an exact (normalised) value; ``revenueos-api-prod`` boots in production."""
    assert_booted(run_case(_base(keys, "production", "fresh", REVENUEOS_TOKEN_AUDIENCE="revenueos-api-prod")))


# ---------------------------------------------------------------------------
# §8.5 "tzdata": the spend-window zone must load from the pinned tzdata, in EVERY profile
# ---------------------------------------------------------------------------
TZ_VAR = "REVENUEOS_SPEND_WINDOW_TZ"


@sec(68)
@pytest.mark.parametrize(
    "value",
    ["Not/AZone", "localtime", "", "LOCALTIME", "posixrules", "Factory", "/etc/localtime", " Asia/Kolkata",
     "asia/kolkata", "posix/Asia/Kolkata", "../../etc/passwd", "IST-5:30"],
    ids=["unknown", "localtime", "empty", "localtime-upper", "posixrules", "factory", "abs-path", "padded",
         "miscased", "posix-tree", "traversal", "posix-tz-string"],
)
@pytest.mark.parametrize("profile", ["test", "local", "production"])
def test_tz_unloadable_spend_window_zone_refused(keys, profile, value) -> None:
    """§8.5 "tzdata": ``REVENUEOS_SPEND_WINDOW_TZ`` unknown, host-dependent (``localtime`` ...), empty,
    padded, mis-cased or path-like -> exactly one ``profile_safety_refused:spend_window_tz``, non-zero exit,
    port never bound, and the configured value is not echoed. In local/test too (every profile)."""
    key = "fresh" if profile == "production" else "synthetic"
    o = run_case(_base(keys, profile, key, **{TZ_VAR: value}))
    assert_refused(o, "spend_window_tz")
    v = value.strip()
    if len(v) >= 6:
        assert v not in o.stdout + o.stderr, "the refusal echoes the configured zone"


@sec(68)
@pytest.mark.parametrize("value", ["Asia/Kolkata", None], ids=["asia-kolkata", "unset-default"])
@pytest.mark.parametrize("profile", ["test", "production"])
def test_tz_asia_kolkata_boots(keys, profile, value) -> None:
    """§8.5 "tzdata" positive control: ``Asia/Kolkata`` (explicit, or the default when unset) boots."""
    key = "fresh" if profile == "production" else "synthetic"
    assert_booted(run_case(_base(keys, profile, key, **{TZ_VAR: UNSET if value is None else value})))


# ---------------------------------------------------------------------------
# S01-SEC-86(c): the retired TEST_ DSN name is not an alias
# ---------------------------------------------------------------------------
@sec(86)
def test_retired_dsn_names_ignored_by_api_only_test_url(keys) -> None:
    """S01-SEC-86(c): the API started (clean env, ``test``) with ONLY ``REVENUEOS_TEST_DATABASE_URL``
    (set to the app DSN value) and no APP URL refuses to start; the port is never bound."""
    retired = "REVENUEOS_TEST_DATABASE_URL"  # listed in test_ci_checks.RETIRED_ALLOWED_FILES for this self-test
    env = _base(keys, "test", "synthetic", REVENUEOS_APP_DATABASE_URL=UNSET, **{retired: os.environ["REVENUEOS_APP_DATABASE_URL"]})
    o = run_case(env)
    assert not o.booted, "the API booted from the retired TEST_ DSN name (it must not be an alias)"
    assert o.returncode not in (None, 0), f"expected a non-zero exit (rc={o.returncode})"
    assert not o.port_ever_accepted, "the port accepted a connection before the refusal"
    assert "REVENUEOS_APP_DATABASE_URL" in o.stderr, f"refusal does not name the missing APP URL: {o.stderr[-300:]!r}"
    _no_secret_output(o)
