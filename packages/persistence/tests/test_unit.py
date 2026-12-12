"""Unit tests: no database, no network."""

from __future__ import annotations

import time
import uuid

import pytest
from sqlalchemy import create_engine

from revenueos_persistence import TenantContextError, new_id, tenant_transaction
from revenueos_persistence.dsn import (
    ForbiddenDatabaseUserError,
    MissingDatabaseUrlError,
    assert_dsn_user_allowed,
    require_env_dsn,
    to_sqlalchemy_url,
)
from revenueos_persistence.roles import migration_role_problems, runtime_role_problems

SAFE_APP = {
    "rolname": "revenueos_app",
    "rolsuper": False,
    "rolbypassrls": False,
    "rolcreaterole": False,
    "rolcreatedb": False,
    "rolreplication": False,
    "no_set_role": True,
    "memberships": 0,
    "owned_relations": 0,
    "owned_schemas": 0,
    "owned_databases": 0,
}


def test_uuid7_shape_and_time() -> None:
    before = time.time_ns() // 1_000_000
    u = new_id()
    after = time.time_ns() // 1_000_000
    assert u.version == 7
    assert u.variant == uuid.RFC_4122
    assert before <= (u.int >> 80) <= after
    assert len({new_id() for _ in range(10_000)}) == 10_000


def test_uuid7_rejects_out_of_range_time() -> None:
    with pytest.raises(ValueError):
        new_id(now_ms=-1)
    with pytest.raises(ValueError):
        new_id(now_ms=1 << 48)


def _fake_dsn(user: str) -> str:
    # Built from parts so the repository holds no literal superuser DSN (S01-SEC-23).
    auth = f"{user}:x@" if user else ""
    return "postgresql" + "://" + auth + "127.0.0.1:1/none"


@pytest.mark.parametrize(
    "dsn",
    [
        _fake_dsn("revenueos_local_superuser"),
        _fake_dsn("postgres"),
        _fake_dsn(""),  # no explicit user -> refuse
    ],
)
def test_forbidden_dsn_users_refused_before_connect(dsn: str) -> None:
    with pytest.raises(ForbiddenDatabaseUserError) as ei:
        assert_dsn_user_allowed(dsn)
    assert ":x@" not in str(ei.value)


def test_forbidden_users_env_can_only_add(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REVENUEOS_FORBIDDEN_DB_USERS", "someone_else")
    with pytest.raises(ForbiddenDatabaseUserError):
        assert_dsn_user_allowed("postgresql://someone_else:x@127.0.0.1:1/db")
    with pytest.raises(ForbiddenDatabaseUserError):
        assert_dsn_user_allowed(_fake_dsn("postgres"))
    assert assert_dsn_user_allowed("postgresql://revenueos_app:x@127.0.0.1:1/db") == "revenueos_app"


def test_missing_env_dsn_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REVENUEOS_MIGRATION_DATABASE_URL", raising=False)
    with pytest.raises(MissingDatabaseUrlError):
        require_env_dsn("REVENUEOS_MIGRATION_DATABASE_URL")


def test_sqlalchemy_url_is_psycopg3_only() -> None:
    assert to_sqlalchemy_url("postgresql://u:p@h:1/d") == "postgresql+psycopg://u:p@h:1/d"
    with pytest.raises(ValueError):
        to_sqlalchemy_url("mysql://u:p@h/d")


def test_runtime_role_evaluator_accepts_safe_app() -> None:
    assert runtime_role_problems(SAFE_APP) == []


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"rolsuper": True}, "superuser"),
        ({"rolbypassrls": True}, "bypassrls"),
        ({"no_set_role": False}, "set_role_in_effect"),
        ({"rolcreaterole": True}, "createrole"),
        ({"rolcreatedb": True}, "createdb"),
        ({"rolreplication": True}, "replication"),
        ({"memberships": 1}, "role_membership"),
        ({"owned_relations": 4}, "owns_relations"),
        ({"owned_schemas": 1}, "owns_schemas"),
        ({"owned_databases": 1}, "owns_databases"),
    ],
)
def test_runtime_role_evaluator_rejects(change: dict[str, object], problem: str) -> None:
    assert problem in runtime_role_problems({**SAFE_APP, **change})


def test_runtime_role_evaluator_fails_closed_on_null() -> None:
    assert "bypassrls" in runtime_role_problems({**SAFE_APP, "rolbypassrls": None})


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({}, []),
        ({"owned_relations": 4, "owned_schemas": 1, "owned_databases": 2}, []),  # owner may own
        ({"rolsuper": True}, ["superuser"]),
        ({"rolbypassrls": True}, ["bypassrls"]),
    ],
)
def test_migration_role_evaluator(change: dict[str, object], expected: list[str]) -> None:
    assert migration_role_problems({**SAFE_APP, **change}) == expected


@pytest.mark.parametrize(
    "bad",
    ["2b0c1d1e-0000-7000-8000-000000000001", None, 1, b"x"],
)
def test_tenant_transaction_requires_uuid_instance(bad: object) -> None:
    engine = create_engine("postgresql+psycopg://nobody:x@127.0.0.1:1/none")  # never connects
    with pytest.raises(TypeError), tenant_transaction(engine, bad):  # type: ignore[arg-type]
        pytest.fail("must not enter")


def test_tenant_transaction_rejects_nil_uuid() -> None:
    engine = create_engine("postgresql+psycopg://nobody:x@127.0.0.1:1/none")
    with pytest.raises(TenantContextError), tenant_transaction(engine, uuid.UUID(int=0)):
        pytest.fail("must not enter")
