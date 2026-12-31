"""One startup guard: ``assert_profile_safety()`` (S01-ratified §1.1; D-06, D-11, D-12; Q-64 (ADR-Q5);
Q-65 (ADR-Q6) as ratified 2026-12-12; §8.2 "APP URL must not resolve to the migration role").

A test-only capability fails closed outside local/test, and the runtime DB role is checked in
every profile. Checks, in this order (the first failing one is reported):

1. ``unknown_profile`` - ``REVENUEOS_ENV`` is not exactly one of ``local``, ``test``, ``staging``,
   ``pilot``, ``production``. Unset or empty means ``production`` (§1.1 check 4, D-12, Q-64 (ADR-Q5)).
2. ``inspector_url`` - ``REVENUEOS_INSPECTOR_DATABASE_URL`` is present (even empty) outside
   local/test (§1.1 check 1, D-06). Only its presence is checked; the API never connects with it.
2a. ``relay_or_purge_url`` - ``REVENUEOS_RELAY_DATABASE_URL``, ``REVENUEOS_PURGE_DATABASE_URL``, from S03
   ``REVENUEOS_MONITOR_DATABASE_URL`` or from S04 ``REVENUEOS_AGENT_DATABASE_URL`` is present (even empty),
   in EVERY profile (S02_DB_RELAY_DESIGN.md §1.6, D-27, D-53, D-61): no process gets a string it does not need. Only
   presence is checked; the value is never read. The check keeps its S02 name.
3. ``fault_inject`` - ``REVENUEOS_FAULT_INJECT`` is present (even empty) and the profile is not
   ``test``; or, in ``test``, names an unsupported fault point (§1.1 check 3, D-12).
4. ``synthetic_key`` - outside local/test the loaded verification key's fingerprint equals the
   committed synthetic test key, whatever encoding the file used and whatever any other setting
   says (§1.1 check 2, D-11).
5. ``token_config`` - outside local/test (SR-08, §8.4): ``REVENUEOS_TOKEN_ISSUER``,
   ``REVENUEOS_TOKEN_AUDIENCE`` or ``REVENUEOS_TOKEN_KID`` is unset, empty or blank, or equals
   (after NFKC normalisation, trimming and case-folding; Q-101 (SRQ-4), SR-18) a synthetic/dev
   identifier: the synthetic issuer, audience or kid, or the synthetic key fingerprint; or
   contains the synthetic issuer, kid or fingerprint. There is no default for these outside
   local/test (``config.token_identity``).
6. ``spend_window_tz`` - in EVERY profile (§8.5 "tzdata"): ``REVENUEOS_SPEND_WINDOW_TZ`` (unset
   means ``Asia/Kolkata``) cannot be loaded as a fixed IANA zone from the pinned ``tzdata``
   package: empty, padded, not an IANA name, host-dependent (``localtime``, ``posixrules``,
   ``Factory``, ``posix/``, ``right/``), unknown, or tzdata missing/broken
   (``revenueos_contracts.load_spend_window_zone``). No I/O beyond reading tz data, so it runs
   before anything is connected.
7. ``db_role`` - in EVERY profile (Q-65 (ADR-Q6), §8.2): the app DSN names a forbidden (superuser) user,
   or the same user as ``REVENUEOS_MIGRATION_DATABASE_URL`` / ``REVENUEOS_INSPECTOR_DATABASE_URL``
   (parsed, never connected); or any user other than the API's own role, ``role_catalog.APP_ROLE``
   (S02-SEC-19), or a second user in the query (``?user=``, which the driver would prefer); or the
   connected ``current_user`` is not that role; or the connected role fails
   ``revenueos_persistence.assert_db_role_safe(conn, migration_role=resolve_migration_role(env))``
   (superuser, BYPASSRLS, memberships, ownership, is or can become the migration role, ...); or
   (defence in depth, kept until the Security Reviewer drops it) is a member, directly or
   transitively, of a superuser/BYPASSRLS role, or is a tenant-table owner.

On failure ``ProfileSafetyError(check)`` is raised. The run command prints exactly one stderr line
``profile_safety_refused:<check>`` and exits 3 before binding the port (H-SEC-1). Messages never
include a DSN, password, key material or a configured token identifier.

SR-09: ``assert_profile_safety()`` is the ONLY sequence. ``bootstrap.build_runtime`` calls it and
nothing else; it hands over the engine as a factory, so the engine is built only after checks 1-6
and the pre-connect part of 7 passed, and the connected part of 7 waits here for PostgreSQL.
``cli`` calls ``assert_env_profile_safety`` (checks 1-3, the same functions, in the same order)
once before configuring logging, purely as an early exit; ``build_runtime`` re-runs them.
"""

from __future__ import annotations

import time
import unicodedata
from collections.abc import Callable, Mapping
from typing import Final
from urllib.parse import parse_qsl, unquote, urlsplit

from sqlalchemy import Connection, Engine, text

import sqlalchemy.exc as sa_exc

from revenueos_persistence.role_catalog import APP_ROLE, MONTH_POLICY, TENANT_POLICY_TABLES

from .config import (
    APP_DSN_ENV,
    FAULT_INJECT_ENV,
    INSPECTOR_DSN_ENV,
    KNOWN_PROFILES,
    LOCAL_TEST_PROFILES,
    MIGRATION_DSN_ENV,
    OTHER_PROCESS_DSN_ENVS,
    SUPPORTED_FAULT_POINTS,
    SYNTHETIC_TOKEN_IDENTITY,
    TOKEN_IDENTITY_ENV,
    resolve_profile,
)
from .dev.synthetic_key import (
    SYNTHETIC_PUBLIC_KEY_SHA256,
    SYNTHETIC_TOKEN_ISSUER,
    SYNTHETIC_TOKEN_KID,
)
from .keys import VerificationKey
from .spend_window import SpendWindowZoneError, load_spend_window_zone, spend_window_tz_name

__all__ = [
    "CHECKS",
    "DatabaseUnavailableAtStartup",
    "ProfileSafetyError",
    "assert_db_role_check",
    "assert_dsn_roles_distinct",
    "assert_env_profile_safety",
    "assert_profile_safety",
    "assert_spend_window_tz_check",
    "assert_synthetic_key_check",
    "assert_token_config_check",
]

CHECKS: Final = (
    "unknown_profile",
    "inspector_url",
    "relay_or_purge_url",
    "fault_inject",
    "synthetic_key",
    "token_config",
    "spend_window_tz",
    "db_role",
)

# Role NAME of the migration role (no secret); Platform's resolve_migration_role reads it too.
MIGRATION_ROLE_ENV: Final = "REVENUEOS_MIGRATION_DB_ROLE"

# From the reviewed catalog, so that a new table is never forgotten here. The owner of any of them is
# the migration role.
OWNED_TABLES: Final = (*TENANT_POLICY_TABLES, MONTH_POLICY.table)


class DatabaseUnavailableAtStartup(RuntimeError):
    """PostgreSQL did not accept the check-7 connection within ``REVENUEOS_DB_STARTUP_WAIT_S``."""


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
    for var in OTHER_PROCESS_DSN_ENVS:
        if var in env:
            raise ProfileSafetyError("relay_or_purge_url", f"{var} must be absent: it belongs to another process")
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


# -- check 5: token identifiers (SR-08) ----------------------------------------------------------
def _norm(value: str) -> str:
    """Comparison form of a token identifier (Q-101 (SRQ-4), SR-18): NFKC, case-folded, NFKC again (the
    Unicode "NFKC_Casefold" idea: folding can produce non-NFKC text), then trimmed. So fullwidth,
    ligature, compatibility and mis-cased variants of a synthetic value compare equal to it."""
    folded = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", value).casefold())
    return folded.strip()


# Exact (normalised) values refused for ANY of iss / aud / kid: every synthetic identifier and the
# synthetic key fingerprint, so a value copied into the wrong variable is refused too.
_SYNTHETIC_EXACT: Final = frozenset(
    {_norm(v) for v in SYNTHETIC_TOKEN_IDENTITY.values()} | {_norm(SYNTHETIC_PUBLIC_KEY_SHA256)}
)
# Substrings refused anywhere in a value (derived dev values such as "<synthetic issuer>-v2").
# The synthetic AUDIENCE is deliberately not here: it is a generic word and is refused only exactly.
_SYNTHETIC_FRAGMENTS: Final = tuple(
    _norm(v) for v in (SYNTHETIC_TOKEN_ISSUER, SYNTHETIC_TOKEN_KID, SYNTHETIC_PUBLIC_KEY_SHA256)
)


def assert_token_config_check(profile: str, env: Mapping[str, str]) -> None:
    """Check 5 (SR-08). Outside local/test, ``iss`` / ``aud`` / ``kid`` must be configured
    explicitly and must not be synthetic/dev values. Reads the raw environment (never a default).
    The message names the variable, never its value."""
    if profile in LOCAL_TEST_PROFILES:
        return
    for var in TOKEN_IDENTITY_ENV:
        value = _norm(env.get(var) or "")
        if not value:
            raise ProfileSafetyError("token_config", f"{var} must be set explicitly outside local/test")
        if value in _SYNTHETIC_EXACT or any(fragment in value for fragment in _SYNTHETIC_FRAGMENTS):
            raise ProfileSafetyError("token_config", f"{var} must not be a synthetic/dev value outside local/test")


# -- check 6: spend-window time zone (§8.5 "tzdata") -------------------------------------------
def assert_spend_window_tz_check(env: Mapping[str, str]) -> None:
    """Check 6, every profile. The zone (default ``Asia/Kolkata``) must load as a fixed IANA zone.
    The message never echoes the configured value."""
    try:
        load_spend_window_zone(spend_window_tz_name(env))
    except SpendWindowZoneError as exc:  # message = reason only, never the value
        raise ProfileSafetyError("spend_window_tz", f"REVENUEOS_SPEND_WINDOW_TZ refused: {exc.reason.value}") from None
    except Exception:  # noqa: BLE001 - anything unexpected from the loader also refuses (fail closed)
        raise ProfileSafetyError("spend_window_tz", "REVENUEOS_SPEND_WINDOW_TZ refused: zone loader failed") from None


# -- check 7: database role -------------------------------------------------------------------
def _dsn_user(dsn: str) -> str | None:
    """User name of a ``postgresql://`` URL (parsed only; nothing is connected)."""
    parts = urlsplit(dsn.strip())
    if parts.scheme not in ("postgresql", "postgres", "postgresql+psycopg"):
        raise ValueError("not a postgresql:// URL")
    return unquote(parts.username) if parts.username else None


def assert_dsn_roles_distinct(env: Mapping[str, str]) -> str:
    """Pre-connect part of check 7. Returns the app DSN user.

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
    # Allowlist, after the specific messages above: the API runs as its own role and as no other
    # (S02-SEC-19). The name is the reviewed constant. No setting can change it, or that setting
    # could name the relay or the purge role.
    if app_user != APP_ROLE:
        raise ProfileSafetyError("db_role", "the app DSN does not name the API's own role")
    # The driver lets ``?user=`` win over the user in front of the ``@``.
    if any(name == "user" for name, _ in parse_qsl(urlsplit(app_dsn).query, keep_blank_values=True)):
        raise ProfileSafetyError("db_role", "the app DSN names a second user in its query")
    return app_user


# Q-65 (ADR-Q6) (ratified): member, directly or TRANSITIVELY, of any superuser or BYPASSRLS role.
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
    names = {str(r[0]) for r in conn.execute(_TENANT_TABLE_OWNERS_SQL, {"tables": list(OWNED_TABLES)})}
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
    """Connected part of check 7, all profiles. Raises ``ProfileSafetyError("db_role")``."""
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
            if current != APP_ROLE:  # what the server says, whatever the DSN said
                problems.append("not_the_app_role")
            if current in migration_roles:
                problems.append("is_migration_role")
            if int(conn.execute(_DANGEROUS_MEMBERSHIP_SQL).scalar_one()) != 0:
                problems.append("member_of_superuser_or_bypassrls_role")
            if problems:
                raise ProfileSafetyError("db_role", "runtime DB role refused: " + ",".join(problems))
        finally:
            conn.rollback()


EngineSource = Engine | Callable[[], Engine]


def _wait_for_db_role_check(engine: Engine, env: Mapping[str, str], wait_s: float) -> None:
    """Connected part of check 7, retried while PostgreSQL is unavailable (never on a refusal)."""
    from .store import classify_db_error

    deadline = time.monotonic() + wait_s
    while True:
        try:
            assert_db_role_check(engine, env)
            return
        except sa_exc.SQLAlchemyError as exc:
            if classify_db_error(exc) is None or time.monotonic() >= deadline:
                raise DatabaseUnavailableAtStartup("database not usable for the startup role check") from None
            time.sleep(1.0)


def assert_profile_safety(
    env: Mapping[str, str],
    *,
    verification_key: VerificationKey,
    engine: EngineSource | None,
    db_wait_s: float = 0.0,
) -> str:
    """THE startup guard (S01-ratified §1.1, SR-09): checks 1-7 in order; returns the profile.

    ``engine`` is an ``Engine`` or a zero-argument factory. A factory is called only after checks
    1-6 and the pre-connect part of 7 passed, so nothing is connected before them. If the
    connected part of 7 refuses (or PostgreSQL stays unavailable for ``db_wait_s``), the engine
    is disposed before the error propagates. ``engine=None`` is for unit tests of checks 1-6 and
    7 pre-connect only; the run command always passes the real engine factory.
    """
    profile = assert_env_profile_safety(env)  # 1-3
    assert_synthetic_key_check(profile, verification_key)  # 4
    assert_token_config_check(profile, env)  # 5
    assert_spend_window_tz_check(env)  # 6, every profile
    assert_dsn_roles_distinct(env)  # 7, pre-connect
    if engine is None:
        return profile
    eng = engine if isinstance(engine, Engine) else engine()
    try:
        _wait_for_db_role_check(eng, env, db_wait_s)  # 7, connected role
    except BaseException:
        eng.dispose()
        raise
    return profile
