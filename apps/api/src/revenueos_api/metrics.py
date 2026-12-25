"""In-process counters, written as one JSON log record per increment. No metrics backend exists yet
(S02 is local only), so the log record is the metric: ``event`` = ``metric.<name>``, ``count`` = this
increment, ``total`` = since the process started. No request content, ever.
"""

from __future__ import annotations

import logging
import threading
from collections import Counter
from typing import Final

__all__ = ["COMMAND_AUDIT_WRITE_FAILED", "EVENT_PAYLOAD_FIELDS_DROPPED", "count", "total"]

# The audit record of a refused command could not be written (contract §6.1, §12 item 3).
COMMAND_AUDIT_WRITE_FAILED: Final = "command_audit_write_failed"
# Unknown payload fields dropped by the event read (contract §8 rule 3, M3).
EVENT_PAYLOAD_FIELDS_DROPPED: Final = "event_payload_fields_dropped"

_log = logging.getLogger("revenueos_api.metrics")
_lock = threading.Lock()
_totals: Counter[str] = Counter()


def count(name: str, amount: int = 1, **safe_fields: str) -> None:
    """Add ``amount``. ``safe_fields`` must be in ``jsonlog.LOG_FIELDS`` and never hold request content."""
    with _lock:
        _totals[name] += amount
        now = _totals[name]
    _log.warning("metric", extra={"event": f"metric.{name}", "count": amount, "total": now, **safe_fields})


def total(name: str) -> int:
    with _lock:
        return _totals[name]
