"""Engine factory for runtime (API/worker) connections.

* ``application_name`` is set on every connection (H-SEC-3: the API passes
  ``revenueos-api`` so S01-SEC-10 can observe its role in ``pg_stat_activity``).
* ``pool_size`` is explicit (H-SEC-5: ``REVENUEOS_DB_POOL_SIZE``).
* ``lock_timeout`` is set per connection (H-SEC-6, D-09 default 5000 ms).
* On every pool checkout the connection is checked for a leaked session-level
  ``app.tenant_id``; a dirty connection is invalidated, never reused.
* By default runs ``assert_db_role_safe(conn, migration_role=...)`` once before
  returning the engine; ``migration_role`` defaults to ``resolve_migration_role()``.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Engine, create_engine, event, exc

from .dsn import assert_dsn_user_allowed, to_sqlalchemy_url
from .roles import assert_db_role_safe, resolve_migration_role

__all__ = ["create_app_engine"]

DEFAULT_LOCK_TIMEOUT_MS = 5000


def create_app_engine(
    dsn: str,
    *,
    application_name: str,
    pool_size: int = 5,
    lock_timeout_ms: int = DEFAULT_LOCK_TIMEOUT_MS,
    check_role: bool = True,
    migration_role: str | None = None,
) -> Engine:
    assert_dsn_user_allowed(dsn)
    if not (1 <= pool_size <= 100):
        raise ValueError("pool_size must be in 1..100")
    if not (1 <= lock_timeout_ms <= 600_000):
        raise ValueError("lock_timeout_ms must be in 1..600000")
    engine = create_engine(
        to_sqlalchemy_url(dsn),
        pool_size=pool_size,
        max_overflow=0,
        pool_pre_ping=True,
        connect_args={
            "application_name": application_name,
            "options": f"-c lock_timeout={int(lock_timeout_ms)}",
        },
    )

    @event.listens_for(engine, "checkout")
    def _no_leaked_tenant(dbapi_conn: Any, _record: Any, _proxy: Any) -> None:
        cur = dbapi_conn.cursor()
        try:
            cur.execute("SELECT current_setting('app.tenant_id', true)")
            (value,) = cur.fetchone()
        finally:
            cur.close()
        dbapi_conn.rollback()  # leave no implicit transaction open
        if value not in (None, ""):
            # DisconnectionError makes the pool discard this connection and retry.
            raise exc.DisconnectionError("leaked session-level tenant context")

    if check_role:
        with engine.connect() as conn:
            assert_db_role_safe(conn, migration_role=migration_role or resolve_migration_role())
            conn.rollback()
    return engine
