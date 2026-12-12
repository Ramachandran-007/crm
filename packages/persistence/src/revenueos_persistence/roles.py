"""Database role guards (D-05, A-06, ADR-Q6, ratified §5.1(4)).

* ``assert_db_role_safe(conn)``: the **runtime** (API/worker) role check. The
  connected role must not be a superuser, must not have BYPASSRLS, must not own
  any relation, schema or database, must not be a member of any role (under
  NOINHERIT a membership still allows ``SET ROLE``), must not have
  CREATEROLE/CREATEDB/REPLICATION, and ``SET ROLE`` must not be in effect.
  Intended to be called once at startup, before serving traffic; the API maps
  the error to ``profile_safety_refused:db_role`` (H-SEC-1).
* ``assert_migration_role_safe(conn)``: the **migration** role check. The
  migration owner owns tables, so only superuser/BYPASSRLS/SET ROLE are refused.

Both read ``pg_roles`` and the catalogs for ``current_user``. Each check is a
pure function over the fetched attributes so it can be unit-tested without a
superuser or a BYPASSRLS role.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Connection, text

__all__ = [
    "UnsafeDatabaseRoleError",
    "assert_db_role_safe",
    "assert_migration_role_safe",
    "assert_privilege_target_safe",
    "fetch_role_facts",
    "migration_role_problems",
    "runtime_role_problems",
]

_ROLE_FACTS_SQL = text(
    """
    SELECT r.rolname                                   AS rolname,
           r.rolsuper                                  AS rolsuper,
           r.rolbypassrls                              AS rolbypassrls,
           r.rolcreaterole                             AS rolcreaterole,
           r.rolcreatedb                               AS rolcreatedb,
           r.rolreplication                            AS rolreplication,
           (session_user = current_user)               AS no_set_role,
           (SELECT count(*) FROM pg_auth_members m
             WHERE m.member = r.oid)                   AS memberships,
           (SELECT count(*) FROM pg_class c
              JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE c.relowner = r.oid
               AND n.nspname NOT IN ('pg_catalog', 'information_schema')
               AND n.nspname NOT LIKE 'pg\\_toast%'
               AND n.nspname NOT LIKE 'pg\\_temp%')   AS owned_relations,
           (SELECT count(*) FROM pg_namespace n
             WHERE n.nspowner = r.oid)                 AS owned_schemas,
           (SELECT count(*) FROM pg_database d
             WHERE d.datdba = r.oid)                   AS owned_databases
      FROM pg_roles r
     WHERE r.rolname = current_user
    """
)


class UnsafeDatabaseRoleError(RuntimeError):
    """The connected DB role violates the role model. ``check`` is ``db_role``."""

    check = "db_role"

    def __init__(self, role: str, problems: list[str]) -> None:
        self.role = role
        self.problems = list(problems)
        super().__init__(f"db_role: role {role!r} refused: {', '.join(self.problems)}")


def fetch_role_facts(conn: Connection) -> dict[str, Any]:
    row = conn.execute(_ROLE_FACTS_SQL).mappings().one_or_none()
    if row is None:  # current_user not visible in pg_roles: fail closed
        raise UnsafeDatabaseRoleError("<unknown>", ["role_not_found"])
    return dict(row)


def migration_role_problems(facts: Mapping[str, Any]) -> list[str]:
    problems: list[str] = []
    if facts["rolsuper"] is not False:
        problems.append("superuser")
    if facts["rolbypassrls"] is not False:
        problems.append("bypassrls")
    if facts["no_set_role"] is not True:
        problems.append("set_role_in_effect")
    return problems


def runtime_role_problems(facts: Mapping[str, Any]) -> list[str]:
    problems = migration_role_problems(facts)
    if facts["rolcreaterole"] is not False:
        problems.append("createrole")
    if facts["rolcreatedb"] is not False:
        problems.append("createdb")
    if facts["rolreplication"] is not False:
        problems.append("replication")
    if facts["memberships"] != 0:
        problems.append("role_membership")
    if facts["owned_relations"] != 0:
        problems.append("owns_relations")
    if facts["owned_schemas"] != 0:
        problems.append("owns_schemas")
    if facts["owned_databases"] != 0:
        problems.append("owns_databases")
    return problems


def assert_db_role_safe(conn: Connection) -> dict[str, Any]:
    """Refuse a runtime connection whose role could bypass or alter RLS.

    Returns the fetched facts on success; raises ``UnsafeDatabaseRoleError``.
    """
    facts = fetch_role_facts(conn)
    problems = runtime_role_problems(facts)
    if problems:
        raise UnsafeDatabaseRoleError(str(facts["rolname"]), problems)
    return facts


def assert_migration_role_safe(conn: Connection) -> dict[str, Any]:
    """Refuse to migrate as a superuser or BYPASSRLS role (or under SET ROLE)."""
    facts = fetch_role_facts(conn)
    problems = migration_role_problems(facts)
    if problems:
        raise UnsafeDatabaseRoleError(str(facts["rolname"]), problems)
    return facts


def assert_privilege_target_safe(conn: Connection, role: str) -> None:
    """Refuse to give table privileges to ``role`` unless it exists, differs from the
    connected (migration) role, and can neither bypass RLS nor act as superuser."""
    row = conn.execute(
        text("SELECT rolsuper, rolbypassrls, (rolname = current_user) AS is_self FROM pg_roles WHERE rolname = :r"),
        {"r": role},
    ).one_or_none()
    if row is None:
        raise UnsafeDatabaseRoleError(role, ["target_role_missing"])
    problems = []
    if row.rolsuper is not False:
        problems.append("target_superuser")
    if row.rolbypassrls is not False:
        problems.append("target_bypassrls")
    if row.is_self is not False:
        problems.append("target_is_migration_role")
    if problems:
        raise UnsafeDatabaseRoleError(role, problems)
