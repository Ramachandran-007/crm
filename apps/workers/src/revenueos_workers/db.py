"""Engines and the sorting of database errors."""

from __future__ import annotations

from typing import Any, Final

import sqlalchemy.exc as sa_exc
from sqlalchemy import Engine, event

from revenueos_persistence import create_app_engine

# The server or the connection is gone, or the statement met contention: later it can work.
_TRANSIENT_CLASSES: Final = ("08", "53", "57")
_TRANSIENT_STATES: Final = frozenset({"55P03", "40001", "40P01", "25P03", "25P04"})
TIMEOUT_STATES: Final = frozenset({"57014", "25P03", "25P04"})
CONNECT_SECONDS: Final = 5
RECEIPT_STATES: Final = frozenset({"23503", "23514"})


def one_connection_engine(dsn: str, application_name: str) -> Engine:
    """At most one connection. The caller checks the role before any work."""
    return create_app_engine(dsn, application_name=application_name, pool_size=1, check_role=False)


def agent_engine(dsn: str, application_name: str, connections: int) -> Engine:
    """The parameters of a statement can be a model answer, so no error of this engine holds them. And a server that does
    not answer cannot keep a new connection, and so the end of the process, waiting for two minutes (psycopg's default)."""
    engine = create_app_engine(dsn, application_name=application_name, pool_size=connections, check_role=False)
    engine.hide_parameters = True

    @event.listens_for(engine, "do_connect")
    def _limit(_dialect: Any, _record: Any, _args: Any, options: dict[str, Any]) -> None:
        options["connect_timeout"] = CONNECT_SECONDS
        options["tcp_user_timeout"] = CONNECT_SECONDS * 1000

    return engine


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
