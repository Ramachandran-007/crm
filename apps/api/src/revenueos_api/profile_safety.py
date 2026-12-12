"""One startup guard: ``assert_profile_safety()`` (S01-ratified §1.1; D-06, D-11, D-12; ADR-Q5;
ADR-Q6 as ratified 2026-12-12; §8.2 "APP URL must not resolve to the migration role").

A test-only capability fails closed outside local/test, and the runtime DB role is checked in
every profile. Checks, in this order (the first failing one is reported):

1. ``unknown_profile`` - ``REVENUEOS_ENV`` is not exactly one of ``local``, ``test``, ``staging``,
   ``pilot``, ``production``. Unset or empty means ``production`` (§1.1 check 4, D-12, ADR-Q5).
2. ``inspector_url`` - ``REVENUEOS_INSPECTOR_DATABASE_URL`` is present (even empty) outside
   local/test (§1.1 check 1, D-06). Only its presence is checked; the API never connects with it.
3. ``fault_inject`` - ``REVENUEOS_FAULT_INJECT`` is present (even empty) and the profile is not
   ``test``; or, in ``test``, names an unsupported fault point (§1.1 check 3, D-12).
4. ``synthetic_key`` - outside local/test the loaded verification key's fingerprint equals the
   committed synthetic test key, whatever encoding the file used and whatever any other setting
   says (§1.1 check 2, D-11).
5. ``db_role`` - in EVERY profile (ADR-Q6, §8.2): the app DSN names a forbidden (superuser) user,
   or the same user as ``REVENUEOS_MIGRATION_DATABASE_URL`` / ``REVENUEOS_INSPECTOR_DATABASE_URL``
   (parsed, never connected); or the connected role fails
   ``revenueos_persistence.assert_db_role_safe(conn, migration_role=resolve_migration_role(env))``
   (superuser, BYPASSRLS, memberships, ownership, is or can become the migration role, ...); or
   (defence in depth, kept until the Security Reviewer drops it) is a member, directly or
   transitively, of a superuser/BYPASSRLS role, or is a tenant-table owner.

On failure ``ProfileSafetyError(check)`` is raised. The run command prints exactly one stderr line
``profile_safety_refused:<check>`` and exits 3 before binding the port (H-SEC-1). Messages never
include a DSN, password or key material.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final
from urllib.parse import unquote, urlsplit

from sqlalchemy import Connection, Engine, text

from .config import (
    APP_DSN_ENV,
    FAULT_INJECT_ENV,
    INSPECTOR_DSN_ENV,
    KNOWN_PROFILES,
    LOCAL_TEST_PROFILES,
    MIGRATION_DSN_ENV,
    SUPPORTED_FAULT_POINTS,
    resolve_profile,
)
from .dev.synthetic_key import SYNTHETIC_PUBLIC_KEY_SHA256
from .keys import VerificationKey

__all__ = [
    "CHECKS",
    "ProfileSafetyError",
    "assert_db_role_check",
    "assert_dsn_roles_distinct",
    "assert_env_profile_safety",
    "assert_profile_safety",
    "assert_synthetic_key_check",
]

CHECKS: Final = ("unknown_profile", "inspector_url", "fault_inject", "synthetic_key", "db_role")

# Role NAME of the migration role (no secret); Platform's resolve_migration_role reads it too.
MIGRATION_ROLE_ENV: Final = "REVENUEOS_MIGRATION_DB_ROLE"

TENANT_TABLES: Final = ("tenants", "goals", "goal_requests", "outbox_events")


class ProfileSafetyError(RuntimeError):
    def __init__(self, check: str, detail: str) -> None:
        if check not in CHECKS:  # programming-error guard: only documented names are printed
            raise ValueError("unknown profile-safety check name")
        self.check = check
        self.detail = detail
        super().__init__(f"profile_safety_refused:{check} {detail}")


# -- checks 1-3: environment only, no I/O ----------------------------------------------------
def assert_env_profile_safety(env: Mapping[str, str]) -> str:
    """Checks 1-3. Returns the resolved profile."""
    profile = resolve_profile(env)
    if profile not in KNOWN_PROFILES:
        raise ProfileSafetyError("unknown_profile", "REVENUEOS_ENV is not a known profile")
    if profile not in LOCAL_TEST_PROFILES and INSPECTOR_DSN_ENV in env:
        raise ProfileSafetyError("inspector_url", f"{INSPECTOR_DSN_ENV} must be absent outside local/test")
    if FAULT_INJECT_ENV in env:
        if profile != "test":
            raise ProfileSafetyError("fault_inject", f"{FAULT_INJECT_ENV} is honoured only when REVENUEOS_ENV=test")
        if env[FAULT_INJECT_ENV] not in SUPPORTED_FAULT_POINTS:
            raise ProfileSafetyError("fault_inject", f"{FAULT_INJECT_ENV} names an unsupported fault point")
    return profile


# -- check 4: synthetic key -------------------------------------------------------------------
def assert_synthetic_key_check(profile: str, key: VerificationKey) -> None:
    """Applies to every profile outside local/test, regardless of any other flag (D-11)."""
    if profile not in LOCAL_TEST_PROFILES and key.fingerprint == SYNTHETIC_PUBLIC_KEY_SHA256:
        raise ProfileSafetyError("synthetic_key", "the committed synthetic test key is not allowed outside local/test")


# -- check 5: database role -------------------------------------------------------------------
def _dsn_user(dsn: str) -> str | None:
    """User name of a ``postgresql://`` URL (parsed only; nothing is connected)."""
    parts = urlsplit(dsn.strip())
    if parts.scheme not in ("postgresql", "postgres", "postgresql+psycopg"):
        raise ValueError("not a postgresql:// URL")
    return unquote(parts.username) if parts.username else None


def assert_dsn_roles_distinct(env: Mapping[str, str]) -> str:
    """Pre-connect part of check 5. Returns the app DSN user.

    The migration and inspector DSNs are only PARSED here to compare user names (§8.2); the API
    never opens a connection with them.
    """
    from revenueos_persistence import ForbiddenDatabaseUserError, assert_dsn_user_allowed

    app_dsn = (env.get(APP_DSN_ENV) or "").strip()
    try:
        app_user: str = assert_dsn_user_allowed(app_dsn)
    except ForbiddenDatabaseUserError:
        raise ProfileSafetyError("db_role", "the app DSN names no user or a forbidden (superuser) user") from None
    except ValueError:
        raise ProfileSafetyError("db_role", "the app DSN is not a postgresql:// URL") from None
    for var, what in ((MIGRATION_DSN_ENV, "migration"), (INSPECTOR_DSN_ENV, "inspector")):
        other = (env.get(var) or "").strip()
        if not other:
            continue
        try:
            other_user = _dsn_user(other)
        except ValueError:
            raise ProfileSafetyError("db_role", f"the {what} DSN cannot be parsed for comparison") from None
        if other_user is not None and other_user == app_user:
            raise ProfileSafetyError("db_role", f"the app DSN resolves to the {what} role")
    if (env.get(MIGRATION_ROLE_ENV) or "").strip() == app_user:
        raise ProfileSafetyError("db_role", "the app DSN resolves to the migration role")
    return app_user


# ADR-Q6 (ratified): member, directly or TRANSITIVELY, of any superuser or BYPASSRLS role.
_DANGEROUS_MEMBERSHIP_SQL = text(
    """
    WITH RECURSIVE up(oid) AS (
        SELECT m.roleid FROM pg_auth_members m
         WHERE m.member = (SELECT oid FROM pg_roles WHERE rolname = current_user)
        UNION
        SELECT m.roleid FROM pg_auth_members m JOIN up ON m.member = up.oid
    )
    SELECT count(*) FROM up JOIN pg_roles r ON r.oid = up.oid WHERE r.rolsuper OR r.rolbypassrls
    """
)
# Owners of the tenant tables: by construction the migration role (A07_RLS_DESIGN §2).
_TENANT_TABLE_OWNERS_SQL = text(
    """
    SELECT DISTINCT pg_get_userbyid(c.relowner)
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public' AND c.relname = ANY(:tables) AND c.relkind IN ('r', 'p')
    """
)


def _migration_role_names(conn: Connection, env: Mapping[str, str]) -> set[str]:
    """Every name the migration role is known by: tenant-table owners (catalog), the user of
    ``REVENUEOS_MIGRATION_DATABASE_URL`` (parsed) and ``REVENUEOS_MIGRATION_DB_ROLE``."""
    names = {str(r[0]) for r in conn.execute(_TENANT_TABLE_OWNERS_SQL, {"tables": list(TENANT_TABLES)})}
    mig = (env.get(MIGRATION_DSN_ENV) or "").strip()
    if mig:
        try:
            user = _dsn_user(mig)
        except ValueError:
            raise ProfileSafetyError("db_role", "the migration DSN cannot be parsed for comparison") from None
        if user:
            names.add(user)
    named = (env.get(MIGRATION_ROLE_ENV) or "").strip()
    if named:
        names.add(named)
    return names


def assert_db_role_check(engine: Engine, env: Mapping[str, str]) -> None:
    """Connected part of check 5, all profiles. Raises ``ProfileSafetyError("db_role")``."""
    from revenueos_persistence import UnsafeDatabaseRoleError, assert_db_role_safe, resolve_migration_role

    try:
        migration_role = resolve_migration_role(env)
    except UnsafeDatabaseRoleError as exc:  # invalid or conflicting migration role settings
        raise ProfileSafetyError("db_role", "migration role refused: " + ",".join(exc.problems)) from None
    except ValueError:
        raise ProfileSafetyError("db_role", "the migration role name is not a safe identifier") from None
    with engine.connect() as conn:
        try:
            current = str(conn.execute(text("SELECT current_user")).scalar_one())
            migration_roles = _migration_role_names(conn, env) | {migration_role}
            try:
                # Platform interface (A07_RLS_DESIGN §7); refusals -> profile_safety_refused:db_role.
                assert_db_role_safe(conn, migration_role=migration_role)
            except UnsafeDatabaseRoleError as exc:
                raise ProfileSafetyError("db_role", "runtime DB role refused: " + ",".join(exc.problems)) from None
            problems: list[str] = []
            if current in migration_roles:
                problems.append("is_migration_role")
            if int(conn.execute(_DANGEROUS_MEMBERSHIP_SQL).scalar_one()) != 0:
                problems.append("member_of_superuser_or_bypassrls_role")
            if problems:
                raise ProfileSafetyError("db_role", "runtime DB role refused: " + ",".join(problems))
        finally:
            conn.rollback()


def assert_profile_safety(
    env: Mapping[str, str],
    *,
    verification_key: VerificationKey,
    engine: Engine | None,
) -> str:
    """Run checks 1-5 in order; returns the resolved profile.

    ``engine`` may be ``None`` only in unit tests of checks 1-4 and the pre-connect part of 5;
    the run command always passes the real engine so check 5 runs before the app takes traffic.
    """
    profile = assert_env_profile_safety(env)
    assert_synthetic_key_check(profile, verification_key)
    assert_dsn_roles_distinct(env)
    if engine is not None:
        assert_db_role_check(engine, env)
    return profile
