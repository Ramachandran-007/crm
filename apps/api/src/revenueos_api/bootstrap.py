"""Process bootstrap: configuration, ONE startup guard, DB engine, verifier, store.

``build_runtime(env)`` runs BEFORE the HTTP server binds its port. It calls the startup guard
``assert_profile_safety()`` exactly once and no component check of its own (S01-ratified §1.1,
SR-09), so the order of the checks lives in one place (``profile_safety``):

1. ``Settings.from_env`` (``ConfigError`` on a bad value) and load the verification key;
2. ``assert_profile_safety(env, verification_key=key, engine=<factory>, db_wait_s=...)``:
   checks 1-7 in order. The engine factory (``application_name=revenueos-api``,
   ``REVENUEOS_DB_POOL_SIZE``, ``REVENUEOS_DB_LOCK_TIMEOUT_MS``) is only called after checks 1-6
   (6 = ``spend_window_tz``) and the pre-connect part of check 7 passed; the guard then waits up to
   ``REVENUEOS_DB_STARTUP_WAIT_S`` for PostgreSQL and runs check 7 on the connected role;
3. only when ``REVENUEOS_ENV=test`` and ``REVENUEOS_FAULT_INJECT`` is set: import the fault module.

The run command (``cli``) runs checks 1-3 once before step 1 as an early exit (same functions).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Final

from sqlalchemy import Engine

from revenueos_persistence import ForbiddenDatabaseUserError, create_app_engine

from .app import Runtime
from .config import APP_DSN_ENV, APPLICATION_NAME, FAULT_INJECT_ENV, ConfigError, Settings
from .keys import KeyLoadError, load_verification_key
from .profile_safety import DatabaseUnavailableAtStartup, ProfileSafetyError, assert_profile_safety
from .store import GoalStore
from .tokens import TokenVerifierConfig

__all__ = ["FAULT_MODULE", "DatabaseUnavailableAtStartup", "build_runtime"]

FAULT_MODULE: Final = "revenueos_api.fault_inject"  # H-SEC-8

log = logging.getLogger("revenueos_api.startup")


def build_runtime(env: Mapping[str, str]) -> tuple[Settings, Runtime]:
    settings = Settings.from_env(env)
    try:
        key = load_verification_key(settings.token_public_key_file)
    except KeyLoadError as exc:
        raise ConfigError("REVENUEOS_TOKEN_PUBLIC_KEY_FILE", str(exc)) from None

    built: list[Engine] = []

    def engine_factory() -> Engine:
        # Called by the guard only after checks 1-6 and check 7 (pre-connect) passed.
        try:
            engine = create_app_engine(
                settings.app_database_url,
                application_name=APPLICATION_NAME,
                pool_size=settings.db_pool_size,
                lock_timeout_ms=settings.db_lock_timeout_ms,
                check_role=False,  # check 7 (connected) is run by the guard, with the startup wait
            )
        except ForbiddenDatabaseUserError:  # unreachable after check 7 pre-connect; fail closed anyway
            raise ProfileSafetyError("db_role", "the app DSN names a forbidden database user") from None
        except ValueError:
            raise ConfigError(APP_DSN_ENV, "must be a postgresql:// URL with an explicit user") from None
        built.append(engine)
        return engine

    profile = assert_profile_safety(
        env, verification_key=key, engine=engine_factory, db_wait_s=settings.db_startup_wait_s
    )
    if len(built) != 1:  # the guard must have built (and checked) exactly one engine
        raise RuntimeError("startup guard did not run the connected role check")
    engine = built[0]

    fault_hook = None
    if profile == "test" and FAULT_INJECT_ENV in env:
        # A plain import statement (not importlib) so `python -X importtime` /
        # PYTHONPROFILEIMPORTTIME reports it: S01-SEC-69's positive control relies on that.
        from . import fault_inject

        if fault_inject.__name__ != FAULT_MODULE:  # keep the documented H-SEC-8 name honest
            raise RuntimeError("fault module name drifted from FAULT_MODULE")
        fault_hook = fault_inject.build_fault_hook(env[FAULT_INJECT_ENV])

    runtime = Runtime(
        store=GoalStore(engine, fault_hook=fault_hook, spend_window_tz=settings.spend_window_tz),
        verifier=TokenVerifierConfig.from_settings(settings, key),
        limit_hook=fault_hook,
        request_hook=fault_hook,
        on_shutdown=engine.dispose,
    )
    log.info(
        "startup checks passed",
        extra={
            "event": "startup",
            "profile": settings.profile,
            "host": settings.host,
            "port": settings.port,
            "pool_size": settings.db_pool_size,
            "lock_timeout_ms": settings.db_lock_timeout_ms,
            "fault_inject": fault_hook.point if fault_hook is not None else None,
            "key_fingerprint_16": key.fingerprint[:16],
            # Loaded by the guard (check spend_window_tz); not a secret.
            "spend_window_tz": settings.spend_window_tz,
        },
    )
    return settings, runtime
