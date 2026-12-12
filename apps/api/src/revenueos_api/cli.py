"""``revenueos-api``: the project run command (H-SEC-1, ``REVENUEOS_API_RUN_CMD``).

Every startup check runs before uvicorn binds the port. On refusal the process prints exactly
ONE stderr line and exits non-zero without binding:

* ``profile_safety_refused:<check>`` (check in unknown_profile, inspector_url, fault_inject,
  synthetic_key, db_role) -> exit 3;
* ``startup_refused:config:<VAR>`` -> exit 2;
* ``startup_refused:db_unavailable`` -> exit 4.

No line contains a DSN, password or key material.
"""

from __future__ import annotations

import os
import sys

__all__ = ["main"]

EXIT_CONFIG = 2
EXIT_PROFILE_SAFETY = 3
EXIT_DB_UNAVAILABLE = 4


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv:
        print("startup_refused:usage revenueos-api takes no arguments; configure it with REVENUEOS_* env vars",
              file=sys.stderr)
        return EXIT_CONFIG

    from .bootstrap import DatabaseUnavailableAtStartup, build_runtime
    from .config import ConfigError
    from .profile_safety import ProfileSafetyError

    env = dict(os.environ)
    try:
        settings, runtime = _build(env, build_runtime)
    except ProfileSafetyError as exc:
        print(f"profile_safety_refused:{exc.check}", file=sys.stderr, flush=True)
        return EXIT_PROFILE_SAFETY
    except ConfigError as exc:
        print(f"startup_refused:config:{exc.var}", file=sys.stderr, flush=True)
        return EXIT_CONFIG
    except DatabaseUnavailableAtStartup:
        print("startup_refused:db_unavailable", file=sys.stderr, flush=True)
        return EXIT_DB_UNAVAILABLE

    import uvicorn

    from .app import create_app
    from .jsonlog import uvicorn_log_config

    app = create_app(runtime)
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        http="h11",
        loop="asyncio",
        lifespan="on",
        log_config=uvicorn_log_config(settings.log_level),
        access_log=False,
        server_header=False,
        proxy_headers=False,
        timeout_graceful_shutdown=5,
    )
    return 0


def _build(env, build_runtime):  # noqa: ANN001, ANN202
    # Logging is configured only after the guard passed, so a refusal prints exactly one line.
    from .config import ConfigError, Settings
    from .jsonlog import configure_logging
    from .profile_safety import assert_env_profile_safety

    assert_env_profile_safety(env)
    try:
        level = Settings.from_env(env).log_level
    except ConfigError:
        raise
    configure_logging(level)
    return build_runtime(env)


if __name__ == "__main__":
    raise SystemExit(main())
