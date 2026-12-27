"""Unit tests: no database, no network."""

from __future__ import annotations

import os
import subprocess
import time
import uuid
from pathlib import Path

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
from revenueos_persistence.roles import (
    UnsafeDatabaseRoleError,
    assert_db_role_safe,
    migration_role_problems,
    privilege_target_problems,
    resolve_migration_role,
    runtime_role_problems,
)

SAFE_APP = {
    "rolname": "revenueos_app",
    "rolsuper": False,
    "rolbypassrls": False,
    "rolcreaterole": False,
    "rolcreatedb": False,
    "rolreplication": False,
    "no_set_role": True,
    "memberships": 0,
    "members": 0,
    "member_of": [],
    "member_of_superuser": [],
    "member_of_bypassrls": [],
    "owned_relations": 0,
    "owned_tenant_tables": [],
    "owned_schemas": 0,
    "owned_databases": 0,
}
MIG = "revenueos_owner"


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
    auth = f"{user}:example-x@" if user else ""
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
    assert "example-x" not in str(ei.value)


def test_forbidden_users_env_can_only_add(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REVENUEOS_FORBIDDEN_DB_USERS", "someone_else")
    with pytest.raises(ForbiddenDatabaseUserError):
        assert_dsn_user_allowed("postgresql://someone_else:example-x@127.0.0.1:1/db")
    with pytest.raises(ForbiddenDatabaseUserError):
        assert_dsn_user_allowed(_fake_dsn("postgres"))
    assert assert_dsn_user_allowed("postgresql://revenueos_app:example-x@127.0.0.1:1/db") == "revenueos_app"


def test_missing_env_dsn_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REVENUEOS_MIGRATION_DATABASE_URL", raising=False)
    with pytest.raises(MissingDatabaseUrlError):
        require_env_dsn("REVENUEOS_MIGRATION_DATABASE_URL")


def test_sqlalchemy_url_is_psycopg3_only() -> None:
    assert to_sqlalchemy_url("postgresql://u:example-p@h:1/d") == "postgresql+psycopg://u:example-p@h:1/d"
    with pytest.raises(ValueError):
        to_sqlalchemy_url("mysql://u:p@h/d")


def test_runtime_role_evaluator_accepts_safe_app() -> None:
    assert runtime_role_problems(SAFE_APP, migration_role=MIG) == []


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
        # Q-65 (ADR-Q6): transitive membership of superuser / BYPASSRLS roles; tenant-table ownership
        ({"member_of": ["grp"], "member_of_superuser": ["grp"], "memberships": 1}, "member_of_superuser"),
        ({"member_of": ["a", "b"], "member_of_bypassrls": ["b"], "memberships": 1}, "member_of_bypassrls"),
        ({"owned_tenant_tables": ["public.goals"], "owned_relations": 1}, "owns_tenant_table"),
        # §8.2: APP URL resolving to the migration role, or able to become it
        ({"rolname": MIG}, "is_migration_role"),
        ({"member_of": [MIG], "memberships": 1}, "member_of_migration_role"),
    ],
)
def test_runtime_role_evaluator_rejects(change: dict[str, object], problem: str) -> None:
    assert problem in runtime_role_problems({**SAFE_APP, **change}, migration_role=MIG)


@pytest.mark.parametrize(
    "key", [k for k in SAFE_APP if k != "members"],
)
def test_runtime_role_evaluator_fails_closed_on_missing_or_null(key: str) -> None:
    assert runtime_role_problems({**SAFE_APP, key: None}, migration_role=MIG) != []
    assert runtime_role_problems({k: v for k, v in SAFE_APP.items() if k != key}, migration_role=MIG) != []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({}, []),
        ({"rolsuper": True}, ["target_superuser"]),
        ({"rolbypassrls": True}, ["target_bypassrls"]),
        ({"rolname": MIG}, ["target_is_migration_role"]),
        ({"memberships": 1, "member_of": ["grp"]}, ["role_membership"]),
        ({"memberships": 1, "member_of": ["a", MIG]}, ["member_of_migration_role", "role_membership"]),
        ({"memberships": 1, "member_of": ["a"], "member_of_superuser": ["a"]}, ["member_of_superuser", "role_membership"]),
        ({"memberships": 1, "member_of": ["a"], "member_of_bypassrls": ["a"]}, ["member_of_bypassrls", "role_membership"]),
        # S02-T16: the rest of the start check, and members of the role
        ({"rolreplication": True}, ["replication"]),
        ({"rolcreaterole": True}, ["createrole"]),
        ({"rolcreatedb": True}, ["createdb"]),
        ({"owned_tenant_tables": ["public.goals"], "owned_relations": 1}, ["owns_tenant_table", "owns_relations"]),
        ({"owned_schemas": 1}, ["owns_schemas"]),
        ({"owned_databases": 1}, ["owns_databases"]),
        ({"members": 1}, ["has_members"]),
    ],
)
def test_privilege_target_evaluator(change: dict[str, object], expected: list[str]) -> None:
    assert privilege_target_problems({**SAFE_APP, **change}, migration_role=MIG) == expected


def test_a_member_of_the_role_does_not_stop_its_start_check() -> None:
    assert runtime_role_problems({**SAFE_APP, "members": 1}, migration_role=MIG) == []


@pytest.mark.parametrize("key", SAFE_APP)
def test_privilege_target_evaluator_fails_closed_on_missing_or_null(key: str) -> None:
    assert privilege_target_problems({**SAFE_APP, key: None}, migration_role=MIG) != []
    assert privilege_target_problems({k: v for k, v in SAFE_APP.items() if k != key}, migration_role=MIG) != []


@pytest.mark.parametrize("bad", ["", "Revenueos_Owner", "x; drop role y", "a" * 64, None])
def test_runtime_role_evaluator_rejects_bad_migration_role(bad: object) -> None:
    with pytest.raises(UnsafeDatabaseRoleError) as ei:
        runtime_role_problems(SAFE_APP, migration_role=bad)  # type: ignore[arg-type]
    assert ei.value.problems == ["migration_role_invalid"]


def test_assert_db_role_safe_migration_role_is_keyword_only_and_required() -> None:
    engine = create_engine("postgresql+psycopg://nobody:example-x@127.0.0.1:1/none")  # never connects
    with pytest.raises(TypeError):
        assert_db_role_safe(engine.connect)  # type: ignore[call-arg, arg-type]
    with pytest.raises(UnsafeDatabaseRoleError):  # validated before any query
        assert_db_role_safe(None, migration_role="no good")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, "revenueos_owner"),
        ({"REVENUEOS_MIGRATION_DB_ROLE": "custom_owner"}, "custom_owner"),
        ({"REVENUEOS_MIGRATION_DATABASE_URL": "postgresql://dsn_owner:example-pw@127.0.0.1:1/x"}, "dsn_owner"),
        (
            {
                "REVENUEOS_MIGRATION_DB_ROLE": "same_owner",
                "REVENUEOS_MIGRATION_DATABASE_URL": "postgresql://same_owner:example-pw@127.0.0.1:1/x",
            },
            "same_owner",
        ),
    ],
)
def test_resolve_migration_role(env: dict[str, str], expected: str) -> None:
    assert resolve_migration_role(env) == expected


@pytest.mark.parametrize(
    ("env", "problem"),
    [
        (
            {
                "REVENUEOS_MIGRATION_DB_ROLE": "one_owner",
                "REVENUEOS_MIGRATION_DATABASE_URL": "postgresql://other_owner:example-pw@127.0.0.1:1/x",
            },
            "migration_role_conflict",
        ),
        ({"REVENUEOS_MIGRATION_DB_ROLE": "Bad-Name"}, "migration_role_invalid"),
        ({"REVENUEOS_MIGRATION_DATABASE_URL": "postgresql://127.0.0.1:1/x"}, "migration_role_invalid"),
        ({"REVENUEOS_MIGRATION_DATABASE_URL": "mysql://u:example-pw@h/x"}, "migration_role_invalid"),
    ],
)
def test_resolve_migration_role_fails_closed(env: dict[str, str], problem: str) -> None:
    with pytest.raises(UnsafeDatabaseRoleError) as ei:
        resolve_migration_role(env)
    assert ei.value.problems == [problem]
    assert "example-pw" not in str(ei.value)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({}, []),
        ({"owned_relations": 4, "owned_schemas": 1, "owned_databases": 2}, []),  # owner may own
        ({"rolsuper": True}, ["superuser"]),
        ({"rolbypassrls": True}, ["bypassrls"]),
        ({"member_of": ["g"], "member_of_superuser": ["g"]}, ["member_of_superuser"]),
        ({"member_of": ["g"], "member_of_bypassrls": ["g"]}, ["member_of_bypassrls"]),
    ],
)
def test_migration_role_evaluator(change: dict[str, object], expected: list[str]) -> None:
    assert migration_role_problems({**SAFE_APP, **change}) == expected


@pytest.mark.parametrize(
    "bad",
    ["2b0c1d1e-0000-7000-8000-000000000001", None, 1, b"x"],
)
def test_tenant_transaction_requires_uuid_instance(bad: object) -> None:
    engine = create_engine("postgresql+psycopg://nobody:example-x@127.0.0.1:1/none")  # never connects
    with pytest.raises(TypeError), tenant_transaction(engine, bad):  # type: ignore[arg-type]
        pytest.fail("must not enter")


def test_tenant_transaction_rejects_nil_uuid() -> None:
    engine = create_engine("postgresql+psycopg://nobody:example-x@127.0.0.1:1/none")
    with pytest.raises(TenantContextError), tenant_transaction(engine, uuid.UUID(int=0)):
        pytest.fail("must not enter")


# ---- held-event limit and relay settings (SR-85) ------------------------------------------


def test_default_relay_settings_fit_the_held_event_limit() -> None:
    from revenueos_persistence.held_events import HELD_EVENT_LIMIT_SECONDS, assert_limit_covers_settings

    assert HELD_EVENT_LIMIT_SECONDS == 3600
    assert_limit_covers_settings(max_attempts=8, lease_seconds=60, backoff_cap_seconds=300)  # 48 minutes
    assert_limit_covers_settings(max_attempts=10, lease_seconds=60, backoff_cap_seconds=300)  # exactly 1 hour


@pytest.mark.parametrize(
    "settings",
    [
        {"max_attempts": 11, "lease_seconds": 60, "backoff_cap_seconds": 300},
        {"max_attempts": 8, "lease_seconds": 60, "backoff_cap_seconds": 300, "limit_seconds": 2879},
        {"max_attempts": 1, "lease_seconds": 301, "backoff_cap_seconds": 300},
        {"max_attempts": 1, "lease_seconds": 60, "backoff_cap_seconds": 301},
        {"max_attempts": 0, "lease_seconds": 60, "backoff_cap_seconds": 300},
    ],
)
def test_relay_settings_outside_the_limit_or_policy_refuse(settings: dict[str, int]) -> None:
    from revenueos_persistence.held_events import HeldEventSettingsError, assert_limit_covers_settings

    with pytest.raises(HeldEventSettingsError):
        assert_limit_covers_settings(**settings)


# ---- which process gets which connection string (S03-ratified section 2) ------------------------

LOCAL = Path(__file__).resolve().parents[3] / "infra" / "local"


def _names_given(*args: str) -> tuple[int, set[str], str]:
    """Names of the URL and password variables that run-with-env.sh gives a command, from the example file."""
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("REVENUEOS_", "COMPOSE_", "POSTGRES_"))}
    env = clean | {"REVENUEOS_COMPOSE_ENV_FILE": str(LOCAL / ".env.example")}
    r = subprocess.run([str(LOCAL / "run-with-env.sh"), *args, "--", "env"], env=env, capture_output=True, text=True, check=False)
    names = {line.split("=", 1)[0] for line in r.stdout.splitlines()}
    return r.returncode, {n for n in names if n.endswith(("DATABASE_URL", "PASSWORD", "OPERATOR_DB"))}, r.stderr


def test_monitor_string_is_given_alone() -> None:
    assert _names_given("--dsns", "monitor")[:2] == (0, {"REVENUEOS_MONITOR_DATABASE_URL"})
    for other in ("app", "migration", "relay", "purge", "s02-operator", "s03-operator"):
        code, names, stderr = _names_given("--dsns", f"monitor,{other}")
        assert code == 2 and names == set() and "--dsns monitor goes alone" in stderr, other


def test_s03_operator_step_gets_no_string() -> None:
    assert _names_given("--dsns", "s03-operator")[:2] == (0, {"REVENUEOS_MONITOR_PASSWORD", "REVENUEOS_OPERATOR_DB"})
    for others in ("none", "app", "relay,app", "purge", "s02-operator"):
        assert not any("MONITOR" in n for n in _names_given("--dsns", others)[1]), others
