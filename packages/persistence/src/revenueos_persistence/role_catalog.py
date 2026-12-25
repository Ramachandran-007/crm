"""The reviewed role, grant and policy catalog of the database, as data (S02 ticket T2).

One source for the product catalog test (N-16, S02-SEC-01) and for the startup checks of the
new processes. The authority is ``docs/architecture/S02_DB_RELAY_DESIGN.md`` sections 1.1,
1.2, 1.4 and 2.2: change that section, get it reviewed, then change this file.

Everything not listed here is a difference, in both directions: ``catalog_differences``
returns one line per extra or missing grant, policy, attribute or receipt constraint.

* ``catalog_differences(conn, purge_granted=...)``: the whole catalog, all three roles.
* ``role_differences(conn, role, ...)``: one role, for that process's own startup check. It
  reads only system catalogs, so the relay and the purge role can run it themselves.

Grants are read from the ACLs (``relacl`` and ``attacl``), never with
``has_table_privilege``, which does not see column grants.
"""

from __future__ import annotations

from typing import Any, NamedTuple

from sqlalchemy import Connection, text

__all__ = [
    "APP_ROLE",
    "BACKFILL_POLICY",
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
    "catalog_differences",
    "policies",
    "role_differences",
    "tenant_policy_expr",
]

APP_ROLE = "revenueos_app"
RELAY_ROLE = "revenueos_relay"
PURGE_ROLE = "revenueos_purge"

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
    "goal_requests": ("SELECT", "INSERT"),
    "goals": ("SELECT", "INSERT"),
    "outbox_events": ("SELECT",),
    "tenants": ("SELECT",),
}

# Given by operator step B only, never by a migration (D-37).
PURGE_GRANT = Grant(PURGE_ROLE, "goal_requests", WHOLE_TABLE, "DELETE")

GRANTS: frozenset[Grant] = frozenset(
    [Grant(APP_ROLE, t, WHOLE_TABLE, p) for t, privileges in _APP_TABLE_GRANTS.items() for p in privileges]
    + [Grant(APP_ROLE, "goals", c, "UPDATE") for c in _GOAL_TRANSITION]
    + [Grant(APP_ROLE, "outbox_events", c, "INSERT") for c in _ENVELOPE]
    + [Grant(RELAY_ROLE, "outbox_events", c, "SELECT") for c in _RELAY_READ]
    + [Grant(RELAY_ROLE, "outbox_events", c, "UPDATE") for c in _RELAY_WRITE]
    + [PURGE_GRANT]
)

# ---- policies (design 1.4) -----------------------------------------------------------------
# How PostgreSQL deparses the D-05 expression.
_TENANT = "(NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid"
TENANT_POLICY_TABLES: tuple[str, ...] = (
    "audit_log", "consumer_inbox", "domain_events", "goal_requests", "goals", "outbox_events", "tenants",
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

ROLE_BOUND_POLICIES: frozenset[Policy] = frozenset(
    {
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
}
ROLE_SETTINGS: dict[str, frozenset[str]] = {
    APP_ROLE: frozenset(),
    RELAY_ROLE: frozenset(
        {"statement_timeout=15s", "lock_timeout=5s", "idle_in_transaction_session_timeout=15s"}
    ),
    PURGE_ROLE: frozenset(
        {"statement_timeout=60s", "lock_timeout=5s", "idle_in_transaction_session_timeout=15s"}
    ),
}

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


def _grants(conn: Connection) -> frozenset[Grant]:
    return frozenset(Grant(*row) for row in conn.execute(_GRANTS_SQL) if row[0] not in _IGNORED_GRANTEES)


def _policies(conn: Connection) -> frozenset[Policy]:
    return frozenset(Policy(*row) for row in conn.execute(_POLICIES_SQL))


def _receipt_differences(conn: Connection) -> list[str]:
    got = {name: (definition, valid) for name, definition, valid in conn.execute(_CONSTRAINTS_SQL)}
    out: list[str] = []
    for name, definition in RECEIPT_CONSTRAINTS.items():
        if name not in got:
            out.append(f"missing constraint: {name}")
        elif got[name] != (definition, True):
            out.append(f"changed constraint: {name} {got[name][0]} validated={got[name][1]}")
    return out


def _attribute_differences(conn: Connection, role: str) -> list[str]:
    row = conn.execute(_ATTRIBUTES_SQL, {"role": role}).one_or_none()
    if row is None:
        return [f"missing role: {role}"]
    got, want = RoleAttributes(*row[:10]), ROLE_ATTRIBUTES[role]
    out = [
        f"role {role}: {name} is {have}, expected {expected}"
        for name, have, expected in zip(RoleAttributes._fields, got, want, strict=True)
        if have != expected
    ]
    if frozenset(row.settings or ()) != ROLE_SETTINGS[role]:
        out.append(f"role {role}: settings are {sorted(row.settings or ())}, expected {sorted(ROLE_SETTINGS[role])}")
    return out


def catalog_differences(conn: Connection, *, purge_granted: bool) -> list[str]:
    """Every difference between the database and this file. Empty means equal.

    ``purge_granted`` says whether operator step B has run. A grant to any role that this file
    does not name is a difference too; only the test-only inspector is left out.
    """
    out = _diff("grant", _wanted_grants(purge_granted), _grants(conn))
    out += _diff("policy", policies(), _policies(conn))
    out += _receipt_differences(conn)
    for role in ROLE_ATTRIBUTES:
        out += _attribute_differences(conn, role)
    return out


def role_differences(conn: Connection, role: str, *, purge_granted: bool = True) -> list[str]:
    """Startup check for the process that connects as ``role``: its grants (and any grant to
    PUBLIC), its attributes, every policy on the tables it can reach, and for the relay the two
    receipt constraints. Empty means equal; a process must refuse to start otherwise."""
    if role not in ROLE_ATTRIBUTES:
        return [f"unknown role: {role}"]
    grantees = {role, "PUBLIC"}
    want = frozenset(g for g in _wanted_grants(purge_granted) if g.role == role)
    out = _diff("grant", want, frozenset(g for g in _grants(conn) if g.role in grantees))
    tables = {g.table for g in GRANTS if g.role == role}
    out += _diff(
        "policy",
        frozenset(p for p in policies() if p.table in tables),
        frozenset(p for p in _policies(conn) if p.table in tables),
    )
    if role == RELAY_ROLE:
        out += _receipt_differences(conn)
    return out + _attribute_differences(conn, role)
