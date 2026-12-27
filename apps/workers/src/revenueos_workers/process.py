"""What every command does around its own work: arguments, refusals, stop signal, unexpected errors, test faults.

A refusal prints exactly one line on stderr, without any value:
``startup_refused:config:<VAR>`` or ``startup_refused:usage`` (exit 2),
``profile_safety_refused:<check>`` (exit 3), ``startup_refused:db_unavailable`` (exit 7).
"""

from __future__ import annotations

import os
import signal
import sys
import time
from collections.abc import Callable, Mapping
from types import FrameType
from typing import Final

from .config import FAULT_INJECT_ENV, ConfigError
from .db import sqlstate
from .faults import Faults
from .jsonlog import configure_logging, log_unexpected
from .safety import DatabaseUnavailable, SafetyError

EXIT_UNEXPECTED: Final = 1
EXIT_CONFIG: Final = 2
EXIT_REFUSED: Final = 3
EXIT_DB_UNAVAILABLE: Final = 7


class StopFlag:
    """Set by SIGTERM or SIGINT. A plain flag: a handler must not take a lock."""

    def __init__(self) -> None:
        self._stop = False

    def __call__(self) -> bool:
        return self._stop

    def set(self, _signum: int = 0, _frame: FrameType | None = None) -> None:
        self._stop = True

    def install(self) -> None:
        for number in (signal.SIGTERM, signal.SIGINT):
            signal.signal(number, self.set)

    def sleep(self, seconds: float) -> None:
        """Sleep, but notice a stop within 50 ms."""
        end = time.monotonic() + seconds
        while not self._stop and (left := end - time.monotonic()) > 0:
            time.sleep(min(left, 0.05))


def load_faults(env: Mapping[str, str], lease_ms: int = 0) -> Faults:
    if FAULT_INJECT_ENV not in env:
        return Faults()
    from . import fault_inject  # only here, only in the test profile (checked before)

    return fault_inject.build_faults(env, lease_ms)


def guarded(run: Callable[[Mapping[str, str]], int]) -> int:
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


def usage(argv: list[str] | None, allowed: tuple[str, ...]) -> list[str] | None:
    args = sys.argv[1:] if argv is None else argv
    if len(args) > 1 or any(a not in allowed for a in args):
        print("startup_refused:usage", file=sys.stderr, flush=True)
        return None
    return args
