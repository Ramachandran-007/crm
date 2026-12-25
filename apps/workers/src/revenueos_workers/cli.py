"""``revenueos-relay [--once]`` and ``revenueos-purge`` (design section 10).

A refusal prints exactly one line on stderr, without any value:
``startup_refused:config:<VAR>`` or ``startup_refused:usage`` (exit 2),
``profile_safety_refused:<check>`` (exit 3), ``startup_refused:db_unavailable`` (exit 7).
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable, Mapping
from typing import Final

import sqlalchemy.exc as sa_exc

from revenueos_persistence.role_catalog import APP_ROLE, PURGE_ROLE, RELAY_ROLE

from .config import (
    APP_DSN_ENV,
    FAULT_INJECT_ENV,
    PURGE_DSN_ENV,
    PURGE_FAULT_POINTS,
    RELAY_DSN_ENV,
    RELAY_FAULT_POINTS,
    ConfigError,
    RelaySettings,
    required_dsn,
    startup_wait_seconds,
)
from .consumer import SUBSCRIBED
from .db import is_transient, one_connection_engine, sqlstate
from .dispatcher import Dispatcher
from .faults import Faults
from .jsonlog import configure_logging, log_unexpected
from .purge import purge_expired_keys
from .queue import OutboxQueue
from .relay import EXIT_DB_UNAVAILABLE, Relay, StopFlag
from .safety import (
    DatabaseUnavailable,
    SafetyError,
    check_consumers,
    check_dsn_user,
    check_environment,
    check_role,
    check_same_database,
)

EXIT_UNEXPECTED: Final = 1
EXIT_CONFIG: Final = 2
EXIT_REFUSED: Final = 3

log = logging.getLogger("revenueos_workers.process")


def _faults(env: Mapping[str, str], lease_ms: int = 0) -> Faults:
    if FAULT_INJECT_ENV not in env:
        return Faults()
    from . import fault_inject  # only here, only in the test profile (checked before)

    return fault_inject.build_faults(env, lease_ms)


def _guarded(run: Callable[[Mapping[str, str]], int]) -> int:
    def refuse(line: str, code: int) -> int:
        print(line, file=sys.stderr, flush=True)
        return code

    configure_logging()
    try:
        return run(dict(os.environ))
    except ConfigError as exc:
        return refuse(f"startup_refused:config:{exc.var}", EXIT_CONFIG)
    except SafetyError as exc:
        return refuse(f"profile_safety_refused:{exc.check}", EXIT_REFUSED)
    except DatabaseUnavailable:
        return refuse("startup_refused:db_unavailable", EXIT_DB_UNAVAILABLE)
    except Exception as exc:  # the class name only: the text can hold SQL values
        log_unexpected(type(exc), sqlstate(exc))
        return EXIT_UNEXPECTED


def _usage(argv: list[str] | None, allowed: tuple[str, ...]) -> list[str] | None:
    args = sys.argv[1:] if argv is None else argv
    if len(args) > 1 or any(a not in allowed for a in args):
        print("startup_refused:usage", file=sys.stderr, flush=True)
        return None
    return args


def relay_main(argv: list[str] | None = None) -> int:
    args = _usage(argv, ("--once",))
    if args is None:
        return EXIT_CONFIG
    return _guarded(lambda env: _relay(env, once=bool(args)))


def _relay(env: Mapping[str, str], *, once: bool) -> int:
    stop = StopFlag()
    stop.install()
    profile = check_environment(
        env, allowed_dsns=(RELAY_DSN_ENV, APP_DSN_ENV), fault_points=RELAY_FAULT_POINTS, local_only=True
    )
    settings = RelaySettings.from_env(env)
    wait_s = startup_wait_seconds(env, 30)
    check_consumers([c.name for c in SUBSCRIBED])
    relay_dsn, app_dsn = required_dsn(env, RELAY_DSN_ENV), required_dsn(env, APP_DSN_ENV)
    check_dsn_user(RELAY_DSN_ENV, relay_dsn, RELAY_ROLE)
    check_dsn_user(APP_DSN_ENV, app_dsn, APP_ROLE)
    faults = _faults(env, settings.lease_ms)
    relay_engine = one_connection_engine(relay_dsn, "revenueos-relay")
    app_engine = one_connection_engine(app_dsn, "revenueos-relay-dispatcher")
    try:
        check_role(relay_engine, RELAY_ROLE, env, wait_s=wait_s, stopped=stop)
        check_role(app_engine, APP_ROLE, env, wait_s=wait_s, stopped=stop)
        try:
            check_same_database(relay_engine, app_engine)
        except sa_exc.SQLAlchemyError as exc:
            if not is_transient(exc):
                raise
            raise DatabaseUnavailable from None
        log.info(
            "relay started",
            extra={
                "event": "startup",
                "mode": "once" if once else "loop",
                "profile": profile,
                "batch": settings.batch,
                "per_tenant": settings.per_tenant,
                "lease_ms": settings.lease_ms,
                "max_attempts": settings.max_attempts,
                "fault_inject": faults.point,
            },
        )
        relay = Relay(
            OutboxQueue(relay_engine, settings, faults),
            Dispatcher(app_engine, SUBSCRIBED[0], timeout_seconds=settings.dispatch_timeout_seconds, faults=faults),
            settings,
            stop=stop,
            faults=faults,
        )
        if once:
            return relay.run_once()
        relay.run_forever()
        log.info("relay stopped", extra={"event": "stop"})
        return 0
    finally:
        relay_engine.dispose()
        app_engine.dispose()


def purge_main(argv: list[str] | None = None) -> int:
    if _usage(argv, ()) is None:
        return EXIT_CONFIG
    return _guarded(_purge)


def _purge(env: Mapping[str, str]) -> int:
    check_environment(env, allowed_dsns=(PURGE_DSN_ENV,), fault_points=PURGE_FAULT_POINTS, local_only=False)
    wait_s = startup_wait_seconds(env, 0)
    dsn = required_dsn(env, PURGE_DSN_ENV)
    check_dsn_user(PURGE_DSN_ENV, dsn, PURGE_ROLE)
    faults = _faults(env)
    engine = one_connection_engine(dsn, "revenueos-purge")
    try:
        check_role(engine, PURGE_ROLE, env, wait_s=wait_s)
        deleted = purge_expired_keys(engine, faults)
    except sa_exc.SQLAlchemyError as exc:
        log.error(
            "purge failed, nothing deleted",
            extra={"event": "purge", "alert": "purge_failed", "exc_type": type(exc).__name__, "sqlstate": sqlstate(exc)},
        )
        return EXIT_DB_UNAVAILABLE if is_transient(exc) else EXIT_UNEXPECTED
    finally:
        engine.dispose()
    log.info("expired idempotency keys deleted", extra={"event": "purge", "count": deleted})
    return 0
