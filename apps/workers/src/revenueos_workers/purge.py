"""Delete expired idempotency keys (D-37, design section 5). The purge role only.

There is no WHERE on purpose: the role may not read ``expires_at``. Its two policies limit the
statement to rows whose ``expires_at`` is over by the database's clock.
"""

from __future__ import annotations

from sqlalchemy import Engine, text

from .faults import Faults

_DELETE_SQL = text("DELETE FROM goal_requests")


def purge_expired_keys(engine: Engine, faults: Faults | None = None) -> int:
    with engine.begin() as conn:
        deleted = conn.execute(_DELETE_SQL).rowcount
        (faults or Faults()).at("purge_kill")
    return deleted
