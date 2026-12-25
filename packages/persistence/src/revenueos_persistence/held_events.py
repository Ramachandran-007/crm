"""Held-back and suppressed events of every tenant (S02_DB_RELAY_DESIGN section 3.8, SR-85).

The same query as the operator check (``infra/local/s02-operator.sh check-events``), for a test
that connects as the D-06 inspector. It reports every quarantined event whatever its age, every
event that has waited longer than the limit, and every published event without its inbox row.

``assert_limit_covers_settings`` is the relation the relay checks at startup: an event that is
only being retried must never look held back.
"""

from __future__ import annotations

from importlib.resources import files
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import Connection, text

from .role_catalog import RELAY_MAX_BACKOFF_SECONDS, RELAY_MAX_LEASE_SECONDS

__all__ = [
    "HELD_EVENT_LIMIT_ENV",
    "HELD_EVENT_LIMIT_SECONDS",
    "HeldEvent",
    "HeldEventSettingsError",
    "assert_limit_covers_settings",
    "held_events",
]

HELD_EVENT_LIMIT_ENV = "REVENUEOS_HELD_EVENT_LIMIT_SECONDS"
HELD_EVENT_LIMIT_SECONDS = 3600  # design 3.8; at least max_attempts * (lease + backoff_cap)


class HeldEvent(NamedTuple):
    event_id: UUID
    tenant_id: UUID
    finding: str  # published_without_inbox_row | quarantined | waiting_too_long
    age_seconds: int


class HeldEventSettingsError(ValueError):
    """The relay settings do not fit the waiting limit or the bounded-wait policy."""


def held_events(conn: Connection, *, limit_seconds: int = HELD_EVENT_LIMIT_SECONDS) -> list[HeldEvent]:
    """All findings, oldest event first. ``conn`` must be a role that sees every tenant."""
    query = files(__package__).joinpath("sql/held_events.sql").read_text(encoding="utf-8")
    return [HeldEvent(*row) for row in conn.execute(text(query), {"limit_seconds": limit_seconds})]


def assert_limit_covers_settings(
    *,
    max_attempts: int,
    lease_seconds: int,
    backoff_cap_seconds: int,
    limit_seconds: int = HELD_EVENT_LIMIT_SECONDS,
) -> None:
    """Relay startup check (SR-85): refuse settings with which a normal retry could outlast the
    limit, or which ``outbox_events_relay_bounded_wait`` would refuse with 42501."""
    if min(max_attempts, lease_seconds, backoff_cap_seconds, limit_seconds) < 1:
        raise HeldEventSettingsError("relay settings and the held-event limit must be at least 1")
    if lease_seconds > RELAY_MAX_LEASE_SECONDS:
        raise HeldEventSettingsError(f"lease {lease_seconds} s is above the policy bound {RELAY_MAX_LEASE_SECONDS} s")
    if backoff_cap_seconds > RELAY_MAX_BACKOFF_SECONDS:
        raise HeldEventSettingsError(
            f"backoff cap {backoff_cap_seconds} s is above the policy bound {RELAY_MAX_BACKOFF_SECONDS} s"
        )
    longest = max_attempts * (lease_seconds + backoff_cap_seconds)
    if longest > limit_seconds:
        raise HeldEventSettingsError(f"an event may be retried for {longest} s, above the limit {limit_seconds} s")
