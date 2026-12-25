"""Q-100 (SRQ-3) (S01-ratified §8.5; S01_SECURITY_REVIEW §8): an APP role that reaches a SUPERUSER only
through an INDIRECT (3-hop) membership chain must be refused at startup with ``db_role``.

THROWAWAY STACK ONLY. The chain includes a real superuser role, so it is never created on the
developer (``revenueos-local``) or gate (``revenueos-gate``) databases. It exists only on the
dedicated compose project started by ``tests/fixtures/fi_stack.sh`` (default ``revenueos-fi``, its
own named volume and port, removed by ``fi_stack.sh down``). The operator step there (Q-84 (PROBE-01):
``probe_`` prefix, CONNECT on ``revenueos_test`` only, created over the Unix socket, dropped and
counted to 0 in teardown) creates:

    probe_app (LOGIN)      -> probe_a -> probe_b -> probe_su (NOLOGIN SUPERUSER)  chain under test
    probe_app_ctl (LOGIN)  -> probe_a_ctl -> probe_b_ctl                          chain broken before probe_su
    probe_app_free (LOGIN), no membership                                         chain broken at the first link

Why two controls: the API's runtime-role rule refuses ANY role membership (``role_membership``,
revenueos_persistence.roles.runtime_role_problems), on top of ``member_of_superuser``. Only the check
name reaches stderr (``profile_safety_refused:db_role``); the detail is not exposed. So a chain broken
before the superuser link is STILL refused with ``db_role`` (asserted, as an observation of the stricter
rule), and the positive control that must boot is the same login with the chain broken at its first link
(``probe_app_free``). Together with the catalog proof that only ``probe_app`` reaches a superuser, this
shows the refusal is caused by the membership chain, not by the probe login, its password or the DSN.
A black-box test cannot tell ``member_of_superuser`` from ``role_membership``; reported to Backend.

The chain is never granted to ``revenueos_app`` (asserted below from the catalog).

Guard: this module runs only where ``REVENUEOS_FI_PROJECT`` names a throwaway project
(``^revenueos-fi(-[a-z0-9]+)*$``) and the inspector DSN points at that project's loopback port
(``REVENUEOS_FI_PG_PORT``). Anywhere else it is BLOCKED (skip in dev mode, FAIL in gate mode, SR-15):
the main gate run passes ``--ignore=tests/throwaway`` and the throwaway run covers it
(``fi_stack.sh run -- pytest tests/failure_injection tests/throwaway``).

Test code never connects as a probe role and never as the superuser: only the API subprocess logs in
as ``probe_app`` / ``probe_app_ctl`` (inspector password, set by the operator step).
"""

from __future__ import annotations

import os
import re
from urllib.parse import urlsplit, urlunsplit

import pytest

from revenueos_testlib import Db, report_blocked
from security._proc import RUN_ENV, ApiProcess, Outcome, public_pem, synthetic_public_key

pytestmark = [
    pytest.mark.security,
    pytest.mark.boot,
    pytest.mark.S01_SEC_20,
    pytest.mark.S01_SEC_68,
    pytest.mark.requires_env(*RUN_ENV, "REVENUEOS_INSPECTOR_DATABASE_URL"),
]

CHAIN = ("probe_app", "probe_a", "probe_b", "probe_su")
CONTROL = ("probe_app_ctl", "probe_a_ctl", "probe_b_ctl")
FREE = "probe_app_free"
FI_PROJECT_RE = re.compile(r"^revenueos-fi(-[a-z0-9]+)*$")
REFUSAL_EXIT = 3  # H-SEC-1 / profile_safety: refusal exit status

_UP = """
WITH RECURSIVE up(oid, hop) AS (
    SELECT m.roleid, 1 FROM pg_auth_members m WHERE m.member = (SELECT oid FROM pg_roles WHERE rolname = %s)
    UNION
    SELECT m.roleid, up.hop + 1 FROM pg_auth_members m JOIN up ON m.member = up.oid WHERE up.hop < 10)
SELECT r.rolname, min(up.hop), r.rolsuper, r.rolbypassrls FROM up JOIN pg_roles r ON r.oid = up.oid
GROUP BY r.rolname, r.rolsuper, r.rolbypassrls ORDER BY 2, 1
"""


def _throwaway_guard() -> str:
    project = os.environ.get("REVENUEOS_FI_PROJECT") or ""
    port = os.environ.get("REVENUEOS_FI_PG_PORT") or ""
    dsn = urlsplit(os.environ["REVENUEOS_INSPECTOR_DATABASE_URL"])
    if not FI_PROJECT_RE.fullmatch(project):
        report_blocked("Q-100 (SRQ-3) runs only on the throwaway stack (tests/fixtures/fi_stack.sh run -- ...); "
                       f"REVENUEOS_FI_PROJECT={project!r} is not a revenueos-fi project")
    if dsn.hostname not in ("127.0.0.1", "localhost", "::1") or str(dsn.port) != port:
        report_blocked("Q-100 (SRQ-3): the inspector DSN does not point at the throwaway project's loopback port "
                       f"(REVENUEOS_FI_PG_PORT={port!r})")
    return project


@pytest.fixture(scope="module")
def fi_db() -> Db:
    _throwaway_guard()
    return Db(os.environ["REVENUEOS_INSPECTOR_DATABASE_URL"])


@pytest.fixture
def key_file(tmp_path) -> str:
    f = tmp_path / "synthetic_public.pem"
    f.write_bytes(public_pem(synthetic_public_key()))
    return str(f)


def _key_var() -> str:
    return (os.environ.get("REVENUEOS_API_KEY_FILE_VAR") or "REVENUEOS_TOKEN_PUBLIC_KEY_FILE").strip()


def _dsn_as(user: str) -> str:
    """The inspector DSN with the user swapped (the probe login roles share the inspector's password)."""
    u = urlsplit(os.environ["REVENUEOS_INSPECTOR_DATABASE_URL"])
    netloc = f"{user}:{u.password}@{u.hostname}:{u.port}"
    return urlunsplit((u.scheme, netloc, u.path, u.query, u.fragment))


def _boot(key_file: str, user: str) -> Outcome:
    case = {"REVENUEOS_ENV": "test", _key_var(): key_file, "REVENUEOS_APP_DATABASE_URL": _dsn_as(user)}
    with ApiProcess(case) as api:
        return api.wait()


def _no_secret_output(o: Outcome) -> None:
    blob = o.stdout + "\n" + o.stderr
    pw = urlsplit(os.environ["REVENUEOS_INSPECTOR_DATABASE_URL"]).password or ""
    assert not pw or pw not in blob, "process output contains the probe/inspector password"
    assert "postgresql://" not in blob and "postgres://" not in blob, "process output contains a DSN"


def _chain(db: Db, role: str) -> list[tuple]:
    return db.query(_UP, (role,))


def test_srq3_chain_is_provisioned_and_not_vacuous(fi_db: Db) -> None:
    """Non-vacuity, from the catalog: probe_app is itself LOGIN, not SUPERUSER, not BYPASSRLS; it reaches
    a superuser ONLY at hop 3 (probe_a -> probe_b -> probe_su); the control chain reaches no superuser and
    no BYPASSRLS role; neither chain is granted to (or from) revenueos_app."""
    rows = fi_db.query(
        "SELECT rolname, rolcanlogin, rolsuper, rolbypassrls FROM pg_roles WHERE rolname LIKE 'probe\\_%%' ORDER BY 1"
    )
    roles = {r[0]: r[1:] for r in rows}
    missing = sorted(set(CHAIN + CONTROL + (FREE,)) - set(roles))
    if missing:
        report_blocked(f"Q-100 (SRQ-3) probe roles not provisioned: {missing} (operator step: tests/fixtures/fi_stack.sh up)")
    assert roles["probe_app"] == (True, False, False), f"probe_app must be LOGIN NOSUPERUSER NOBYPASSRLS: {roles['probe_app']}"
    assert roles["probe_app_ctl"] == (True, False, False), f"probe_app_ctl: {roles['probe_app_ctl']}"
    assert roles[FREE] == (True, False, False), f"{FREE}: {roles[FREE]}"
    for mid in ("probe_a", "probe_b", "probe_a_ctl", "probe_b_ctl"):
        assert roles[mid] == (False, False, False), f"{mid} must be NOLOGIN NOSUPERUSER NOBYPASSRLS: {roles[mid]}"
    assert roles["probe_su"][:2] == (False, True), f"probe_su must be NOLOGIN SUPERUSER: {roles['probe_su']}"

    up = _chain(fi_db, "probe_app")
    assert [(r[0], r[1]) for r in up] == [("probe_a", 1), ("probe_b", 2), ("probe_su", 3)], up
    supers = [r for r in up if r[2]]
    assert [(r[0], r[1]) for r in supers] == [("probe_su", 3)], "the superuser must be reached only indirectly (hop 3)"

    ctl = _chain(fi_db, "probe_app_ctl")
    assert [(r[0], r[1]) for r in ctl] == [("probe_a_ctl", 1), ("probe_b_ctl", 2)], ctl
    assert not any(r[2] or r[3] for r in ctl), "control chain must reach no SUPERUSER / BYPASSRLS role"
    assert _chain(fi_db, FREE) == [], f"{FREE} must have no role membership"

    app_links = fi_db.query(
        """SELECT g.rolname, m.rolname FROM pg_auth_members a
           JOIN pg_roles g ON g.oid = a.roleid JOIN pg_roles m ON m.oid = a.member
           WHERE (m.rolname = 'revenueos_app' AND g.rolname LIKE 'probe\\_%%')
              OR (g.rolname = 'revenueos_app' AND m.rolname LIKE 'probe\\_%%')"""
    )
    assert app_links == [], f"the probe chain must never be granted to/from revenueos_app: {app_links}"


def test_srq3_indirect_superuser_member_refused_db_role(fi_db: Db, key_file: str) -> None:
    """Q-100 (SRQ-3): APP URL logs in as probe_app (3-hop member of a SUPERUSER) -> startup refused with exactly
    one ``profile_safety_refused:db_role`` line, exit 3, port never accepted, no secret in the output."""
    test_srq3_chain_is_provisioned_and_not_vacuous(fi_db)
    o = _boot(key_file, "probe_app")
    assert not o.booted, "the API booted with an APP role that indirectly holds SUPERUSER"
    assert o.returncode == REFUSAL_EXIT, f"refusal must exit {REFUSAL_EXIT}, got {o.returncode} (stderr tail {o.stderr[-300:]!r})"
    assert not o.port_ever_accepted, "the port accepted a TCP connection before the refusal (H-SEC-1)"
    assert o.refused_checks() == ["db_role"], f"expected exactly one db_role refusal, got {o.refused_checks()}"
    _no_secret_output(o)


def test_srq3_chain_broken_before_superuser_still_refused_any_membership(fi_db: Db, key_file: str) -> None:
    """Observation of the stricter rule: probe_app_ctl (same 2-hop shape, no superuser at the end) is also
    refused with ``db_role``, exit 3, because the API refuses ANY membership (``role_membership``). If this
    ever boots, the any-membership rule was relaxed and Q-100 (SRQ-3) then rests on ``member_of_superuser`` alone."""
    test_srq3_chain_is_provisioned_and_not_vacuous(fi_db)
    o = _boot(key_file, "probe_app_ctl")
    assert not o.booted and o.returncode == REFUSAL_EXIT, f"rc={o.returncode} booted={o.booted}"
    assert o.refused_checks() == ["db_role"], o.refused_checks()
    _no_secret_output(o)


def test_srq3_control_chain_broken_at_first_link_boots(fi_db: Db, key_file: str) -> None:
    """Positive control: the same LOGIN, password and DSN shape with the chain broken at its first link
    (probe_app_free, no membership) is NOT refused: no ``db_role`` line, and it boots (/health/live 200).
    So the refusal of probe_app is caused by its membership chain, not by the probe login or the DSN."""
    test_srq3_chain_is_provisioned_and_not_vacuous(fi_db)
    o = _boot(key_file, FREE)
    assert "db_role" not in o.refused_checks(), f"control refused with db_role: {o.stderr[-300:]!r}"
    assert o.booted, f"control did not boot (rc={o.returncode}, refused={o.refused_checks()}, stderr tail {o.stderr[-300:]!r})"
    _no_secret_output(o)
