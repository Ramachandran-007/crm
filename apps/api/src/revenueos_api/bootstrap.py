"""Process bootstrap: configuration, startup guard, DB engine, verifier, store.

``build_runtime(env)`` runs BEFORE the HTTP server binds its port:

1. ``assert_env_profile_safety`` (unknown_profile, inspector_url, fault_inject) - no I/O;
2. ``Settings.from_env`` (``ConfigError`` on a bad value);
3. load the verification key, then ``synthetic_key`` check;
4. build the engine (``application_name=revenueos-api``, ``REVENUEOS_DB_POOL_SIZE``,
   ``REVENUEOS_DB_LOCK_TIMEOUT_MS``) and run the ``db_role`` check, waiting up to
   ``REVENUEOS_DB_STARTUP_WAIT_S`` for PostgreSQL to accept connections;
5. only when ``REVENUEOS_ENV=test`` and ``REVENUEOS_FAULT_INJECT`` is set: import the fault module.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from typing import Final

import sqlalchemy.exc as sa_exc

from revenueos_persistence import ForbiddenDatabaseUserError, create_app_engine

from .app import Runtime
from .config import APPLICATION_NAME, ConfigError, Settings
from .keys import KeyLoadError, load_verification_key
from .profile_safety import (
    FAULT_INJECT_ENV,
    ProfileSafetyError,
    assert_db_role_check,
    assert_env_profile_safety,
    assert_profile_safety,
)
from .store import GoalStore, classify_db_error
from .tokens import TokenVerifierConfig

__all__ = ["FAULT_MODULE", "DatabaseUnavailableAtStartup", "build_runtime"]

FAULT_MODULE: Final = "revenueos_api.fault_inject"  # H-SEC-8

log = logging.getLogger("revenueos_api.startup")


class DatabaseUnavailableAtStartup(RuntimeError):
    pass


def build_runtime(env: Mapping[str, str]) -> tuple[Settings, Runtime]:
    assert_env_profile_safety(env)
    settings = Settings.from_env(env)
    try:
        key = load_verification_key(settings.token_public_key_file)
    except KeyLoadError as exc:
        raise ConfigError("REVENUEOS_TOKEN_PUBLIC_KEY_FILE", str(exc)) from None
    assert_profile_safety(env, verification_key=key, engine=None)

    try:
        engine = create_app_engine(
            settings.database_url,
            application_name=APPLICATION_NAME,
            pool_size=settings.db_pool_size,
            lock_timeout_ms=settings.db_lock_timeout_ms,
            check_role=False,
        )
    except ForbiddenDatabaseUserError:
        raise ProfileSafetyError("db_role", "the DSN names a forbidden database user") from None
    except ValueError:
        raise ConfigError("REVENUEOS_DATABASE_URL", "must be a postgresql:// URL with an explicit user") from None

    deadline = time.monotonic() + settings.db_startup_wait_s
    while True:
        try:
            assert_db_role_check(engine)
            break
        except sa_exc.SQLAlchemyError as exc:
            if classify_db_error(exc) is None or time.monotonic() >= deadline:
                engine.dispose()
                raise DatabaseUnavailableAtStartup("database not reachable for the startup role check") from None
            time.sleep(1.0)
        except ProfileSafetyError:
            engine.dispose()
            raise

    fault_hook = None
    if settings.profile == "test" and FAULT_INJECT_ENV in env:
        # A plain import statement (not importlib.import_module) so `python -X importtime` /
        # PYTHONPROFILEIMPORTTIME reports it: S01-SEC-69's positive control relies on that.
        from . import fault_inject

        if fault_inject.__name__ != FAULT_MODULE:  # keep the documented H-SEC-8 name honest
            raise RuntimeError("fault module name drifted from FAULT_MODULE")
        fault_hook = fault_inject.build_fault_hook(env[FAULT_INJECT_ENV])

    runtime = Runtime(
        store=GoalStore(engine, fault_hook=fault_hook),
        verifier=TokenVerifierConfig.from_settings(settings, key),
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
            "fault_inject": fault_hook is not None,
            "key_fingerprint_16": key.fingerprint[:16],
        },
    )
    return settings, runtime
