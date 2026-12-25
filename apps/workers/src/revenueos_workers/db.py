"""Engines and the sorting of database errors."""

from __future__ import annotations

from typing import Final

import sqlalchemy.exc as sa_exc
from sqlalchemy import Engine

from revenueos_persistence import create_app_engine

# The server or the connection is gone, or the statement met contention: later it can work.
_TRANSIENT_CLASSES: Final = ("08", "53", "57")
_TRANSIENT_STATES: Final = frozenset({"55P03", "40001", "40P01", "25P03", "25P04"})
TIMEOUT_STATES: Final = frozenset({"57014", "25P03", "25P04"})
RECEIPT_STATES: Final = frozenset({"23503", "23514"})


def one_connection_engine(dsn: str, application_name: str) -> Engine:
    """At most one connection. The caller checks the role before any work."""
    return create_app_engine(dsn, application_name=application_name, pool_size=1, check_role=False)


def sqlstate(exc: BaseException) -> str | None:
    state = getattr(getattr(exc, "orig", None), "sqlstate", None)
    return state if isinstance(state, str) else None


def is_transient(exc: BaseException) -> bool:
    if isinstance(exc, (sa_exc.TimeoutError, sa_exc.DisconnectionError)):
        return True
    if not isinstance(exc, sa_exc.DBAPIError):
        return False
    state = sqlstate(exc)
    if state is None:  # no answer from the server: refused, closed or reset
        return exc.connection_invalidated or isinstance(exc, (sa_exc.OperationalError, sa_exc.InterfaceError))
    return exc.connection_invalidated or state[:2] in _TRANSIENT_CLASSES or state in _TRANSIENT_STATES
