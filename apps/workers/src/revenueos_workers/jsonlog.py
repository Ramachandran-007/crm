"""One JSON object per line on stdout, with allowlisted keys only (design 10.6, S02-SEC-54).

The text of a record is a fixed text of our own packages. The text of any other library is replaced,
because a driver message can hold SQL values or a connection string.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Final

ROOT_LOGGER: Final = "revenueos_workers"
# The activities log under the names of their packages.
OWN_LOGGERS: Final = (ROOT_LOGGER, "revenueos_orchestrator", "revenueos_usage", "revenueos_policy", "revenueos_agents")

LOG_FIELDS: Final = frozenset(
    {
        "event",
        "outcome",
        "event_id",
        "tenant_id",
        "attempts",
        "error_code",
        "alert",
        "check",
        "mode",
        "profile",
        "count",
        "total",
        "exc_type",
        "sqlstate",
        "fault_inject",
        "batch",
        "per_tenant",
        "lease_ms",
        "max_attempts",
        # S03: IDs, fixed names and numbers only, as before
        "component",  # name of the process; "process" would be the PID that logging adds
        "goal_id",
        "workflow_id",
        "activity",
        "finding",
        "wait_ms",
        # S04: the key of a model call, codes, and one amount in paise. No key can hold text of a person or a model.
        "phase",
        "run_no",
        "limit_kind",
        "reason_code",
        "charged_minor",
    }
)
LOG_KEYS: Final = LOG_FIELDS | {"ts", "level", "logger", "msg"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        own = record.name.split(".", 1)[0] in OWN_LOGGERS
        out: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": str(record.msg) if own else "library message withheld",  # arguments are never used
        }
        if own:
            out |= {k: v for k, v in record.__dict__.items() if k in LOG_FIELDS and v is not None}
        if record.exc_info and record.exc_info[0] is not None:
            out["exc_type"] = record.exc_info[0].__name__
        return json.dumps(out, ensure_ascii=True, default=str, separators=(",", ":"))


def configure_logging() -> None:
    """There is no log level setting: a state change must always be written (SR-78)."""
    logging.raiseExceptions = False
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.WARNING)
    for name in OWN_LOGGERS:
        logging.getLogger(name).setLevel(logging.INFO)
    logging.captureWarnings(True)
    sys.excepthook = _excepthook


def _excepthook(kind: type[BaseException], _exc: BaseException, _tb: TracebackType | None) -> None:
    log_unexpected(kind)


def log_unexpected(kind: type[BaseException], sqlstate: str | None = None) -> None:
    logging.getLogger(f"{ROOT_LOGGER}.process").critical(
        "unexpected error", extra={"event": "stop", "exc_type": kind.__name__, "sqlstate": sqlstate}
    )
