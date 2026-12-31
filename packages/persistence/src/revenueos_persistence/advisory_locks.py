"""Rows that many effects hold shared, and the gate in front of each. Every advisory lock of the product is taken here.

**Why a gate (SR-153).** Whoever changes such a row has to wait for the effects that are running, and no longer. The row lock
alone does not give that: a new ``FOR SHARE`` passes an ``UPDATE`` that is already waiting, so under load the change could wait
without end. PostgreSQL gives an advisory lock in the order of asking. So an effect takes the gate shared and then the row, both
in ``share_row``, and whoever changes the row takes the gate alone first: effects that ask later wait behind the change, and
then they see it.

**Always the gate before the row**, on both sides. The other order can deadlock.

**Who may take one.** Only the app and the owner role, and only until the end of the transaction. PostgreSQL gives the right to
every role; operator step ``s04-operator.sh lock-rights`` takes it away in each database, and the gate relies on that: any other
program of ours, taken over, could otherwise hold a tenant's gate without end. ``role_catalog.ADVISORY_RIGHTS`` is the reviewed
list, and every program compares it with the database before it starts.

The gate only orders those who use it, and one path without it brings the long waits back. So ``tests/ci/check_shared_rows.py``
refuses any other place that locks such a row or takes an advisory lock. The gate protects nothing by itself: the row lock
does. SQL that changes the row without the gate still lets no effect follow it, but it can wait without end.

**A new kind of row** is one more ``SharedRow``: a class number of its own and the statement that locks the row, and an entry in
that check. S07 plans the platform's row and S09 the users' (several users: one call each, in the order of their IDs).

PostgreSQL knows an advisory lock by two whole numbers, here the class and a key. Two rows with the same key wait for each other
now and then, and nothing else happens. 5001 is planned for S05, 5009 and 5010 for S09. All locks here end with the transaction,
never with the session.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import Connection, Row, TextClause, text

__all__ = ["TENANT", "SharedRow", "hold_gate", "hold_tenant_gate", "lock_key", "share_row", "share_tenant", "who_blocks", "who_holds"]


@dataclass(frozen=True)
class SharedRow:
    """``row_sql`` locks one row of ``table`` ``FOR SHARE`` and reads what the effect has to know of it."""

    lock_class: int
    table: str
    row_sql: TextClause


# FOR SHARE is permitted by the right to update tenants.effect_lock, which can hold one value only (migration 0005).
TENANT: Final = SharedRow(5002, "tenants", text("SELECT status FROM tenants WHERE id = :tenant_id FOR SHARE"))

_SHARED_SQL: Final = text("SELECT pg_advisory_xact_lock_shared(CAST(:class AS integer), CAST(:key AS integer))")
_ALONE_SQL: Final = text("SELECT pg_advisory_xact_lock(CAST(:class AS integer), CAST(:key AS integer))")


def lock_key(row_id: uuid.UUID) -> int:
    """The first 4 bytes of SHA-256 over the 16 bytes of the ID, as a signed whole number, highest byte first.

    Not PostgreSQL's ``hashtext``: its result may change with a version, and then two sides could use two keys.
    """
    return int.from_bytes(hashlib.sha256(row_id.bytes).digest()[:4], "big", signed=True)


def share_row(conn: Connection, kind: SharedRow, key: int, params: Mapping[str, Any]) -> Row[Any] | None:
    """For an effect: the gate, then the row, both shared until the transaction ends. ``None`` if there is no such row.

    Effects do not wait for each other. Asking again in the same transaction never waits, also if somebody waits for the gate.
    """
    conn.execute(_SHARED_SQL, {"class": kind.lock_class, "key": key})
    return conn.execute(kind.row_sql, params).one_or_none()


def hold_gate(conn: Connection, kind: SharedRow, key: int) -> None:
    """For a change of the row: the gate alone, before the write. Set a ``lock_timeout`` first."""
    conn.execute(_ALONE_SQL, {"class": kind.lock_class, "key": key})


def who_holds(kind: SharedRow, key: int) -> str:
    """A query that only reads: which sessions have the gate, wait for it, or have locked or written a row of the table.

    ``state`` and ``xact_start`` of other roles' sessions are empty unless an administrator asks. PostgreSQL does not show here how
    a row is locked, so this also names a session that only inserted a row which points to the table. That one is in nobody's way.
    """
    return (
        "SELECT l.pid, l.virtualtransaction, l.locktype, l.mode, l.granted, "  # noqa: S608 - filled in: constants of this file and a number
        "a.usename, a.application_name, a.state, a.xact_start "
        "FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid "
        "WHERE l.database = (SELECT oid FROM pg_database WHERE datname = current_database()) "
        f"AND ((l.locktype = 'advisory' AND l.objsubid = 2 AND l.classid = '{kind.lock_class}' AND l.objid = '{key % 2**32}') "
        f"OR (l.relation = '{kind.table}'::regclass AND l.mode IN ('RowShareLock', 'RowExclusiveLock'))) "
        "ORDER BY a.xact_start;"
    )


def who_blocks(program: str) -> str:
    """A query that only reads: which sessions ``program`` waits for at this moment. Exact, but empty when it does not wait."""
    if not re.fullmatch(r"[a-z-]+", program):
        raise ValueError("not the name of one of our programs")
    return (
        "SELECT w.pid AS waiting, b.pid, b.usename, b.application_name, b.state, b.xact_start "  # noqa: S608 - a checked name
        "FROM pg_stat_activity w CROSS JOIN LATERAL unnest(pg_blocking_pids(w.pid)) AS p(pid) JOIN pg_stat_activity b ON b.pid = p.pid "
        f"WHERE w.datname = current_database() AND w.application_name = '{program}' ORDER BY b.xact_start;"
    )


def share_tenant(conn: Connection, tenant_id: uuid.UUID) -> str:
    """Hold the tenant for an effect and return its status."""
    row = share_row(conn, TENANT, lock_key(tenant_id), {"tenant_id": tenant_id})
    if row is None:
        raise LookupError("no such tenant in this transaction's context")
    return str(row.status)


def hold_tenant_gate(conn: Connection, tenant_id: uuid.UUID) -> None:
    """Before a change of the tenant's status."""
    hold_gate(conn, TENANT, lock_key(tenant_id))
