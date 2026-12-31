"""``revenueos-relay [--once]`` and ``revenueos-purge`` (S02 design section 10)."""

from __future__ import annotations

import logging
from collections.abc import Mapping

import sqlalchemy.exc as sa_exc

from revenueos_persistence.role_catalog import APP_ROLE, PURGE_ROLE, RELAY_ROLE

from .config import (
    APP_DSN_ENV,
    PURGE,
    PURGE_DSN_ENV,
    RELAY,
    RELAY_DSN_ENV,
    RelaySettings,
    required_dsn,
    startup_wait_seconds,
    temporal_address,
)
from .consumer import SUBSCRIBED
from .db import is_transient, one_connection_engine, sqlstate
from .dispatcher import Dispatcher
from .process import EXIT_CONFIG, EXIT_DB_UNAVAILABLE, EXIT_UNEXPECTED, StopFlag, guarded, load_faults, usage
from .purge import purge_expired_keys
from .queue import OutboxQueue
from .relay import Relay
from .safety import (
    DatabaseUnavailable,
    check_consumers,
    check_dsn_user,
    check_environment,
    check_role,
    check_same_database,
)

log = logging.getLogger("revenueos_workers.process")


def relay_main(argv: list[str] | None = None) -> int:
    args = usage(argv, ("--once",))
    if args is None:
        return EXIT_CONFIG
    return guarded(lambda env: _relay(env, once=bool(args)))


def _relay(env: Mapping[str, str], *, once: bool) -> int:
    stop = StopFlag()
    stop.install(RELAY.name)
    profile = check_environment(env, RELAY)
    settings = RelaySettings.from_env(env)
    wait_s = startup_wait_seconds(env, 30)
    check_consumers([c.name for c in SUBSCRIBED])
    relay_dsn, app_dsn = required_dsn(env, RELAY_DSN_ENV), required_dsn(env, APP_DSN_ENV)
    check_dsn_user(RELAY_DSN_ENV, relay_dsn, RELAY_ROLE)
    check_dsn_user(APP_DSN_ENV, app_dsn, APP_ROLE)
    faults = load_faults(env, settings.lease_ms)
    consumer = SUBSCRIBED[0](temporal_address(env))  # connects at the first event: Temporal may be away now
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
                "component": RELAY.name,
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
            Dispatcher(app_engine, consumer, timeout_seconds=settings.dispatch_timeout_seconds, faults=faults),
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
        consumer.close()
        relay_engine.dispose()
        app_engine.dispose()


def purge_main(argv: list[str] | None = None) -> int:
    if usage(argv, ()) is None:
        return EXIT_CONFIG
    return guarded(_purge)


def _purge(env: Mapping[str, str]) -> int:
    check_environment(env, PURGE)
    wait_s = startup_wait_seconds(env, 0)
    dsn = required_dsn(env, PURGE_DSN_ENV)
    check_dsn_user(PURGE_DSN_ENV, dsn, PURGE_ROLE)
    faults = load_faults(env)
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
