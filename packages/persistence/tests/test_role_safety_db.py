"""Q-65 (ADR-Q6) + §8.2 role refusals against REAL catalogs, in a THROWAWAY PostgreSQL container.

Why a throwaway container: refusing superuser / BYPASSRLS / membership / ownership needs
roles that carry those properties. Creating them needs a superuser. The developer and gate
databases must never get such roles, the app and the tests never connect as a superuser
(§5.1(4)), and the Q-61 (ADR-Q2) operator step is only for the inspector. So this module starts its
own container (same digest-pinned image as infra/local, data on tmpfs, random loopback port,
random password, ``docker run --rm``) whose first-init hook creates the roles
(``roletest_init/10-throwaway-roles.sh``). The tests then log in over TCP **only as
non-superuser roles**. Superuser roles are NOLOGIN and are evaluated by name from the catalogs
(``fetch_role_facts(conn, role=...)``), so no superuser session is ever opened by a test.

Docker is required. If it is unavailable the module FAILS (never skips).
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Connection, create_engine, pool, text

from revenueos_persistence.roles import (
    UnsafeDatabaseRoleError,
    assert_db_role_safe,
    assert_migration_role_safe,
    fetch_role_facts,
    runtime_role_problems,
)

REPO = Path(__file__).resolve().parents[3]
INIT_DIR = Path(__file__).resolve().parent / "roletest_init"
COMPOSE = REPO / "infra" / "local" / "docker-compose.yml"
MIG = "rt_owner"
# Roles that must never be logged into by this module.
NEVER_LOGIN = frozenset({"rt_bootstrap", "rt_super_grp", "rt_bypass_grp", "rt_mid", "rt_mid2"})


def _pinned_postgres_image() -> str:
    """The digest-pinned image of the infra/local postgres service (single source of truth)."""
    text_ = COMPOSE.read_text(encoding="utf-8")
    m = re.search(r"^\s*postgres:\s*$.*?^\s*image:\s*(\S+@sha256:[0-9a-f]{64})\s*$", text_, re.M | re.S)
    assert m, "infra/local/docker-compose.yml: postgres image is not digest-pinned"
    return m.group(1)


def _docker(*args: str, env: dict[str, str] | None = None, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout, env=env, check=False)


class Throwaway:
    def __init__(self, port: int, password: str) -> None:
        self.port = port
        self._pw = password

    def connect(self, role: str) -> Connection:
        assert role not in NEVER_LOGIN, f"refusing to log in as {role}"
        dsn = f"postgresql+psycopg://{role}:{self._pw}@127.0.0.1:{self.port}/roletest"
        eng = create_engine(dsn, poolclass=pool.NullPool, connect_args={"application_name": "revenueos-roletest"})
        conn = eng.connect()
        # Positive control: never a superuser session.
        assert conn.execute(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")).scalar() is False
        return conn


@pytest.fixture(scope="module")
def throwaway() -> Iterator[Throwaway]:
    if shutil.which("docker") is None:
        pytest.fail("docker is required for the throwaway role-safety database (Q-65 (ADR-Q6) tests)")
    image = _pinned_postgres_image()
    name = f"revenueos-roletest-{uuid.uuid4().hex[:12]}"
    pw = secrets.token_urlsafe(24)
    env = dict(os.environ)
    env["POSTGRES_PASSWORD"] = secrets.token_urlsafe(24)  # bootstrap user; never used by a test
    env["RT_PW"] = pw
    run = _docker(
        "run", "-d", "--rm", "--name", name,
        "--label", "revenueos.purpose=throwaway-roletest",
        "--security-opt", "no-new-privileges:true",
        "--tmpfs", "/var/lib/postgresql/data:rw,size=512m",
        "-p", "127.0.0.1::5432",
        "-e", "POSTGRES_USER=rt_bootstrap", "-e", "POSTGRES_PASSWORD", "-e", "RT_PW",
        "-e", "POSTGRES_DB=postgres",
        "-v", f"{INIT_DIR}:/docker-entrypoint-initdb.d:ro",
        image,
        env=env,
        timeout=300,
    )
    if run.returncode != 0:
        pytest.fail(f"could not start throwaway postgres: {run.stderr.strip()[:400]}")
    try:
        deadline = time.monotonic() + 120
        while True:
            ready = _docker("exec", name, "pg_isready", "-q", "-h", "127.0.0.1", "-d", "roletest", "-U", "rt_app")
            if ready.returncode == 0:
                break
            if time.monotonic() > deadline:
                logs = _docker("logs", "--tail", "30", name)
                pytest.fail(f"throwaway postgres not ready: {logs.stdout[-1500:]}{logs.stderr[-1500:]}")
            time.sleep(0.5)
        port_out = _docker("port", name, "5432/tcp").stdout.strip().splitlines()[0]
        port = int(port_out.rsplit(":", 1)[1])
        yield Throwaway(port, pw)
    finally:
        _docker("rm", "-f", name)


def _problems(t: Throwaway, role: str, migration_role: str = MIG) -> list[str]:
    conn = t.connect(role)
    try:
        with pytest.raises(UnsafeDatabaseRoleError) as ei:
            assert_db_role_safe(conn, migration_role=migration_role)
        assert ei.value.check == "db_role" and ei.value.role == role
        return ei.value.problems
    finally:
        conn.close()


def test_safe_role_is_accepted(throwaway: Throwaway) -> None:
    conn = throwaway.connect("rt_app")
    try:
        facts = assert_db_role_safe(conn, migration_role=MIG)
    finally:
        conn.close()
    assert facts["rolname"] == "rt_app"
    assert facts["member_of"] == [] and facts["owned_tenant_tables"] == []


def test_superuser_refused_evaluated_by_name_without_login(throwaway: Throwaway) -> None:
    """rt_super_grp is SUPERUSER and NOLOGIN: read its catalog facts, never log in as it."""
    conn = throwaway.connect("rt_app")
    try:
        facts = fetch_role_facts(conn, role="rt_super_grp")
    finally:
        conn.close()
    assert facts["rolsuper"] is True
    assert "superuser" in runtime_role_problems(facts, migration_role=MIG)


def test_bypassrls_refused(throwaway: Throwaway) -> None:
    assert "bypassrls" in _problems(throwaway, "rt_bypass")


def test_direct_member_of_superuser_refused(throwaway: Throwaway) -> None:
    probs = _problems(throwaway, "rt_member_super")
    assert "member_of_superuser" in probs and "role_membership" in probs
    assert "superuser" not in probs  # the role itself is not a superuser


def test_transitive_member_of_superuser_refused(throwaway: Throwaway) -> None:
    conn = throwaway.connect("rt_member_super_transitive")
    try:
        facts = fetch_role_facts(conn)
    finally:
        conn.close()
    assert facts["member_of"] == ["rt_mid2", "rt_super_grp"]
    assert facts["member_of_superuser"] == ["rt_super_grp"]
    assert "member_of_superuser" in _problems(throwaway, "rt_member_super_transitive")


def test_direct_member_of_bypassrls_refused(throwaway: Throwaway) -> None:
    probs = _problems(throwaway, "rt_member_bypass")
    assert "member_of_bypassrls" in probs and "bypassrls" not in probs


def test_transitive_member_of_bypassrls_refused(throwaway: Throwaway) -> None:
    conn = throwaway.connect("rt_member_bypass_transitive")
    try:
        facts = fetch_role_facts(conn)
    finally:
        conn.close()
    assert facts["member_of_bypassrls"] == ["rt_bypass_grp"]
    assert "member_of_bypassrls" in _problems(throwaway, "rt_member_bypass_transitive")


def test_owner_of_tenant_table_refused(throwaway: Throwaway) -> None:
    probs = _problems(throwaway, "rt_tbl_owner")
    assert "owns_tenant_table" in probs and "is_migration_role" not in probs


def test_owner_of_non_tenant_table_is_not_tenant_table_owner(throwaway: Throwaway) -> None:
    """Catalog-driven: no tenant_id column and not `tenants` => not a tenant table (still refused
    by the stricter owns_relations rule)."""
    probs = _problems(throwaway, "rt_plain_owner")
    assert "owns_tenant_table" not in probs and "owns_relations" in probs


def test_app_url_resolving_to_migration_role_refused(throwaway: Throwaway) -> None:
    probs = _problems(throwaway, "rt_owner", migration_role="rt_owner")
    assert "is_migration_role" in probs
    assert "owns_tenant_table" in probs and "owns_databases" in probs and "owns_schemas" in probs


def test_member_of_migration_role_refused(throwaway: Throwaway) -> None:
    assert "member_of_migration_role" in _problems(throwaway, "rt_member_of_owner")


def test_set_role_to_migration_role_refused(throwaway: Throwaway) -> None:
    conn = throwaway.connect("rt_member_of_owner")
    try:
        conn.execute(text("SET ROLE rt_owner"))
        with pytest.raises(UnsafeDatabaseRoleError) as ei:
            assert_db_role_safe(conn, migration_role=MIG)
    finally:
        conn.close()
    assert {"set_role_in_effect", "is_migration_role"} <= set(ei.value.problems)


def test_migration_role_check(throwaway: Throwaway) -> None:
    """The owner may own tables; superuser / BYPASSRLS (direct or via membership) is refused."""
    conn = throwaway.connect("rt_owner")
    try:
        assert assert_migration_role_safe(conn)["rolname"] == "rt_owner"
    finally:
        conn.close()
    for role, problem in [
        ("rt_bypass", "bypassrls"),
        ("rt_member_super_transitive", "member_of_superuser"),
        ("rt_member_bypass_transitive", "member_of_bypassrls"),
    ]:
        conn = throwaway.connect(role)
        try:
            with pytest.raises(UnsafeDatabaseRoleError) as ei:
                assert_migration_role_safe(conn)
        finally:
            conn.close()
        assert problem in ei.value.problems, role
