"""Tenant context: the ONLY sanctioned way to set ``app.tenant_id`` (D-05).

``tenant_transaction(engine_or_conn, tenant_id)`` opens a **new** transaction
and, as its first statement, runs::

    SELECT set_config('app.tenant_id', :tenant_id, true)

``is_local = true`` makes the value transaction-local: it disappears at COMMIT
or ROLLBACK, so a pooled connection never carries a tenant into the next
transaction. RLS policies read it with
``NULLIF(current_setting('app.tenant_id', true), '')::uuid``, so a missing or
reset value yields NULL and every policy predicate is false (0 rows, INSERT
rejected).

Rules enforced here:

* ``tenant_id`` must be a ``uuid.UUID`` (not a string), and not the nil UUID.
  The caller derives it from the authenticated principal only (A-01).
* The value is always a bound parameter, never formatted into SQL.
* A connection that is already inside a transaction is refused: the context
  must be set at the start of the transaction it protects.
* A session-level tenant value (left by forbidden non-transaction-local code)
  is detected and refused before the new context is applied.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, Engine, text

__all__ = ["TenantContextError", "tenant_transaction"]

_READ_SQL = text("SELECT current_setting('app.tenant_id', true)")
_SET_SQL = text("SELECT set_config('app.tenant_id', :tenant_id, true)")


class TenantContextError(RuntimeError):
    """Tenant context could not be established safely (fail closed)."""


def _validate(tenant_id: object) -> str:
    if not isinstance(tenant_id, uuid.UUID):
        raise TypeError("tenant_id must be a uuid.UUID derived from the authenticated principal")
    if tenant_id.int == 0:
        raise TenantContextError("nil UUID is not a tenant")
    return str(tenant_id)


def _apply(conn: Connection, tid: str) -> None:
    prior = conn.execute(_READ_SQL).scalar_one()
    if prior not in (None, ""):
        # A session-level SET leaked into this connection. Refuse (do not overwrite).
        raise TenantContextError("connection carries a session-level app.tenant_id; refusing")
    applied = conn.execute(_SET_SQL, {"tenant_id": tid}).scalar_one()
    if applied != tid:
        raise TenantContextError("tenant context was not applied")


@contextmanager
def tenant_transaction(engine_or_conn: Engine | Connection, tenant_id: uuid.UUID) -> Iterator[Connection]:
    """Yield a connection inside a transaction scoped to ``tenant_id``.

    Commits on normal exit, rolls back on exception. With an ``Engine`` a
    connection is checked out for the duration and returned afterwards.
    """
    tid = _validate(tenant_id)
    if isinstance(engine_or_conn, Engine):
        with engine_or_conn.connect() as conn, conn.begin():
            _apply(conn, tid)
            yield conn
        return
    if isinstance(engine_or_conn, Connection):
        if engine_or_conn.in_transaction():
            raise TenantContextError(
                "connection is already in a transaction; tenant context must start a new one"
            )
        with engine_or_conn.begin():
            _apply(engine_or_conn, tid)
            yield engine_or_conn
        return
    raise TypeError("engine_or_conn must be a SQLAlchemy Engine or Connection")
