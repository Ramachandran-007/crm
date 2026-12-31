"""Startup checks (design 1.6 and 10.2). Everything here refuses; nothing repairs."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Collection, Mapping
from uuid import UUID

import sqlalchemy.exc as sa_exc
from sqlalchemy import Connection, Engine, text

from revenueos_contracts import SPEND_WINDOW_TZ, SpendWindowZoneError, load_spend_window_zone
from revenueos_contracts.columns import WORKFLOW_STARTER_CONSUMER
from revenueos_persistence import UnsafeDatabaseRoleError, assert_db_role_safe, resolve_migration_role
from revenueos_persistence.dsn import ForbiddenDatabaseUserError, assert_dsn_user_allowed
from revenueos_persistence.role_catalog import LOCK_RIGHTS_MISSING, lock_rights_differences, role_differences

from .config import (
    FAULT_EVENT_ENV,
    FAULT_INJECT_ENV,
    KNOWN_PROFILES,
    LOCAL_TEST_PROFILES,
    SPEND_WINDOW_TZ_ENV,
    TEST_ONLY_ENV,
    ConfigError,
    Process,
    provider_setting,
    resolve_profile,
    temporal_address,
)
from .db import is_transient

log = logging.getLogger("revenueos_workers.startup")


class SafetyError(RuntimeError):
    """The process must not start. ``check`` is a fixed name and is all that is printed."""

    def __init__(self, check: str) -> None:
        self.check = check
        super().__init__(check)


class DatabaseUnavailable(RuntimeError):
    """PostgreSQL gave no usable connection."""


def check_environment(env: Mapping[str, str], process: Process) -> str:
    """Every check that needs only the environment, without I/O and before anything else. Returns the profile."""
    profile = resolve_profile(env)
    if profile not in KNOWN_PROFILES:
        raise SafetyError("unknown_profile")
    if process.local_only and profile not in LOCAL_TEST_PROFILES:
        raise SafetyError("non_local_profile")
    if any(v.startswith("REVENUEOS_") and v.endswith("DATABASE_URL") and v not in process.dsns for v in env):
        raise SafetyError("other_role_url")
    if (setting := provider_setting(env)) is not None:
        raise ConfigError(setting)
    if any(v in env for v in TEST_ONLY_ENV) and profile != "test":
        raise SafetyError("fault_inject")
    if FAULT_INJECT_ENV in env and env[FAULT_INJECT_ENV] not in process.fault_points:
        raise SafetyError("fault_inject")
    if FAULT_EVENT_ENV in env:
        try:
            UUID(env[FAULT_EVENT_ENV])
        except ValueError:
            raise SafetyError("fault_inject") from None
        if FAULT_INJECT_ENV not in env:
            raise SafetyError("fault_inject")
    if process.temporal:
        temporal_address(env)
    return profile


def spend_window_tz(env: Mapping[str, str]) -> str:
    """As in the API, and with its name for the check: unset means the default, an empty value is refused."""
    name = env.get(SPEND_WINDOW_TZ_ENV, SPEND_WINDOW_TZ)
    try:
        load_spend_window_zone(name)
    except SpendWindowZoneError:
        raise SafetyError("spend_window_tz") from None
    return name


def check_consumers(names: Collection[str]) -> None:
    """The receipt proves one consumer, so there must be exactly the live one (SR-84, S03 design 2.2)."""
    if list(names) != [WORKFLOW_STARTER_CONSUMER]:
        raise SafetyError("consumers")


def check_dsn_user(var: str, dsn: str, role: str) -> None:
    """Before any connection: the string names the expected role."""
    try:
        user = assert_dsn_user_allowed(dsn)
    except ForbiddenDatabaseUserError:
        raise SafetyError("db_role") from None
    except ValueError:
        raise ConfigError(var) from None
    if user != role:
        raise SafetyError("db_role")


def _check_role(conn: Connection, role: str, env: Mapping[str, str]) -> None:
    try:
        facts = assert_db_role_safe(conn, migration_role=resolve_migration_role(env))
    except UnsafeDatabaseRoleError:
        raise SafetyError("db_role") from None
    if facts["rolname"] != role:
        raise SafetyError("db_role")
    differences = role_differences(conn, role)
    if differences:  # the names are in the catalog test; here the number is enough
        log.error("role differs from the catalog", extra={"event": "startup_check", "check": "db_role",
                                                          "count": len(differences)})
        if lock_rights_differences(conn):  # the newer code on a database without the newer rights: say what is missing
            log.error(LOCK_RIGHTS_MISSING, extra={"event": "startup_check", "check": "db_role"})
        raise SafetyError("db_role")


def check_role(
    engine: Engine, role: str, env: Mapping[str, str], *, wait_s: float, stopped: Callable[[], bool] = lambda: False
) -> None:
    """Connect, waiting up to ``wait_s`` for PostgreSQL, and check the role. A refusal is final."""
    deadline = time.monotonic() + wait_s
    while True:
        try:
            with engine.connect() as conn:
                _check_role(conn, role, env)
                conn.rollback()
            return
        except sa_exc.SQLAlchemyError as exc:
            if not is_transient(exc):
                raise
            if stopped() or time.monotonic() >= deadline:
                raise DatabaseUnavailable from None
            time.sleep(0.5)


_WHERE_AM_I = text(
    "SELECT pg_postmaster_start_time(), (SELECT oid FROM pg_database WHERE datname = current_database())"
)


def check_same_database(first: Engine, second: Engine) -> None:
    """Two databases would make every event look missing to the dispatcher, and so rejected."""
    seen = []
    for engine in (first, second):
        with engine.connect() as conn:
            seen.append(tuple(conn.execute(_WHERE_AM_I).one()))
            conn.rollback()
    if seen[0] != seen[1]:
        raise SafetyError("different_database")
