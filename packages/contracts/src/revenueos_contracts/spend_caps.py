"""Hard spend caps (owner rulings Q-8, Q-11, Q-13, 2026-12-12; S01-ratified §8, §8.4).

Contract surface ONLY: constants and pure functions, so every component reads
one value and one rule. **Enforcement ships with the first provider call (S04)**:

- the cost is **reserved before each provider call and reconciled after**;
- caps are **hard and fail closed**: a reservation that would exceed any cap is
  refused, the goal moves to ``GoalStatus.PAUSED_BUDGET``, and new goals get
  ``429 spend_cap_reached`` with ``Retry-After``;
- **changing a cap is an audited owner action**, never a config edit by an
  agent or a model.

Q-11 (budget above cap): **no clamping**. The remaining budget is the **lowest**
of goal, tenant-day and global-month remaining (``remaining_budget_minor``). If a
call's estimate exceeds it, the reservation is **refused** and the goal goes to
``paused_budget`` (``reservation_allowed``). A smaller call is never substituted.

Q-13 (cap windows): **calendar windows** in the deployment's time zone
(``SPEND_WINDOW_TZ``, default ``Asia/Kolkata``): the day resets at local
midnight, the month on the 1st at local midnight. Instants are **stored in
UTC**. ``Retry-After`` = whole seconds until the window resets, rounded up
(``retry_after_seconds``). The per-goal cap has no window (whole goal life).

All amounts are integer paise (INR minor units) under the D-22 money rule:
exact ``int`` (no ``bool``, ``float``, ``Decimal`` or ``str``), ``0 <= n <= 2^53-1``.
Callers MUST treat any exception from these functions as a refused reservation
(fail closed).

Pure module: stdlib only (``zoneinfo`` needs the IANA tz database at runtime:
the system tzdata or the ``tzdata`` package). No I/O beyond reading tz data.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ._limits import MAX_SAFE_INTEGER

__all__ = [
    "SPEND_CAP_CURRENCY",
    "SPEND_CAP_GLOBAL_MONTH_MINOR",
    "SPEND_CAP_PER_GOAL_MINOR",
    "SPEND_CAP_PER_TENANT_DAY_MINOR",
    "SPEND_WINDOW_TZ",
    "SpendWindow",
    "remaining_budget_minor",
    "reservation_allowed",
    "retry_after_seconds",
    "window_remaining_minor",
    "window_reset_utc",
    "window_start_utc",
]

SPEND_CAP_CURRENCY: Final = "INR"

# ₹500 per goal, over the goal's whole life.
SPEND_CAP_PER_GOAL_MINOR: Final = 50_000
# ₹2,000 per tenant per day, across all of the tenant's goals.
SPEND_CAP_PER_TENANT_DAY_MINOR: Final = 200_000
# ₹25,000 per month, across all tenants (global).
SPEND_CAP_GLOBAL_MONTH_MINOR: Final = 2_500_000

# Q-13: default time zone of the calendar windows. Configured per deployment;
# the deployment passes its configured zone as ``tz``.
SPEND_WINDOW_TZ: Final = "Asia/Kolkata"


class SpendWindow(StrEnum):
    """Calendar window of a cap (Q-13)."""

    DAY = "day"  # tenant-day cap: resets at local midnight
    MONTH = "month"  # global-month cap: resets on the 1st at local midnight


# ---- Q-11: remaining budget and reservation ------------------------------------------


def _amount(value: object, name: str) -> int:
    """D-22 money rule: exact int, 0 <= n <= 2^53-1."""
    if type(value) is not int:
        raise TypeError(f"{name} must be an int amount in paise")
    if not 0 <= value <= MAX_SAFE_INTEGER:
        raise ValueError(f"{name} must be between 0 and 2^53-1 paise")
    return value


def window_remaining_minor(cap_minor: int, spent_minor: int) -> int:
    """Remaining budget of one cap: ``cap - spent``, or ``0`` once ``spent >= cap``.

    ``spent`` (reserved + reconciled in the window) can exceed the cap after a
    reconciliation; the window is then exhausted, never negative.
    """
    cap = _amount(cap_minor, "cap_minor")
    spent = _amount(spent_minor, "spent_minor")
    return max(cap - spent, 0)


def remaining_budget_minor(
    goal_remaining: int, tenant_day_remaining: int, global_month_remaining: int
) -> int:
    """Q-11: the budget a reservation may use is the **lowest** of the three."""
    return min(
        _amount(goal_remaining, "goal_remaining"),
        _amount(tenant_day_remaining, "tenant_day_remaining"),
        _amount(global_month_remaining, "global_month_remaining"),
    )


def reservation_allowed(estimate_minor: int, remaining_minor: int) -> bool:
    """Q-11: ``True`` iff a call estimated at ``estimate_minor`` may be reserved.

    No clamping: an estimate above ``remaining_minor`` is refused (``False``);
    the caller then refuses the reservation and moves the goal to
    ``paused_budget``. It never shrinks the call to fit.

    ``estimate_minor`` must be at least 1 paisa (restrictive default, ADR
    question Q-11a): a zero estimate would pass an exhausted cap
    (``0 <= 0``), so it raises ``ValueError`` instead.
    """
    estimate = _amount(estimate_minor, "estimate_minor")
    remaining = _amount(remaining_minor, "remaining_minor")
    if estimate < 1:
        raise ValueError("estimate_minor must be at least 1 paisa")
    return estimate <= remaining


# ---- Q-13: calendar windows ----------------------------------------------------------


def _utc_instant(now_utc: object) -> datetime:
    if not isinstance(now_utc, datetime) or now_utc.utcoffset() is None:
        raise ValueError("now_utc must be a timezone-aware datetime")
    if now_utc.utcoffset() != timedelta(0):
        raise ValueError("now_utc must be in UTC (offset 0)")
    return now_utc.astimezone(UTC)


# Keys a tz database may carry that are not a fixed IANA zone: ``localtime``
# follows the host's setting, so the window would change with the machine.
_NOT_A_ZONE: Final = frozenset({"localtime", "posixrules", "Factory"})


def _zone(tz: object) -> ZoneInfo:
    if not isinstance(tz, str) or not tz or tz in _NOT_A_ZONE:
        raise ValueError("tz must be an IANA time zone name")
    try:
        return ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("tz is not a known IANA time zone") from None


def _period(period: object) -> SpendWindow:
    if isinstance(period, SpendWindow):
        return period
    if isinstance(period, str):
        try:
            return SpendWindow(period)
        except ValueError:
            pass
    raise ValueError("period must be 'day' or 'month'")


def _local_midnight_utc(year: int, month: int, day: int, zone: ZoneInfo) -> datetime:
    # fold=0: if local midnight does not exist (a DST gap at 00:00), this maps to
    # the instant the gap starts, i.e. the first instant of the new local day.
    return datetime(year, month, day, tzinfo=zone).astimezone(UTC)


def window_start_utc(now_utc: datetime, tz: str, period: SpendWindow | str) -> datetime:
    """Start (UTC) of the calendar window that contains ``now_utc``.

    Spend is summed per window from this instant (inclusive) to
    ``window_reset_utc`` (exclusive).
    """
    now = _utc_instant(now_utc)
    zone = _zone(tz)
    local = now.astimezone(zone)
    if _period(period) is SpendWindow.DAY:
        return _local_midnight_utc(local.year, local.month, local.day, zone)
    return _local_midnight_utc(local.year, local.month, 1, zone)


def window_reset_utc(now_utc: datetime, tz: str, period: SpendWindow | str) -> datetime:
    """Next reset (UTC) of the calendar window that contains ``now_utc``.

    Always strictly later than ``now_utc``: at exactly local midnight the new
    window has just started, so its reset is the following midnight / 1st.
    """
    now = _utc_instant(now_utc)
    zone = _zone(tz)
    local = now.astimezone(zone)
    if _period(period) is SpendWindow.DAY:
        nxt = local.date() + timedelta(days=1)
        return _local_midnight_utc(nxt.year, nxt.month, nxt.day, zone)
    year, month = (local.year + 1, 1) if local.month == 12 else (local.year, local.month + 1)
    return _local_midnight_utc(year, month, 1, zone)


def retry_after_seconds(now_utc: datetime, tz: str, period: SpendWindow | str) -> int:
    """Q-13: ``Retry-After`` delta-seconds until the window resets (integer, >= 1).

    Rounded **up**, so a client that waits exactly this long is never early.
    When several windowed caps are breached, send the **largest** value.
    """
    delta = window_reset_utc(now_utc, tz, period) - _utc_instant(now_utc)
    # Exact integer arithmetic (no float): whole seconds, plus one for any remainder.
    seconds = delta.days * 86_400 + delta.seconds + (1 if delta.microseconds else 0)
    return max(1, seconds)
