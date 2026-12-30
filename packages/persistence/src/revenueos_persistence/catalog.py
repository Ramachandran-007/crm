"""Catalog-driven RLS checks (D-05, D-19). Used by the package tests and usable as
an application startup self-check. Tenant tables are DISCOVERED from the catalog,
never hard-coded: every ordinary/partitioned table in schema ``public`` with a
``tenant_id`` column, plus ``tenants`` (whose tenant key is ``id``).

Any other table must be on ``NON_TENANT_TABLES``; an unknown table is a problem. ``spend_months`` is
the one table there that a runtime role writes, so it must have forced row security and exactly its
reviewed policy, which is for the app role only.

A policy that is not tenant isolation is accepted only if it equals one of the reviewed
role-bound policies in ``role_catalog.ROLE_BOUND_POLICIES`` (S02, D-48) in every field, and
only if every other policy of that role on that table is there as well: a policy that gives
access without the ones that limit it is a problem. The same holds for a role that has none of its
policies there but has a privilege on the table: the tenant policy gives it access (SR-133).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import Connection, text

from .role_catalog import MONTH_POLICY, ROLE_BOUND_POLICIES, Policy

__all__ = [
    "NON_TENANT_TABLES",
    "TENANT_SETTING_EXPR",
    "TableRls",
    "expected_policy_expr",
    "rls_catalog_problems",
    "rls_catalog_snapshot",
]

NON_TENANT_TABLES: frozenset[str] = frozenset({"alembic_version", MONTH_POLICY.table})

# How PostgreSQL deparses NULLIF(current_setting('app.tenant_id', true), '')::uuid
TENANT_SETTING_EXPR = "(NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid"


def expected_policy_expr(key_column: str) -> str:
    return f"({key_column} = {TENANT_SETTING_EXPR})"


@dataclass
class TableRls:
    name: str
    key_column: str | None
    owner: str
    rls_enabled: bool
    rls_forced: bool
    policies: list[dict[str, object]] = field(default_factory=list)


_TABLES_SQL = text(
    """
    SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,
           pg_get_userbyid(c.relowner) AS owner,
           EXISTS (SELECT 1 FROM pg_attribute a
                    WHERE a.attrelid = c.oid AND a.attname = 'tenant_id'
                      AND a.attnum > 0 AND NOT a.attisdropped) AS has_tenant_id
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
     ORDER BY c.relname
    """
)
_POLICIES_SQL = text(
    """
    SELECT tablename, policyname, permissive, roles::text[] AS roles, cmd, qual, with_check
      FROM pg_policies WHERE schemaname = 'public' ORDER BY tablename, policyname
    """
)
# Table and column privileges alike
_HOLDERS_SQL = text(
    """
    SELECT DISTINCT c.relname, r.rolname
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
      JOIN LATERAL (SELECT grantee FROM aclexplode(c.relacl)
                    UNION SELECT x.grantee FROM pg_attribute a CROSS JOIN LATERAL aclexplode(a.attacl) x
                           WHERE a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped) h ON true
      JOIN pg_roles r ON r.oid = h.grantee
     WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
    """
)
_OTHER_SQL = text(
    """
    SELECT
      (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'm')                      AS matviews,
      (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'v'
          AND NOT coalesce('security_invoker=true' = ANY (c.reloptions), false)) AS definer_views,
      (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public' AND p.prosecdef)                          AS secdef_functions
    """
)


def rls_catalog_snapshot(conn: Connection) -> dict[str, TableRls]:
    tables: dict[str, TableRls] = {}
    for row in conn.execute(_TABLES_SQL).mappings():
        key = "id" if row["relname"] == "tenants" else ("tenant_id" if row["has_tenant_id"] else None)
        tables[row["relname"]] = TableRls(
            name=row["relname"],
            key_column=key,
            owner=row["owner"],
            rls_enabled=row["relrowsecurity"],
            rls_forced=row["relforcerowsecurity"],
        )
    for row in conn.execute(_POLICIES_SQL).mappings():
        if row["tablename"] in tables:
            tables[row["tablename"]].policies.append(dict(row))
    return tables


def _as_policy(p: dict[str, object]) -> Policy:
    roles = p["roles"]
    names = ",".join(str(r) for r in roles) if isinstance(roles, (list, tuple)) else str(roles)
    using, check = p["qual"], p["with_check"]
    return Policy(
        str(p["tablename"]),
        str(p["policyname"]),
        str(p["permissive"]),
        names,
        str(p["cmd"]),
        None if using is None else str(using),
        None if check is None else str(check),
    )


def rls_catalog_problems(conn: Connection, *, app_role: str = "revenueos_app") -> list[str]:
    """Return a list of human-readable problems; empty means the catalog is compliant."""
    problems: list[str] = []
    holders = {(str(row.relname), str(row.rolname)) for row in conn.execute(_HOLDERS_SQL)}
    for t in rls_catalog_snapshot(conn).values():
        if t.key_column is None:
            if t.name not in NON_TENANT_TABLES:
                problems.append(f"{t.name}: not a tenant table and not on NON_TENANT_TABLES")
            elif t.name == MONTH_POLICY.table:
                if not (t.rls_enabled and t.rls_forced):
                    problems.append(f"{t.name}: RLS not enabled and forced")
                if t.owner == app_role:
                    problems.append(f"{t.name}: owned by the app role")
                if [_as_policy(p) for p in t.policies] != [MONTH_POLICY]:
                    problems.append(f"{t.name}: policies are not exactly {MONTH_POLICY.name}")
            continue
        if not t.rls_enabled:
            problems.append(f"{t.name}: RLS not enabled")
        if not t.rls_forced:
            problems.append(f"{t.name}: RLS not forced")
        if t.owner == app_role:
            problems.append(f"{t.name}: owned by the app role")
        if not t.policies:
            problems.append(f"{t.name}: no policy")
        expected = expected_policy_expr(t.key_column)
        role_bound = {_as_policy(p) for p in t.policies} & ROLE_BOUND_POLICIES
        there = {p.role for p in role_bound} | {role for table, role in holders if table == t.name}
        reviewed = {p for p in ROLE_BOUND_POLICIES if p.table == t.name and p.role in there}
        for missing in sorted(reviewed - role_bound, key=lambda m: m.name):
            problems.append(f"{t.name}: policies for {missing.role} without {missing.name}")
        others = [p for p in t.policies if _as_policy(p) not in role_bound]
        cmds = {p["cmd"] for p in others}
        if "ALL" not in cmds and not {"SELECT", "INSERT", "UPDATE", "DELETE"} <= cmds:
            problems.append(f"{t.name}: policies do not cover SELECT/INSERT/UPDATE/DELETE")
        for p in others:
            if p["cmd"] in ("ALL", "SELECT", "UPDATE", "DELETE") and p["qual"] != expected:
                problems.append(f"{t.name}.{p['policyname']}: USING is {p['qual']!r}, expected {expected!r}")
            if p["cmd"] in ("ALL", "INSERT", "UPDATE") and p["with_check"] != expected:
                problems.append(
                    f"{t.name}.{p['policyname']}: WITH CHECK is {p['with_check']!r}, expected {expected!r}"
                )
    other = conn.execute(_OTHER_SQL).mappings().one()
    if other["matviews"]:
        problems.append(f"{other['matviews']} materialized view(s) in public")
    if other["definer_views"]:
        problems.append(f"{other['definer_views']} view(s) without security_invoker=true")
    if other["secdef_functions"]:
        problems.append(f"{other['secdef_functions']} SECURITY DEFINER function(s) in public")
    return problems
