"""The reviewed role, grant and policy catalog of the database, as data (S02 and S03 ticket T2).

One source for the product catalog test (N-16, S02-SEC-01) and for the startup checks of the
new processes. The authority is ``docs/architecture/S02_DB_RELAY_DESIGN.md`` sections 1.1,
1.2, 1.4 and 2.2, and for the monitor role and ``goal_operations``
``docs/decisions/S03-ratified.md`` section 2 and ``docs/architecture/S03_WORKFLOW_DESIGN.md``
sections 8 and 11: change that section, get it reviewed, then change this file.

Everything not listed here is a difference, in both directions: ``catalog_differences``
returns one line per extra or missing grant, policy, attribute or receipt constraint.
Nobody but their owner may execute the functions in ``LARGE_OBJECT_WRITERS`` (SR-126); operator
step ``s03-operator.sh before-migration`` takes that right from PUBLIC in each database.

* ``catalog_differences(conn, purge_granted=...)``: the whole catalog, all four roles.
* ``role_differences(conn, role, ...)``: one role, for that process's own startup check. It
  reads only system catalogs, so the relay, purge and monitor roles can run it themselves.
* ``attribute_differences(conn, role)``: only the role itself. The migration command runs it for
  the monitor role before it changes anything.
* ``main(["sql"])`` prints one statement that reads the live catalog as JSON, and
  ``main(["compare"])`` reads that JSON from stdin: 0 equal, 1 different or unreadable.
  ``infra/local/s03-operator.sh`` runs the statement in the container, so the check needs no
  connection string.

Grants are read from the ACLs (``relacl`` and ``attacl``), never with
``has_table_privilege``, which does not see column grants.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from typing import Any, NamedTuple

from sqlalchemy import Connection, text

__all__ = [
    "APP_ROLE",
    "BACKFILL_POLICY",
    "LARGE_OBJECT_WRITERS",
    "MONITOR_COLUMNS",
    "MONITOR_ROLE",
    "GRANTS",
    "PURGE_GRANT",
    "PURGE_ROLE",
    "RECEIPT_CONSTRAINTS",
    "RELAY_MAX_BACKOFF_SECONDS",
    "RELAY_MAX_LEASE_SECONDS",
    "RELAY_ROLE",
    "ROLE_ATTRIBUTES",
    "ROLE_BOUND_POLICIES",
    "ROLE_SETTINGS",
    "TENANT_POLICY_TABLES",
    "Grant",
    "Policy",
    "RoleAttributes",
    "attribute_differences",
    "catalog_differences",
    "policies",
    "role_differences",
    "tenant_policy_expr",
]

APP_ROLE = "revenueos_app"
RELAY_ROLE = "revenueos_relay"
PURGE_ROLE = "revenueos_purge"
MONITOR_ROLE = "revenueos_monitor"

WHOLE_TABLE = "*"


class Grant(NamedTuple):
    role: str
    table: str
    column: str  # WHOLE_TABLE for a table-level grant
    privilege: str


class Policy(NamedTuple):
    table: str
    name: str
    kind: str  # PERMISSIVE | RESTRICTIVE
    role: str  # "public" = applies to every role
    command: str
    using: str | None  # as PostgreSQL deparses it
    with_check: str | None


class RoleAttributes(NamedTuple):
    login: bool = True
    superuser: bool = False
    bypass_rls: bool = False
    inherit: bool = False
    create_role: bool = False
    create_db: bool = False
    replication: bool = False
    connection_limit: int = -1
    memberships: int = 0  # in either direction
    owned_objects: int = 0


# ---- grants (design 1.2) -------------------------------------------------------------------
_ENVELOPE = (
    "id", "tenant_id", "event_type", "event_version", "aggregate_type", "aggregate_id", "aggregate_version",
    "occurred_at", "correlation_id", "causation_id", "actor_type", "actor_id", "trace_id", "payload",
)  # fmt: skip
_RELAY_WRITE = (
    "published_at", "delivered_by", "attempts", "claim_token", "claimed_until", "next_attempt_at",
    "last_error_code", "quarantined_at", "quarantine_reason",
)  # fmt: skip
_RELAY_READ = (
    "id", "tenant_id", "aggregate_type", "aggregate_id", "aggregate_version", "occurred_at", *_RELAY_WRITE,
)  # fmt: skip
_GOAL_TRANSITION = ("status", "row_version", "updated_at", "status_entered_at", "interrupted_status")

_APP_TABLE_GRANTS = {
    "alembic_version": ("SELECT",),
    "audit_log": ("INSERT",),
    "consumer_inbox": ("SELECT", "INSERT"),
    "domain_events": ("SELECT", "INSERT"),
    "goal_operations": ("SELECT", "INSERT"),
    "goal_requests": ("SELECT", "INSERT"),
    "goals": ("SELECT", "INSERT"),
    "outbox_events": ("SELECT",),
    "tenants": ("SELECT",),
}

# Exactly the columns of S03-ratified section 2 (D-53). SELECT only.
MONITOR_COLUMNS: dict[str, tuple[str, ...]] = {
    "outbox_events": (
        "id", "tenant_id", "aggregate_id", "occurred_at", "published_at", "delivered_by", "quarantined_at",
    ),
    "consumer_inbox": ("tenant_id", "consumer", "event_id"),
    "goals": ("id", "tenant_id", "status", "deadline", "created_at", "status_entered_at"),
    "tenants": ("id", "status"),
}  # fmt: skip

# Given by operator step B only, never by a migration (D-37).
PURGE_GRANT = Grant(PURGE_ROLE, "goal_requests", WHOLE_TABLE, "DELETE")

GRANTS: frozenset[Grant] = frozenset(
    [Grant(APP_ROLE, t, WHOLE_TABLE, p) for t, privileges in _APP_TABLE_GRANTS.items() for p in privileges]
    + [Grant(APP_ROLE, "goals", c, "UPDATE") for c in _GOAL_TRANSITION]
    + [Grant(APP_ROLE, "outbox_events", c, "INSERT") for c in _ENVELOPE]
    + [Grant(RELAY_ROLE, "outbox_events", c, "SELECT") for c in _RELAY_READ]
    + [Grant(RELAY_ROLE, "outbox_events", c, "UPDATE") for c in _RELAY_WRITE]
    + [Grant(MONITOR_ROLE, t, c, "SELECT") for t, columns in MONITOR_COLUMNS.items() for c in columns]
    + [PURGE_GRANT]
)

# ---- policies (design 1.4) -----------------------------------------------------------------
# How PostgreSQL deparses the D-05 expression.
_TENANT = "(NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid"
TENANT_POLICY_TABLES: tuple[str, ...] = (
    "audit_log", "consumer_inbox", "domain_events", "goal_operations", "goal_requests", "goals", "outbox_events",
    "tenants",
)  # fmt: skip


def tenant_policy_expr(key_column: str) -> str:
    return f"({key_column} = {_TENANT})"


# The relay's settings must stay within the text of outbox_events_relay_bounded_wait.
RELAY_MAX_BACKOFF_SECONDS = 300
RELAY_MAX_LEASE_SECONDS = 300

_UNPUBLISHED = "((published_at IS NULL) OR (published_at = now()))"
_BOUNDED = (
    "((next_attempt_at <= (now() + '00:05:00'::interval)) AND "
    "((claimed_until IS NULL) OR (claimed_until <= (now() + '00:05:00'::interval))))"
)
_EXPIRED = "(expires_at <= now())"

# D-53: per table one policy that shows every tenant's rows, and two that take every write away. A
# DELETE is checked against USING only, so the second policy cannot stop it.
_MONITOR_POLICIES = [
    policy
    for t in MONITOR_COLUMNS
    for policy in (
        Policy(t, f"{t}_monitor", "PERMISSIVE", MONITOR_ROLE, "SELECT", "true", None),
        Policy(t, f"{t}_monitor_limit", "RESTRICTIVE", MONITOR_ROLE, "ALL", "true", "false"),
        Policy(t, f"{t}_monitor_no_delete", "RESTRICTIVE", MONITOR_ROLE, "DELETE", "false", None),
    )
]

ROLE_BOUND_POLICIES: frozenset[Policy] = frozenset(
    {
        *_MONITOR_POLICIES,
        Policy("outbox_events", "outbox_events_relay", "PERMISSIVE", RELAY_ROLE, "ALL", _UNPUBLISHED, _UNPUBLISHED),
        Policy("outbox_events", "outbox_events_relay_limit", "RESTRICTIVE", RELAY_ROLE, "ALL",
               _UNPUBLISHED, _UNPUBLISHED),
        Policy("outbox_events", "outbox_events_relay_no_release", "RESTRICTIVE", RELAY_ROLE, "UPDATE",
               "(quarantined_at IS NULL)", "true"),
        Policy("outbox_events", "outbox_events_relay_bounded_wait", "RESTRICTIVE", RELAY_ROLE, "UPDATE",
               "true", _BOUNDED),
        Policy("goal_requests", "goal_requests_purge", "PERMISSIVE", PURGE_ROLE, "DELETE", _EXPIRED, None),
        Policy("goal_requests", "goal_requests_purge_limit", "RESTRICTIVE", PURGE_ROLE, "DELETE", _EXPIRED, None),
    }
)  # fmt: skip

# Exists only inside the uncommitted transaction of migration 0003.
BACKFILL_POLICY = "m0003_backfill"


def policies() -> frozenset[Policy]:
    """Every policy of the database: one per tenant table, plus the role-bound ones."""
    tenant = {
        Policy(t, f"{t}_tenant_isolation", "PERMISSIVE", "public", "ALL", expr, expr)
        for t in TENANT_POLICY_TABLES
        for expr in [tenant_policy_expr("id" if t == "tenants" else "tenant_id")]
    }
    return ROLE_BOUND_POLICIES | tenant


# ---- receipt constraints (design 2.2, SR-84, SR-86) ----------------------------------------
RECEIPT_CONSTRAINTS: dict[str, str] = {
    "outbox_events_published_needs_receipt": "CHECK (((published_at IS NULL) = (delivered_by IS NULL)))",
    "outbox_events_receipt_fk": (
        "FOREIGN KEY (tenant_id, delivered_by, id) REFERENCES consumer_inbox(tenant_id, consumer, event_id)"
    ),
}

# ---- role attributes and settings (design 1.1) ---------------------------------------------
ROLE_ATTRIBUTES: dict[str, RoleAttributes] = {
    APP_ROLE: RoleAttributes(),
    RELAY_ROLE: RoleAttributes(connection_limit=5),
    PURGE_ROLE: RoleAttributes(connection_limit=1),
    MONITOR_ROLE: RoleAttributes(connection_limit=2),
}
ROLE_SETTINGS: dict[str, frozenset[str]] = {
    APP_ROLE: frozenset(),
    RELAY_ROLE: frozenset(
        {"statement_timeout=15s", "lock_timeout=5s", "idle_in_transaction_session_timeout=15s"}
    ),
    PURGE_ROLE: frozenset(
        {"statement_timeout=60s", "lock_timeout=5s", "idle_in_transaction_session_timeout=15s"}
    ),
    # default_transaction_read_only is a convenience: a session can switch it off. The boundary is
    # that the role has no write grant.
    MONITOR_ROLE: frozenset(
        {"default_transaction_read_only=on", "statement_timeout=15s", "lock_timeout=5s",
         "idle_in_transaction_session_timeout=15s"}
    ),
}  # fmt: skip

# ---- reading the live catalog --------------------------------------------------------------
_GRANTS_SQL = text(
    """
    SELECT coalesce(g.rolname::text, 'PUBLIC'), c.relname::text, '*',
           x.privilege_type || CASE WHEN x.is_grantable THEN ' WITH GRANT OPTION' ELSE '' END
      FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) x LEFT JOIN pg_roles g ON g.oid = x.grantee
     WHERE c.relnamespace = 'public'::regnamespace AND x.grantee <> c.relowner
    UNION
    SELECT coalesce(g.rolname::text, 'PUBLIC'), c.relname::text, a.attname::text,
           x.privilege_type || CASE WHEN x.is_grantable THEN ' WITH GRANT OPTION' ELSE '' END
      FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
           CROSS JOIN LATERAL aclexplode(a.attacl) x LEFT JOIN pg_roles g ON g.oid = x.grantee
     WHERE c.relnamespace = 'public'::regnamespace AND x.grantee <> c.relowner AND NOT a.attisdropped
    """
)
# They create a large object: data outside every table, so outside our grants and row security.
LARGE_OBJECT_WRITERS = ("lo_create", "lo_creat", "lo_from_bytea")
# ``proacl`` is NULL until the first GRANT or REVOKE, and then PUBLIC may execute: acldefault says so.
_FUNCTIONS_SQL = text(
    f"""
    SELECT coalesce(g.rolname::text, 'PUBLIC'), p.proname::text
      FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) x
           LEFT JOIN pg_roles g ON g.oid = x.grantee
     WHERE p.pronamespace = 'pg_catalog'::regnamespace AND x.grantee <> p.proowner
       AND p.proname IN ({", ".join(f"'{name}'" for name in LARGE_OBJECT_WRITERS)})
    """  # noqa: S608 - constants of this file
)
_POLICIES_SQL = text(
    """
    SELECT tablename::text, policyname::text, permissive, array_to_string(roles, ','), cmd, qual, with_check
      FROM pg_policies WHERE schemaname = 'public'
    """
)
_CONSTRAINTS_SQL = text(
    """
    SELECT conname::text, pg_get_constraintdef(oid), convalidated
      FROM pg_constraint WHERE conrelid = to_regclass('public.outbox_events')
    """
)
_ATTRIBUTES_SQL = text(
    """
    SELECT r.rolcanlogin, r.rolsuper, r.rolbypassrls, r.rolinherit, r.rolcreaterole, r.rolcreatedb,
           r.rolreplication, r.rolconnlimit,
           (SELECT count(*) FROM pg_auth_members m WHERE m.member = r.oid OR m.roleid = r.oid) AS memberships,
           (SELECT count(*) FROM pg_shdepend d
             WHERE d.refclassid = 'pg_authid'::regclass AND d.refobjid = r.oid AND d.deptype = 'o') AS owned,
           (SELECT s.setconfig FROM pg_db_role_setting s WHERE s.setrole = r.oid AND s.setdatabase = 0) AS settings
      FROM pg_roles r WHERE r.rolname = :role
    """
)
# These roles are test-only and are checked elsewhere (D-06, Q-84).
_IGNORED_GRANTEES = frozenset({"revenueos_qa_inspector"})


def _diff(label: str, want: frozenset[Any], got: frozenset[Any]) -> list[str]:
    lines = [f"missing {label}: {' '.join(str(v) for v in item)}" for item in want - got]
    lines += [f"unexpected {label}: {' '.join(str(v) for v in item)}" for item in got - want]
    return sorted(lines)


def _wanted_grants(purge_granted: bool) -> frozenset[Grant]:
    return GRANTS if purge_granted else GRANTS - {PURGE_GRANT}


class _Live(NamedTuple):
    """What the queries above returned, from a connection or from the JSON of ``snapshot_sql``."""

    grants: frozenset[Grant]
    policies: frozenset[Policy]
    constraints: dict[str, tuple[str, bool]]
    functions: frozenset[tuple[str, str]]  # grantee, function
    roles: dict[str, Sequence[Any] | None]  # the row of _ATTRIBUTES_SQL, None if the role is missing


def _live(
    grants: Sequence[Sequence[Any]],
    policy_rows: Sequence[Sequence[Any]],
    constraints: Sequence[Sequence[Any]],
    functions: Sequence[Sequence[Any]],
    roles: dict[str, Sequence[Any] | None],
) -> _Live:
    return _Live(
        frozenset(Grant(*row) for row in grants if row[0] not in _IGNORED_GRANTEES),
        frozenset(Policy(*row) for row in policy_rows),
        {name: (definition, valid) for name, definition, valid in constraints},
        frozenset((grantee, name) for grantee, name in functions),
        roles,
    )


def _role_row(conn: Connection, role: str) -> Sequence[Any] | None:
    return conn.execute(_ATTRIBUTES_SQL, {"role": role}).one_or_none()


def _read(conn: Connection, roles: Sequence[str]) -> _Live:
    return _live(
        conn.execute(_GRANTS_SQL).all(),
        conn.execute(_POLICIES_SQL).all(),
        conn.execute(_CONSTRAINTS_SQL).all(),
        conn.execute(_FUNCTIONS_SQL).all(),
        {role: _role_row(conn, role) for role in roles},
    )


def _receipt_differences(live: _Live) -> list[str]:
    out: list[str] = []
    for name, definition in RECEIPT_CONSTRAINTS.items():
        if name not in live.constraints:
            out.append(f"missing constraint: {name}")
        elif live.constraints[name] != (definition, True):
            have, valid = live.constraints[name]
            out.append(f"changed constraint: {name} {have} validated={valid}")
    return out


def _attribute_differences(role: str, row: Sequence[Any] | None) -> list[str]:
    if row is None:
        return [f"missing role: {role}"]
    got, want = RoleAttributes(*row[:10]), ROLE_ATTRIBUTES[role]
    out = [
        f"role {role}: {name} is {have}, expected {expected}"
        for name, have, expected in zip(RoleAttributes._fields, got, want, strict=True)
        if have != expected
    ]
    settings = row[10] or ()
    if frozenset(settings) != ROLE_SETTINGS[role]:
        out.append(f"role {role}: settings are {sorted(settings)}, expected {sorted(ROLE_SETTINGS[role])}")
    return out


def attribute_differences(conn: Connection, role: str) -> list[str]:
    """Attributes, connection limit, memberships, owned objects and settings of one role."""
    if role not in ROLE_ATTRIBUTES:
        return [f"unknown role: {role}"]
    return _attribute_differences(role, _role_row(conn, role))


def _catalog_differences(live: _Live, purge_granted: bool) -> list[str]:
    out = _diff("grant", _wanted_grants(purge_granted), live.grants)
    out += _diff("policy", policies(), live.policies)
    out += _receipt_differences(live)
    out += _diff("EXECUTE grant", frozenset(), live.functions)
    for role in ROLE_ATTRIBUTES:
        out += _attribute_differences(role, live.roles[role])
    return out


def catalog_differences(conn: Connection, *, purge_granted: bool) -> list[str]:
    """Every difference between the database and this file. Empty means equal.

    ``purge_granted`` says whether operator step B has run. A grant to any role that this file
    does not name is a difference too; only the test-only inspector is left out.
    """
    return _catalog_differences(_read(conn, list(ROLE_ATTRIBUTES)), purge_granted)


def role_differences(conn: Connection, role: str, *, purge_granted: bool = True) -> list[str]:
    """Startup check for the process that connects as ``role``: its grants (and any grant to
    PUBLIC, large objects included), its attributes, every policy on the tables it can reach, and for the relay the two
    receipt constraints. Empty means equal; a process must refuse to start otherwise."""
    if role not in ROLE_ATTRIBUTES:
        return [f"unknown role: {role}"]
    live = _read(conn, [role])
    grantees = {role, "PUBLIC"}
    want = frozenset(g for g in _wanted_grants(purge_granted) if g.role == role)
    out = _diff("grant", want, frozenset(g for g in live.grants if g.role in grantees))
    out += _diff("EXECUTE grant", frozenset(), frozenset(f for f in live.functions if f[0] in grantees))
    tables = {g.table for g in GRANTS if g.role == role}
    out += _diff(
        "policy",
        frozenset(p for p in policies() if p.table in tables),
        frozenset(p for p in live.policies if p.table in tables),
    )
    if role == RELAY_ROLE:
        out += _receipt_differences(live)
    return out + _attribute_differences(role, live.roles[role])


# ---- the same check without a connection of our own (operator step) --------------------------
def snapshot_sql() -> str:
    """One statement that returns the live catalog as one JSON object."""

    def rows(query: str, columns: int) -> str:
        names = ", ".join(f"c{i}" for i in range(columns))  # row_to_json keeps their order
        # S608: every part is a constant of this file; nothing comes from outside.
        return f"(SELECT coalesce(json_agg(row_to_json(q)), '[]') FROM ({query.strip()}) q ({names}))"  # noqa: S608

    parts = {
        "grants": rows(str(_GRANTS_SQL), len(Grant._fields)),
        "policies": rows(str(_POLICIES_SQL), len(Policy._fields)),
        "constraints": rows(str(_CONSTRAINTS_SQL), 3),
        "functions": rows(str(_FUNCTIONS_SQL), 2),
    } | {
        role: rows(str(_ATTRIBUTES_SQL).replace(":role", f"'{role}'"), len(RoleAttributes._fields) + 1)
        for role in ROLE_ATTRIBUTES
    }
    return "SELECT json_build_object(" + ", ".join(f"'{key}', {sql}" for key, sql in parts.items()) + ")"


def _from_snapshot(document: str) -> _Live:
    data = {key: [list(row.values()) for row in found] for key, found in json.loads(document).items()}
    roles: dict[str, Sequence[Any] | None] = {r: (data[r][0] if data[r] else None) for r in ROLE_ATTRIBUTES}
    return _live(data["grants"], data["policies"], data["constraints"], data["functions"], roles)


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["sql"]:
        print(snapshot_sql())
        return 0
    if args != ["compare"]:
        print("usage: role_catalog sql | compare", file=sys.stderr)
        return 1
    try:
        found = _catalog_differences(_from_snapshot(sys.stdin.read()), purge_granted=True)
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"the live catalog could not be read ({type(error).__name__})", file=sys.stderr)
        return 1
    for line in found:
        print(line, file=sys.stderr)
    return 1 if found else 0
