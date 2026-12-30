"""What every command does around its own work: arguments, refusals, stop signal, unexpected errors, test faults.

A refusal prints exactly one line on stderr, without any value:
``startup_refused:config:<VAR>`` or ``startup_refused:usage`` (exit 2),
``profile_safety_refused:<check>`` (exit 3), ``startup_refused:db_unavailable`` (exit 7).

A stop that does not end because something still waits for an answer: one log line and exit 10 (``StopFlag``).
"""

from __future__ import annotations

import logging
import os
import signal
import sys
import threading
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
EXIT_STILL_WAITING: Final = 10

# From the stop to the forced end. More than any process needs for what it may still store: the agent worker 12 s
# (``LAST_CALL``), the activity worker 8 s (``LAST_TRANSACTION``), the relay one delivery of 10 s. A test compares them.
STOP_SECONDS: Final = 20.0
LOG_SECONDS: Final = 2.0  # for the line about it. A reader of stdout that has stopped reading must not hold up the end

log = logging.getLogger("revenueos_workers.process")


class StopFlag:
    """Set by SIGTERM or SIGINT, or by a worker that has ended by itself. A plain flag: a handler must not take a lock.

    A server that is frozen (not gone) keeps its connections open and says nothing, so no limit of TCP or of the server ends
    a wait for it. The main thread may wait so, or a thread that Python joins at the end. So after ``install`` a thread of
    its own ends the process ``STOP_SECONDS`` after the flag, whatever still waits. That leaves the same behind as a kill:
    a transaction without its commit, or one that commits after the thaw. Both are safe, as every kill test shows.
    """

    def __init__(self) -> None:
        self._stop = False
        self._cause: str | None = None

    def __call__(self) -> bool:
        return self._stop

    def set(self, _signum: int = 0, _frame: FrameType | None = None) -> None:
        self._stop = True

    def failed(self, exc: BaseException) -> None:
        """The work has ended with this error, which is logged only when nothing waits any more."""
        self._cause = type(exc).__name__
        self._stop = True

    def install(self, component: str) -> None:
        for number in (signal.SIGTERM, signal.SIGINT):
            signal.signal(number, self.set)
        threading.Thread(target=self._force_the_end, args=(component,), daemon=True).start()

    def _force_the_end(self, component: str) -> None:
        while not self._stop:
            time.sleep(0.2)
        time.sleep(STOP_SECONDS)
        # The log has a lock, and the thread that is stuck may hold it, so the end does not depend on the line.
        last = threading.Timer(LOG_SECONDS, os._exit, (EXIT_STILL_WAITING,))
        last.daemon = True
        last.start()
        said = {"event": "stop", "error_code": "still_waiting", "component": component, "exc_type": self._cause}
        log.error("forced to end: something still waited for an answer", extra=said)  # written and flushed when it returns
        os._exit(EXIT_STILL_WAITING)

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
