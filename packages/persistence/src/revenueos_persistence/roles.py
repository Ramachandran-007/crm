"""Database role guards (D-05, A-06, Q-65 (ADR-Q6), ratified §5.1(4), §8.2).

Runtime (API / worker) check, called once at startup before serving traffic::

    from revenueos_persistence import assert_db_role_safe, resolve_migration_role

    with engine.connect() as conn:
        assert_db_role_safe(conn, migration_role=resolve_migration_role())

``assert_db_role_safe(conn, *, migration_role)`` refuses (``UnsafeDatabaseRoleError``,
``.check == "db_role"``) when the connected role (``current_user``):

* is a superuser (``superuser``) or has BYPASSRLS (``bypassrls``);
* is a member, **directly or transitively** (recursive walk of ``pg_auth_members``,
  whatever the INHERIT / SET options), of any superuser role (``member_of_superuser``)
  or any BYPASSRLS role (``member_of_bypassrls``);
* owns any tenant table (``owns_tenant_table``), discovered from the catalog: every
  ordinary/partitioned table outside the system schemas that has a ``tenant_id``
  column, plus ``tenants``;
* **is the migration role** (``is_migration_role``: ``current_user`` equals
  ``migration_role``) or is a member of it (``member_of_migration_role``);
* and, stricter than Q-65 (ADR-Q6) (role model P6 in ``docs/architecture/A07_RLS_DESIGN.md``):
  ``set_role_in_effect``, ``createrole``, ``createdb``, ``replication``,
  ``role_membership`` (any membership at all), ``owns_relations``, ``owns_schemas``,
  ``owns_databases``.

The API maps the error to the single stderr line ``profile_safety_refused:db_role``
(H-SEC-1). ``migration_role`` is the role name ``REVENUEOS_MIGRATION_DATABASE_URL``
resolves to; ``resolve_migration_role()`` derives it **without connecting** and without
the runtime process needing the migration password (see its docstring).

``assert_migration_role_safe(conn)`` is the migration (owner) check: the owner owns
tables, so only superuser, BYPASSRLS, membership of a superuser/BYPASSRLS role and
``SET ROLE`` are refused.

``assert_privilege_target_safe(conn, role)`` is the migration's check of each role that receives
rights: it must exist, must pass every rule of the runtime check above, and no role may be a
member of it (``has_members``).

Every check is a pure function over facts fetched from the catalogs, so it is unit
tested without any superuser session. ``fetch_role_facts(conn, role=...)`` can read
the facts of a *named* role, which the integration tests use to evaluate superuser /
BYPASSRLS roles without ever logging in as one.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from typing import Any

from sqlalchemy import Connection, text

from .dsn import dsn_user

__all__ = [
    "DEFAULT_MIGRATION_ROLE",
    "MIGRATION_ROLE_ENV",
    "UnsafeDatabaseRoleError",
    "assert_db_role_safe",
    "assert_migration_role_safe",
    "assert_privilege_target_safe",
    "fetch_role_facts",
    "migration_role_problems",
    "privilege_target_problems",
    "resolve_migration_role",
    "runtime_role_problems",
]

DEFAULT_MIGRATION_ROLE = "revenueos_owner"
MIGRATION_ROLE_ENV = "REVENUEOS_MIGRATION_DB_ROLE"
MIGRATION_DSN_ENV = "REVENUEOS_MIGRATION_DATABASE_URL"
_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

# Facts for one role (``:role``; NULL means current_user). The membership walk follows
# pg_auth_members from the role upwards (member -> roleid) to any depth; UNION removes
# duplicates, and PostgreSQL forbids membership cycles, so it terminates.
_ROLE_FACTS_SQL = text(
    r"""
    WITH RECURSIVE target AS (
        SELECT r.oid, r.rolname, r.rolsuper, r.rolbypassrls, r.rolcreaterole,
               r.rolcreatedb, r.rolreplication
          FROM pg_roles r
         WHERE r.rolname = coalesce(CAST(:role AS text), current_user::text)
    ),
    granted (roleid) AS (
        SELECT m.roleid FROM pg_auth_members m JOIN target t ON m.member = t.oid
        UNION
        SELECT m.roleid FROM pg_auth_members m JOIN granted g ON m.member = g.roleid
    )
    SELECT t.rolname::text                              AS rolname,
           t.rolsuper                                   AS rolsuper,
           t.rolbypassrls                               AS rolbypassrls,
           t.rolcreaterole                              AS rolcreaterole,
           t.rolcreatedb                                AS rolcreatedb,
           t.rolreplication                             AS rolreplication,
           (SELECT count(*) FROM pg_auth_members m
             WHERE m.member = t.oid)                    AS memberships,
           (SELECT count(*) FROM pg_auth_members m
             WHERE m.roleid = t.oid)                    AS members,
           (SELECT coalesce(array_agg(r.rolname::text ORDER BY r.rolname::text), '{}')
              FROM granted g JOIN pg_roles r ON r.oid = g.roleid)            AS member_of,
           (SELECT coalesce(array_agg(r.rolname::text ORDER BY r.rolname::text), '{}')
              FROM granted g JOIN pg_roles r ON r.oid = g.roleid
             WHERE r.rolsuper IS DISTINCT FROM false)                         AS member_of_superuser,
           (SELECT coalesce(array_agg(r.rolname::text ORDER BY r.rolname::text), '{}')
              FROM granted g JOIN pg_roles r ON r.oid = g.roleid
             WHERE r.rolbypassrls IS DISTINCT FROM false)                     AS member_of_bypassrls,
           (SELECT count(*) FROM pg_class c
              JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE c.relowner = t.oid
               AND n.nspname NOT IN ('pg_catalog', 'information_schema')
               AND n.nspname NOT LIKE 'pg\_toast%'
               AND n.nspname NOT LIKE 'pg\_temp%')                           AS owned_relations,
           (SELECT coalesce(array_agg(n.nspname::text || '.' || c.relname::text
                                      ORDER BY n.nspname::text, c.relname::text), '{}')
              FROM pg_class c
              JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE c.relowner = t.oid
               AND c.relkind IN ('r', 'p')
               AND n.nspname NOT IN ('pg_catalog', 'information_schema')
               AND n.nspname NOT LIKE 'pg\_%'
               AND (c.relname = 'tenants'
                    OR EXISTS (SELECT 1 FROM pg_attribute a
                                WHERE a.attrelid = c.oid AND a.attname = 'tenant_id'
                                  AND a.attnum > 0 AND NOT a.attisdropped))) AS owned_tenant_tables,
           (SELECT count(*) FROM pg_namespace n
             WHERE n.nspowner = t.oid)                  AS owned_schemas,
           (SELECT count(*) FROM pg_database d
             WHERE d.datdba = t.oid)                    AS owned_databases,
           (session_user = current_user)                AS session_is_current,
           (t.rolname = current_user::text)             AS is_current_user
      FROM target t
    """
)


class UnsafeDatabaseRoleError(RuntimeError):
    """The connected DB role violates the role model. ``check`` is ``db_role``.

    ``problems`` holds stable tokens (never secrets); ``role`` is the role name.
    """

    check = "db_role"

    def __init__(self, role: str, problems: list[str]) -> None:
        self.role = role
        self.problems = list(problems)
        super().__init__(f"db_role: role {role!r} refused: {', '.join(self.problems)}")


def _check_ident(value: str, what: str) -> str:
    if not isinstance(value, str) or not _IDENT.fullmatch(value):
        raise UnsafeDatabaseRoleError(str(value)[:64], [f"{what}_invalid"])
    return value


def resolve_migration_role(environ: Mapping[str, str] | None = None) -> str:
    """Name of the migration (table-owning) role, resolved WITHOUT connecting.

    Precedence (fail closed):

    1. ``REVENUEOS_MIGRATION_DB_ROLE`` (a role *name*, no secret). Recommended for the
       API: the runtime process then never holds the migration password.
    2. the user part of ``REVENUEOS_MIGRATION_DATABASE_URL``, parsed only.
    3. ``revenueos_owner`` (the infra/local role model default).

    If (1) and (2) are both set and name different roles, or a value is not a safe
    identifier, ``UnsafeDatabaseRoleError`` (problem ``migration_role_invalid`` or
    ``migration_role_conflict``) is raised.
    """
    env = os.environ if environ is None else environ
    named = (env.get(MIGRATION_ROLE_ENV) or "").strip()
    dsn = (env.get(MIGRATION_DSN_ENV) or "").strip()
    from_dsn: str | None = None
    if dsn:
        try:
            from_dsn = dsn_user(dsn)
        except ValueError:
            raise UnsafeDatabaseRoleError("<migration dsn>", ["migration_role_invalid"]) from None
        if not from_dsn:
            raise UnsafeDatabaseRoleError("<migration dsn>", ["migration_role_invalid"])
    if named and from_dsn and named != from_dsn:
        raise UnsafeDatabaseRoleError(named, ["migration_role_conflict"])
    return _check_ident(named or from_dsn or DEFAULT_MIGRATION_ROLE, "migration_role")


def fetch_role_facts(conn: Connection, role: str | None = None) -> dict[str, Any]:
    """Catalog facts for ``role`` (default: ``current_user``).

    ``no_set_role`` is only meaningful for the current user; for a named role that is not
    the current user it is reported as ``True`` (not applicable).
    """
    if role is not None:
        _check_ident(role, "role")
    row = conn.execute(_ROLE_FACTS_SQL, {"role": role}).mappings().one_or_none()
    if row is None:  # role not visible in pg_roles: fail closed
        raise UnsafeDatabaseRoleError(role or "<current_user>", ["role_not_found"])
    facts = dict(row)
    facts["no_set_role"] = bool(facts.pop("session_is_current")) if facts.pop("is_current_user") else True
    for key in ("member_of", "member_of_superuser", "member_of_bypassrls", "owned_tenant_tables"):
        if facts[key] is not None:  # NULL stays NULL, so that the evaluators refuse it
            facts[key] = list(facts[key])
    return facts


def migration_role_problems(facts: Mapping[str, Any]) -> list[str]:
    """Problems for the migration (owner) role. Unknown / NULL values fail closed."""
    problems: list[str] = []
    if facts.get("rolsuper") is not False:
        problems.append("superuser")
    if facts.get("rolbypassrls") is not False:
        problems.append("bypassrls")
    if facts.get("member_of_superuser") != []:
        problems.append("member_of_superuser")
    if facts.get("member_of_bypassrls") != []:
        problems.append("member_of_bypassrls")
    if facts.get("no_set_role") is not True:
        problems.append("set_role_in_effect")
    return problems


def runtime_role_problems(facts: Mapping[str, Any], *, migration_role: str) -> list[str]:
    """Problems for the runtime (API / worker) role (Q-65 (ADR-Q6) + §8.2 + role model P6)."""
    _check_ident(migration_role, "migration_role")
    problems = migration_role_problems(facts)
    if facts.get("rolname") in (None, migration_role):
        problems.append("is_migration_role")
    member_of = facts.get("member_of")
    if member_of is None or migration_role in member_of:
        problems.append("member_of_migration_role")
    if facts.get("owned_tenant_tables") != []:
        problems.append("owns_tenant_table")
    if facts.get("rolcreaterole") is not False:
        problems.append("createrole")
    if facts.get("rolcreatedb") is not False:
        problems.append("createdb")
    if facts.get("rolreplication") is not False:
        problems.append("replication")
    if facts.get("memberships") != 0:
        problems.append("role_membership")
    if facts.get("owned_relations") != 0:
        problems.append("owns_relations")
    if facts.get("owned_schemas") != 0:
        problems.append("owns_schemas")
    if facts.get("owned_databases") != 0:
        problems.append("owns_databases")
    return problems


def assert_db_role_safe(conn: Connection, *, migration_role: str) -> dict[str, Any]:
    """Refuse a runtime connection whose role could bypass or alter RLS, or that is
    (or can become) the migration role. ``migration_role`` is required.

    Returns the fetched facts on success; raises ``UnsafeDatabaseRoleError``.
    """
    _check_ident(migration_role, "migration_role")
    facts = fetch_role_facts(conn)
    problems = runtime_role_problems(facts, migration_role=migration_role)
    if problems:
        raise UnsafeDatabaseRoleError(str(facts["rolname"]), problems)
    return facts


def assert_migration_role_safe(conn: Connection) -> dict[str, Any]:
    """Refuse to migrate as a superuser or BYPASSRLS role, as a member of one, or under SET ROLE."""
    facts = fetch_role_facts(conn)
    problems = migration_role_problems(facts)
    if problems:
        raise UnsafeDatabaseRoleError(str(facts["rolname"]), problems)
    return facts


_TARGET_NAMES = {
    "superuser": "target_superuser",
    "bypassrls": "target_bypassrls",
    "is_migration_role": "target_is_migration_role",
}


def privilege_target_problems(facts: Mapping[str, Any], *, migration_role: str) -> list[str]:
    """Problems for a role that a migration gives rights to. Unknown / NULL values fail closed.

    Everything that ``runtime_role_problems`` refuses: such a role could not start its process
    anyway. And ``has_members``: a member of the role would get its new rights as well."""
    problems = [_TARGET_NAMES.get(p, p) for p in runtime_role_problems(facts, migration_role=migration_role)]
    if facts.get("members") != 0:
        problems.append("has_members")
    return problems


def assert_privilege_target_safe(conn: Connection, role: str) -> None:
    """Refuse to give rights to ``role`` unless it exists, would pass its own start check against the
    connected (migration) role, and has no members."""
    migration_role = str(conn.execute(text("SELECT current_user")).scalar_one())
    try:
        facts = fetch_role_facts(conn, role)
    except UnsafeDatabaseRoleError as exc:
        if exc.problems == ["role_not_found"]:
            raise UnsafeDatabaseRoleError(role, ["target_role_missing"]) from None
        raise
    problems = privilege_target_problems(facts, migration_role=migration_role)
    if problems:
        raise UnsafeDatabaseRoleError(role, problems)
