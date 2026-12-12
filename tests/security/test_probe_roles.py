"""S01-SEC-82 (Q-84 (PROBE-01), S01-ratified §8.4; Q-61 (ADR-Q2); A-13): probe-role lifecycle.

Probe roles exist only for the Q-65 (ADR-Q6) transitive-membership boot case (S01-SEC-20(e)). Rules:
prefix ``probe_``; ``revenueos_test`` only; created by the Q-61 (ADR-Q2) operator step
(``tests/fixtures/create_probe_roles.sh``, superuser over the container's Unix socket, outside the
test process); dropped in teardown (``create_probe_roles.sh --run -- CMD`` drops them in an EXIT
trap, even when CMD fails, and verifies that 0 ``probe_`` roles remain).

What runs where:
  * (1)-(3) need the provisioned roles and the read-only inspector (the suite never connects as the
    superuser or as a probe role). Not provisioned -> BLOCKED (dev: skip; gate mode: FAIL, SR-06).
  * (4) and the teardown logic run the fixture with a STUB ``docker`` first on PATH, so no
    container, database or superuser is ever reached from the test process.
  * (5) "0 probe_ roles after teardown" is necessarily checked after the session ends: the
    ``--run`` wrapper prints ``probe_roles_remaining=<n>`` and exits non-zero unless n == 0
    (recorded in docs/evidence/S01_TEST_PLAN.md); this file proves the wrapper fails when n != 0
    and drops after a failing command.
  * (6) is a read-only repository scan.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

from revenueos_testlib import Db, report_blocked

pytestmark = [pytest.mark.security, pytest.mark.S01_SEC_82]

REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests" / "fixtures" / "create_probe_roles.sh"
PROBE_NAME = re.compile(r"^probe_[a-z0-9_]+$")
EXPECTED = {"probe_mid", "probe_member"}


# ---------------------------------------------------------------------------
# static: the fixture creates only probe_ names
# ---------------------------------------------------------------------------
def test_fixture_creates_only_probe_names() -> None:
    """(1) static half: every role the fixture creates, alters or drops is named ^probe_[a-z0-9_]+$
    and the set is exactly {probe_mid, probe_member}; no legacy revenueos_qa_probe_* name remains."""
    text = FIXTURE.read_text()
    sql_names = set(re.findall(r"\b(?:CREATE|ALTER|DROP)\s+ROLE\s+(?:IF\s+EXISTS\s+)?(\w+)", text, re.I))
    sql_names -= {"WITH"}
    assert sql_names == EXPECTED, sql_names
    assert all(PROBE_NAME.match(n) for n in sql_names), sql_names
    assert "revenueos_qa_probe" not in text


# ---------------------------------------------------------------------------
# (1)-(3): provisioned roles, via the inspector
# ---------------------------------------------------------------------------
def _dbs() -> dict[str, str]:
    return {
        "test": (os.environ.get("REVENUEOS_TEST_DB") or "revenueos_test").strip(),
        "main": (os.environ.get("REVENUEOS_DB") or "revenueos").strip(),
        "postgres": "postgres",
    }


@pytest.fixture
def probes(inspector: Db) -> dict[str, tuple]:
    rows = inspector.query(
        "SELECT rolname, rolsuper, rolbypassrls, rolcreatedb, rolcreaterole, rolreplication, rolcanlogin, oid "
        "FROM pg_roles WHERE rolname LIKE %s OR rolname ILIKE %s",
        ("probe\\_%", "%probe%"),
    )
    if not rows:
        report_blocked("probe roles not provisioned (operator step: tests/fixtures/create_probe_roles.sh --run -- <pytest>)")
    return {r[0]: r[1:] for r in rows}


@pytest.mark.requires_env("REVENUEOS_INSPECTOR_DATABASE_URL")
def test_probe_roles_names_and_attributes(probes, inspector: Db) -> None:
    """(1), (2): the probe roles are exactly {probe_mid, probe_member} (every role whose name contains
    'probe' matches ^probe_), each NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;
    only probe_member can log in; CONNECT only on the test database; no membership path to a
    superuser; probe_member reaches a BYPASSRLS role in 2 hops (so S01-SEC-20(e) is not vacuous)."""
    assert set(probes) == EXPECTED, f"unexpected probe roles: {sorted(set(probes) ^ EXPECTED)}"
    for name, (sup, bypass, createdb, createrole, repl, login, _oid) in probes.items():
        assert PROBE_NAME.match(name), name
        assert (sup, bypass, createdb, createrole, repl) == (False,) * 5, f"{name} has a special attribute"
        assert login is (name == "probe_member"), f"{name}: rolcanlogin={login}"
    dbs = _dbs()
    for name in EXPECTED:
        got = {
            label: inspector.scalar("SELECT has_database_privilege(%s, %s, 'CONNECT')", (name, db))
            for label, db in dbs.items()
        }
        assert got["main"] is False and got["postgres"] is False, f"{name} may CONNECT outside the test DB: {got}"
        if name == "probe_member":
            assert got["test"] is True, f"probe_member cannot CONNECT to {dbs['test']}: {got}"
    up = """
        WITH RECURSIVE up(oid, depth) AS (
            SELECT m.roleid, 1 FROM pg_auth_members m WHERE m.member = (SELECT oid FROM pg_roles WHERE rolname = %s)
            UNION SELECT m.roleid, up.depth + 1 FROM pg_auth_members m JOIN up ON m.member = up.oid WHERE up.depth < 10)
        SELECT coalesce(bool_or(r.rolsuper), false), coalesce(bool_or(r.rolbypassrls AND up.depth = 2), false)
          FROM up JOIN pg_roles r ON r.oid = up.oid
    """
    for name in EXPECTED:
        to_super, bypass_2hop = inspector.query(up, (name,))[0]
        assert to_super is False, f"{name} has a membership path to a superuser role"
        if name == "probe_member":
            assert bypass_2hop is True, "probe_member is not a 2-hop member of a BYPASSRLS role"


@pytest.mark.requires_env("REVENUEOS_INSPECTOR_DATABASE_URL")
def test_probe_roles_own_nothing_and_have_no_direct_grants(probes, inspector: Db) -> None:
    """(3): 0 owned objects (relations, schemas, functions, types, databases) and 0 direct ACL entries
    (tables, schemas, default ACLs) for any probe_ role in the test database."""
    probe_oids = "(SELECT oid FROM pg_roles WHERE rolname LIKE 'probe\\_%%')"  # %% : psycopg placeholder escape
    owned = {
        "pg_class": f"SELECT count(*) FROM pg_class WHERE relowner IN {probe_oids}",
        "pg_namespace": f"SELECT count(*) FROM pg_namespace WHERE nspowner IN {probe_oids}",
        "pg_proc": f"SELECT count(*) FROM pg_proc WHERE proowner IN {probe_oids}",
        "pg_type": f"SELECT count(*) FROM pg_type WHERE typowner IN {probe_oids}",
        "pg_database": f"SELECT count(*) FROM pg_database WHERE datdba IN {probe_oids}",
        "relacl": f"SELECT count(*) FROM pg_class c, aclexplode(c.relacl) a WHERE a.grantee IN {probe_oids}",
        "nspacl": f"SELECT count(*) FROM pg_namespace n, aclexplode(n.nspacl) a WHERE a.grantee IN {probe_oids}",
        "default_acl": f"SELECT count(*) FROM pg_default_acl WHERE defaclrole IN {probe_oids}",
    }
    got = {k: inspector.scalar(q, ()) for k, q in owned.items()}
    assert all(v == 0 for v in got.values()), got


# ---------------------------------------------------------------------------
# (4) refusals and the teardown wrapper, with docker stubbed
# ---------------------------------------------------------------------------
STUB = """#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG"
cat > /dev/null
case "$*" in *ACTION=drop*) echo "probe_roles_remaining=${STUB_REMAINING:-0}" ;; esac
exit 0
"""


def _run_fixture(tmp_path: Path, *args: str, **env_over: str) -> tuple[subprocess.CompletedProcess, list[str]]:
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    stub = bindir / "docker"
    stub.write_text(STUB)
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    log = tmp_path / "docker.log"
    log.write_text("")
    env = {
        "PATH": f"{bindir}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "STUB_LOG": str(log),
        "REVENUEOS_INSPECTOR_PASSWORD": "example-probe-placeholder",  # docker is stubbed: never sent anywhere
        "REVENUEOS_ENV": "test",
        "REVENUEOS_DB": "revenueos",
        "REVENUEOS_TEST_DB": "revenueos_test",
    }
    for k, v in env_over.items():
        if v is None:
            env.pop(k, None)
        else:
            env[k] = v
    r = subprocess.run(["bash", str(FIXTURE), *args], cwd=REPO, env=env, capture_output=True, text=True, timeout=60)
    return r, [ln for ln in log.read_text().splitlines() if ln.strip()]


@pytest.mark.parametrize(
    "override",
    [
        {"REVENUEOS_ENV": "production"},
        {"REVENUEOS_ENV": "staging"},
        {"REVENUEOS_ENV": "pilot"},
        {"REVENUEOS_ENV": "ci"},
        {"REVENUEOS_ENV": "Test"},
        {"PGHOST": "127.0.0.1"},
        {"PGHOST": "db.example.invalid"},
        {"REVENUEOS_TEST_DB": "revenueos"},
        {"REVENUEOS_TEST_DB": "postgres"},
    ],
    ids=lambda o: "-".join(f"{k}={v}" for k, v in o.items()),
)
@pytest.mark.parametrize("mode", [(), ("--run", "--", "true")], ids=["create", "run"])
def test_fixture_refuses_outside_local_test(tmp_path: Path, override: dict, mode: tuple) -> None:
    """(4): REVENUEOS_ENV other than local/test, a TCP PGHOST, or a non-test database -> exit != 0
    and docker is never invoked (nothing created)."""
    r, calls = _run_fixture(tmp_path, *mode, **override)
    assert r.returncode != 0, r.stdout + r.stderr
    assert "refusing" in r.stderr, r.stderr
    assert calls == [], f"docker was invoked despite the refusal: {calls}"


def test_run_mode_drops_even_when_the_command_fails(tmp_path: Path) -> None:
    """Teardown: ``--run -- false`` creates, runs the failing command, then still drops; the exit
    status is the command's (1)."""
    r, calls = _run_fixture(tmp_path, "--run", "--", "false")
    assert r.returncode == 1, r.stdout + r.stderr
    actions = [("drop" if "ACTION=drop" in c else "create" if "ACTION=create" in c else "?") for c in calls]
    assert actions == ["create", "drop"], calls
    assert "probe_roles_remaining=0" in r.stdout


def test_run_mode_fails_when_probe_roles_remain(tmp_path: Path) -> None:
    """(5) enforcement: if the post-drop count is not 0 the wrapper fails, even when the command passed."""
    r, calls = _run_fixture(tmp_path, "--run", "--", "true", STUB_REMAINING="1")
    assert r.returncode != 0, r.stdout + r.stderr
    assert "probe_ roles remain" in r.stderr
    assert any("ACTION=drop" in c for c in calls)


def test_run_mode_passes_command_status_through(tmp_path: Path) -> None:
    r, calls = _run_fixture(tmp_path, "--run", "--", "bash", "-c", "exit 0")
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(calls) == 2


# ---------------------------------------------------------------------------
# (6) the probe roles never leave tests/
# ---------------------------------------------------------------------------
def test_probe_names_not_outside_tests() -> None:
    """(6): no ``create_probe_roles`` or ``probe_`` in migrations, infra/local/db/init/, apps/api or
    any Dockerfile (tracked and untracked, non-ignored files)."""
    out = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        check=True,
        capture_output=True,
    ).stdout.decode()
    offenders = []
    for rel in sorted({p for p in out.split("\0") if p}):
        if rel.startswith("tests/"):
            continue
        in_scope = (
            "/migrations/" in f"/{rel}"
            or rel.startswith("infra/local/db/init/")
            or rel.startswith("apps/api/")
            or Path(rel).name.startswith("Dockerfile")
        )
        path = REPO / rel
        if not in_scope or not path.is_file() or "__pycache__" in rel:
            continue
        text = path.read_text(errors="replace")
        if "create_probe_roles" in text or re.search(r"probe_", text, re.I):
            offenders.append(rel)
    assert not offenders, f"probe role references outside tests/: {offenders}"
