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

The chain is never granted to ``revenueos_app`` on this stack (asserted below from the catalog).

S02 (S02-SEC-19): the API now starts only as ``revenueos_app``, so the three probe logins are refused by NAME, before
the server is asked. They no longer prove the membership rule. The proof is therefore made with the real
``revenueos_app``, on the second, empty throwaway cluster of ``tests/fixtures/s02_scratch.sh``: the operator gives the
role one fault (a membership, an attribute, a table), the API must refuse; the operator takes it away, and the same API
with the same connection string must boot. The name is right in both runs, so only the rules about the connected role can
make the difference. stderr names only ``db_role``, so ``_role_problems`` reads from the catalog which rule it was.

Guard: this module runs only where ``REVENUEOS_FI_PROJECT`` names a throwaway project
(``^revenueos-fi(-[a-z0-9]+)*$``) and the inspector DSN points at that project's loopback port
(``REVENUEOS_FI_PG_PORT``). Anywhere else it is BLOCKED (skip in dev mode, FAIL in gate mode, SR-15):
the main gate run passes ``--ignore=tests/throwaway`` and the throwaway run covers it
(``fi_stack.sh run -- pytest tests/failure_injection tests/throwaway``).

Test code never connects as the superuser. It connects as a probe login, as ``revenueos_app`` with a membership, or as the
table owner, only to call the product's role check (SR-101, ``security/_connected_role.py``; two catalog reads, rolled back). Otherwise only the API subprocess logs in
as ``probe_app`` / ``probe_app_ctl`` / ``probe_app_free`` (inspector password, set by the operator step) and as the
faulty ``revenueos_app`` of the scratch cluster.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from urllib.parse import urlsplit, urlunsplit

import pytest

from revenueos_testlib import Db, report_blocked
from security._connected_role import api_check, shared_rule
from security._proc import RUN_ENV, ApiProcess, Outcome, public_pem, synthetic_public_key
from security._scratch import Database, scratch_cluster

pytestmark = [
    pytest.mark.security,
    pytest.mark.boot,
    pytest.mark.S01_SEC_20,
    pytest.mark.S01_SEC_68,
    pytest.mark.requires_env(*RUN_ENV, "REVENUEOS_INSPECTOR_DATABASE_URL"),
]
needs_scratch = pytest.mark.requires_env("REVENUEOS_S02_SCRATCH_CMD", "REVENUEOS_FI_PROJECT")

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
    return _boot_dsn(key_file, _dsn_as(user))


def _boot_dsn(key_file: str, dsn: str) -> Outcome:
    case = {"REVENUEOS_ENV": "test", _key_var(): key_file, "REVENUEOS_APP_DATABASE_URL": dsn}
    with ApiProcess(case) as api:
        return api.wait()


# -- the real app role on the scratch cluster ---------------------------------------------------------
APP = "revenueos_app"
_ROLE = "NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION"
CHAIN_SQL = f"""
CREATE ROLE probe_su NOLOGIN SUPERUSER;
CREATE ROLE probe_bypass NOLOGIN NOSUPERUSER BYPASSRLS;
CREATE ROLE probe_a {_ROLE}; CREATE ROLE probe_b {_ROLE}; CREATE ROLE probe_a_ctl {_ROLE}; CREATE ROLE probe_b_ctl {_ROLE};
CREATE ROLE probe_c {_ROLE};
GRANT probe_su TO probe_b; GRANT probe_b TO probe_a; GRANT probe_b_ctl TO probe_a_ctl; GRANT probe_bypass TO probe_c;
"""


@pytest.fixture(scope="module")
def app_db() -> Iterator[Database]:
    """The S02 schema on the scratch cluster, plus the probe chains (cluster-wide, gone with the cluster)."""
    with scratch_cluster() as scratch:
        db = scratch.new().make_s01().make_s02()
        db.sql(CHAIN_SQL)
        yield db


def _boot_app(key_file: str, db: Database) -> Outcome:
    dsn = db.scratch.ok("dsn", "app", db.name).strip()
    o = _boot_dsn(key_file, dsn)
    assert (urlsplit(dsn).password or "-") not in o.stdout + o.stderr, "process output contains the app password"
    _no_secret_output(o)
    return o


def _role_problems(db: Database) -> list[str]:
    """What the shared startup rules say about ``revenueos_app``, read by the relay role: test code never logs in
    as a role that carries a fault."""
    try:
        from revenueos_persistence.roles import fetch_role_facts, runtime_role_problems
        from sqlalchemy import create_engine
        from sqlalchemy.pool import NullPool
    except ImportError:
        report_blocked("revenueos_persistence is not installed in the test environment")
    engine = create_engine("postgresql+psycopg://", creator=lambda: db.connect("relay"), poolclass=NullPool)
    with engine.connect() as conn:
        return runtime_role_problems(fetch_role_facts(conn, APP), migration_role="revenueos_owner")


def _assert_app_refused(key_file: str, db: Database) -> None:
    o = _boot_app(key_file, db)
    assert not o.booted and o.returncode == REFUSAL_EXIT, f"rc={o.returncode} booted={o.booted} ({o.stderr[-300:]!r})"
    assert not o.port_ever_accepted, "the port accepted a TCP connection before the refusal (H-SEC-1)"
    assert o.refused_checks() == ["db_role"], o.refused_checks()


def _assert_app_boots(key_file: str, db: Database) -> None:
    assert _role_problems(db) == []
    o = _boot_app(key_file, db)
    assert o.booted and o.refused_checks() == [], f"rc={o.returncode} refused={o.refused_checks()} ({o.stderr[-300:]!r})"


@contextmanager
def _fault(db: Database, give: str, take: str) -> Iterator[None]:
    db.sql(give)
    try:
        yield
    finally:
        db.sql(take)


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


@needs_scratch
def test_srq3_indirect_superuser_member_refused_db_role(fi_db: Db, key_file: str, app_db: Database) -> None:
    """Q-100 (SRQ-3): APP URL logs in as probe_app (3-hop member of a SUPERUSER) -> startup refused with exactly
    one ``profile_safety_refused:db_role`` line, exit 3, port never accepted, no secret in the output. Then the same
    3-hop chain on ``revenueos_app`` itself: refused the same way, and ``member_of_superuser`` is among the reasons."""
    test_srq3_chain_is_provisioned_and_not_vacuous(fi_db)
    o = _boot(key_file, "probe_app")
    assert not o.booted, "the API booted with an APP role that indirectly holds SUPERUSER"
    assert o.returncode == REFUSAL_EXIT, f"refusal must exit {REFUSAL_EXIT}, got {o.returncode} (stderr tail {o.stderr[-300:]!r})"
    assert not o.port_ever_accepted, "the port accepted a TCP connection before the refusal (H-SEC-1)"
    assert o.refused_checks() == ["db_role"], f"expected exactly one db_role refusal, got {o.refused_checks()}"
    _no_secret_output(o)
    with _fault(app_db, f"GRANT probe_a TO {APP};", f"REVOKE probe_a FROM {APP};"):
        assert _role_problems(app_db) == ["member_of_superuser", "role_membership"]
        dsn = app_db.scratch.ok("dsn", "app", app_db.name).strip()  # SR-101: both layers, connected as revenueos_app
        assert shared_rule(dsn) == api_check(dsn) == ["member_of_superuser", "role_membership"]
        assert api_check(dsn, without_shared_rule=True) == ["member_of_superuser_or_bypassrls_role"]
        _assert_app_refused(key_file, app_db)


@needs_scratch
def test_srq3_chain_broken_before_superuser_still_refused_any_membership(fi_db: Db, key_file: str, app_db: Database) -> None:
    """Observation of the stricter rule: probe_app_ctl (same 2-hop shape, no superuser at the end) is also
    refused with ``db_role``, exit 3, because the API refuses ANY membership (``role_membership``). If this
    ever boots, the any-membership rule was relaxed and Q-100 (SRQ-3) then rests on ``member_of_superuser`` alone.
    On ``revenueos_app`` the harmless chain gives exactly one reason, ``role_membership``, and is refused."""
    test_srq3_chain_is_provisioned_and_not_vacuous(fi_db)
    o = _boot(key_file, "probe_app_ctl")
    assert not o.booted and o.returncode == REFUSAL_EXIT, f"rc={o.returncode} booted={o.booted}"
    assert o.refused_checks() == ["db_role"], o.refused_checks()
    _no_secret_output(o)
    with _fault(app_db, f"GRANT probe_a_ctl TO {APP};", f"REVOKE probe_a_ctl FROM {APP};"):
        assert _role_problems(app_db) == ["role_membership"]
        _assert_app_refused(key_file, app_db)


@needs_scratch
def test_srq3_control_chain_broken_at_first_link_boots(fi_db: Db, key_file: str, app_db: Database) -> None:
    """Positive control: ``revenueos_app`` with the chain broken at its first link (granted, then revoked; probe_a still
    reaches the superuser) boots (/health/live 200). So the refusal above is caused by the membership chain, not by the
    login, its password or the DSN. Until S02 the control was ``probe_app_free``; that login, just as clean, is now refused,
    because it is not ``revenueos_app`` (S02-SEC-19)."""
    test_srq3_chain_is_provisioned_and_not_vacuous(fi_db)
    with _fault(app_db, f"GRANT probe_a TO {APP};", f"REVOKE probe_a FROM {APP};"):
        pass
    assert app_db.sql("SELECT g.rolname FROM pg_auth_members a JOIN pg_roles g ON g.oid = a.roleid JOIN pg_roles m ON m.oid = a.member "
                      "WHERE m.rolname IN ('probe_a', 'probe_b') ORDER BY 1") == [["probe_b"], ["probe_su"]], "chain itself is gone"
    _assert_app_boots(key_file, app_db)
    dsn = app_db.scratch.ok("dsn", "app", app_db.name).strip()  # SR-101: neither layer has anything against the clean role
    assert api_check(dsn) == api_check(dsn, without_shared_rule=True) == []
    o = _boot(key_file, FREE)
    assert (o.booted, o.returncode, o.refused_checks()) == (False, REFUSAL_EXIT, ["db_role"]), o.stderr[-300:]
    _no_secret_output(o)


@pytest.mark.S02_SEC_19
@pytest.mark.parametrize(
    "login, shared, own",
    [("probe_app", ["member_of_superuser", "role_membership"], ["member_of_superuser_or_bypassrls_role", "not_the_app_role"]),
     ("probe_app_ctl", ["role_membership"], ["not_the_app_role"]),
     (FREE, [], ["not_the_app_role"])],
)
def test_srq3_connected_check_names_the_problem(fi_db: Db, login, shared, own) -> None:
    """SR-101: the check called directly as each probe login. ``probe_app_free`` passes the shared rule, so the
    membership is what the rule refuses; the API's check then refuses it for its name alone."""
    test_srq3_chain_is_provisioned_and_not_vacuous(fi_db)
    dsn = _dsn_as(login)
    assert shared_rule(dsn) == shared
    assert api_check(dsn) == (shared or ["not_the_app_role"])
    assert api_check(dsn, without_shared_rule=True) == own


@pytest.mark.S02_SEC_19
@pytest.mark.requires_env("REVENUEOS_MIGRATION_DATABASE_URL")
def test_table_owner_connected_check_names_the_problem() -> None:
    """SR-101 (S02_SECURITY_REVIEW section 19 point 2): the check called directly as the table owner, on the throwaway
    stack only, with the string that ``fi_stack.sh run`` exports."""
    _throwaway_guard()
    dsn = os.environ["REVENUEOS_MIGRATION_DATABASE_URL"]
    u = urlsplit(dsn)
    if u.hostname != "127.0.0.1" or str(u.port) != os.environ["REVENUEOS_FI_PG_PORT"]:
        report_blocked("SR-101: the owner string does not point at the throwaway project's loopback port")
    assert u.username == "revenueos_owner"
    owner = ["is_migration_role", "owns_databases", "owns_relations", "owns_schemas", "owns_tenant_table"]
    assert shared_rule(dsn) == api_check(dsn) == owner
    assert api_check(dsn, without_shared_rule=True) == ["is_migration_role", "not_the_app_role"]


@needs_scratch
@pytest.mark.S02_SEC_19
@pytest.mark.parametrize(
    "give, take, reasons",
    [pytest.param(f"ALTER ROLE {APP} BYPASSRLS;", f"ALTER ROLE {APP} NOBYPASSRLS;", {"bypassrls"}, id="bypassrls"),
     pytest.param(f"GRANT probe_c TO {APP};", f"REVOKE probe_c FROM {APP};", {"member_of_bypassrls", "role_membership"},
                  id="transitive-member-of-bypassrls"),
     pytest.param(f"GRANT revenueos_owner TO {APP};", f"REVOKE revenueos_owner FROM {APP};",
                  {"member_of_migration_role", "role_membership"}, id="member-of-migration-role"),
     pytest.param(f"ALTER TABLE goals OWNER TO {APP};", "ALTER TABLE goals OWNER TO revenueos_owner;",
                  {"owns_tenant_table", "owns_relations"}, id="owns-tenant-table"),
     pytest.param(f"ALTER ROLE {APP} CREATEROLE;", f"ALTER ROLE {APP} NOCREATEROLE;", {"createrole"}, id="createrole"),
     pytest.param(f"ALTER ROLE {APP} CREATEDB;", f"ALTER ROLE {APP} NOCREATEDB;", {"createdb"}, id="createdb"),
     pytest.param(f"ALTER ROLE {APP} REPLICATION;", f"ALTER ROLE {APP} NOREPLICATION;", {"replication"}, id="replication")],
)
def test_app_role_with_a_fault_is_refused_and_boots_without_it(key_file: str, app_db: Database, give, take, reasons) -> None:
    """S01-SEC-20 (Q-65 (ADR-Q6), §8.2) on the connected role: the right name, one fault at a time."""
    _throwaway_guard()
    with _fault(app_db, give, take):
        assert set(_role_problems(app_db)) == reasons
        _assert_app_refused(key_file, app_db)
    _assert_app_boots(key_file, app_db)


@needs_scratch
@pytest.mark.S02_SEC_19
def test_app_role_with_superuser_attribute_is_named_by_the_rule(app_db: Database) -> None:
    """S01-SEC-20: the rule only, read from the catalog. No process of this suite logs in as a superuser (A-13), so
    the API is not started here."""
    _throwaway_guard()
    with _fault(app_db, f"ALTER ROLE {APP} SUPERUSER;", f"ALTER ROLE {APP} NOSUPERUSER;"):
        assert _role_problems(app_db) == ["superuser"]
    assert _role_problems(app_db) == []
