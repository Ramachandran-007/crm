"""``revenueos-api``: the project run command (H-SEC-1, ``REVENUEOS_API_RUN_CMD``).

Every startup check runs before uvicorn binds the port. On refusal the process prints exactly
ONE stderr line and exits non-zero without binding:

* ``profile_safety_refused:<check>`` (check in unknown_profile, inspector_url, relay_or_purge_url,
  fault_inject, synthetic_key, token_config, spend_window_tz, db_role) -> exit 3;
* ``startup_refused:config:<VAR>`` -> exit 2;
* ``startup_refused:db_unavailable`` -> exit 4.

If uvicorn itself cannot start AFTER the checks passed (for example the port is already in use),
the process exits 5 with ``server_start_failed`` on stderr. uvicorn's own code for that case is
3, which would be indistinguishable from a profile-safety refusal, so it is remapped.

No line contains a DSN, password or key material. Logs (JSON, one object per line) go to stdout.
"""

from __future__ import annotations

import os
import sys
from typing import Any

__all__ = ["main"]

EXIT_CONFIG = 2
EXIT_PROFILE_SAFETY = 3
EXIT_DB_UNAVAILABLE = 4
EXIT_SERVER_START_FAILED = 5


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv:
        print("startup_refused:usage revenueos-api takes no arguments; configure it with REVENUEOS_* env vars",
              file=sys.stderr, flush=True)
        return EXIT_CONFIG

    from .config import ConfigError, Settings
    from .profile_safety import ProfileSafetyError, assert_env_profile_safety

    env = dict(os.environ)
    try:
        # Early exit only: checks 1-3 of assert_profile_safety (same functions, same order), so a
        # refusal never configures logging or imports the app. build_runtime then runs the WHOLE
        # guard, assert_profile_safety(), which repeats them (SR-09: one sequence).
        assert_env_profile_safety(env)
        level = Settings.from_env(env).log_level
        from .jsonlog import configure_logging

        configure_logging(level)
        from .bootstrap import DatabaseUnavailableAtStartup, build_runtime

        try:
            settings, runtime = build_runtime(env)
        except DatabaseUnavailableAtStartup:
            print("startup_refused:db_unavailable", file=sys.stderr, flush=True)
            return EXIT_DB_UNAVAILABLE
    except ProfileSafetyError as exc:
        print(f"profile_safety_refused:{exc.check}", file=sys.stderr, flush=True)
        return EXIT_PROFILE_SAFETY
    except ConfigError as exc:
        print(f"startup_refused:config:{exc.var}", file=sys.stderr, flush=True)
        return EXIT_CONFIG

    import uvicorn

    from .app import create_app
    from .jsonlog import uvicorn_log_config

    try:
        _serve(uvicorn, create_app(runtime), settings, uvicorn_log_config(settings.log_level))
    except SystemExit as exc:
        if exc.code in (None, 0):
            return 0
        print("server_start_failed", file=sys.stderr, flush=True)
        return EXIT_SERVER_START_FAILED
    return 0


def _serve(uvicorn: Any, app: Any, settings: Any, log_config: dict[str, Any]) -> None:
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        http="h11",
        loop="asyncio",
        lifespan="on",
        log_config=log_config,
        access_log=False,
        server_header=False,
        date_header=True,
        proxy_headers=False,
        timeout_graceful_shutdown=5,
    )


if __name__ == "__main__":
    raise SystemExit(main())
