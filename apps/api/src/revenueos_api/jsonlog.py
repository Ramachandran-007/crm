"""Structured JSON logs, one object per line (H-SEC-9, S01-SEC-71/72, blueprint ADR-014 intent).

Rules:

* Every record is ONE line of ``json.dumps(..., ensure_ascii=True)``: newlines, ESC, U+2028 and
  every other non-ASCII or control character are escaped, so client text cannot forge a record.
* Only allowlisted ``extra`` fields are emitted (``LOG_FIELDS``). Callers never pass request
  bodies, intents, tokens, Authorization values, DSNs or raw idempotency keys (only a 16-hex
  SHA-256 prefix of the key).
* Exception text and tracebacks are never emitted (DB driver messages can contain SQL
  parameters). Only the exception class name is logged (``exc_type``).
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any, Final

__all__ = ["LOG_FIELDS", "JsonFormatter", "configure_logging", "uvicorn_log_config"]

LOG_FIELDS: Final = frozenset(
    {
        "event",
        "request_id",
        "method",
        "route",
        "status",
        "duration_ms",
        "error_code",
        "reason",
        "auth_reason",
        "tenant_id",
        "principal_sub",
        "goal_id",
        "event_id",
        "outcome",
        "idempotency_key_sha256_16",
        "exc_type",
        "sqlstate",
        "stack",
        "profile",
        "check",
        "host",
        "port",
        "pool_size",
        "lock_timeout_ms",
        "fault_inject",
        "key_fingerprint_16",
        "spend_window_tz",
        # S02: alert of a command decision; metric records (``metrics``)
        "alert",
        "event_type",
        "count",
        "total",
        # S04: which spend window is closed, "tenant_day" or "global_month". Never an amount
        "limit_kind",
    }
)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - a bad format string must not break logging
            message = str(record.msg)
        out: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": message[:2000],
        }
        for name in LOG_FIELDS:
            if name in record.__dict__:
                out[name] = record.__dict__[name]
        if record.exc_info and record.exc_info[0] is not None and "exc_type" not in out:
            out["exc_type"] = record.exc_info[0].__name__
        return json.dumps(out, ensure_ascii=True, default=str, separators=(",", ":"))


def uvicorn_log_config(level: str) -> dict[str, Any]:
    """Route uvicorn's own loggers through the JSON formatter; the access log is disabled."""
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"json": {"()": "revenueos_api.jsonlog.JsonFormatter"}},
        "handlers": {"stdout": {"class": "logging.StreamHandler", "formatter": "json", "stream": "ext://sys.stdout"}},
        "loggers": {
            "uvicorn": {"handlers": ["stdout"], "level": level, "propagate": False},
            "uvicorn.error": {"handlers": ["stdout"], "level": level, "propagate": False},
            "uvicorn.access": {"handlers": [], "level": "CRITICAL", "propagate": False},
            "revenueos_api": {"handlers": ["stdout"], "level": level, "propagate": False},
        },
        "root": {"handlers": ["stdout"], "level": "WARNING"},
    }


def configure_logging(level: str) -> None:
    import logging.config

    logging.config.dictConfig(uvicorn_log_config(level))
    logging.captureWarnings(True)
    sys.excepthook = _json_excepthook


def _json_excepthook(exc_type: type[BaseException], exc: BaseException, tb: Any) -> None:
    logging.getLogger("revenueos_api.process").critical(
        "unhandled exception", extra={"event": "unhandled_exception", "exc_type": exc_type.__name__}
    )
