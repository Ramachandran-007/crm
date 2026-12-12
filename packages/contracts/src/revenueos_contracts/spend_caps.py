"""Hard spend caps (owner rulings Q-70 (Q-8), Q-85 (Q-11), Q-87 (Q-13), 2026-12-12; S01-ratified §8, §8.4).

Contract surface ONLY: constants and pure functions, so every component reads
one value and one rule. **Enforcement ships with the first provider call (S04)**:

- the cost is **reserved before each provider call and reconciled after**;
- caps are **hard and fail closed**: a reservation that would exceed any cap is
  refused, the goal moves to ``GoalStatus.PAUSED_BUDGET``, and new goals get
  ``429 spend_cap_reached`` with ``Retry-After``;
- **changing a cap is an audited owner action**, never a config edit by an
  agent or a model.

Q-85 (Q-11) (budget above cap): **no clamping**. The remaining budget is the **lowest**
of goal, tenant-day and global-month remaining (``remaining_budget_minor``). If a
call's estimate exceeds it, the reservation is **refused** and the goal goes to
``paused_budget`` (``reservation_allowed``). A smaller call is never substituted.

Q-87 (Q-13) (cap windows): **calendar windows** in the deployment's time zone
(``SPEND_WINDOW_TZ``, default ``Asia/Kolkata``): the day resets at local
midnight, the month on the 1st at local midnight. Instants are **stored in
UTC**. ``Retry-After`` = whole seconds until the window resets, rounded up
(``retry_after_seconds``). The per-goal cap has no window (whole goal life).

All amounts are integer paise (INR minor units) under the D-22 money rule:
exact ``int`` (no ``bool``, ``float``, ``Decimal`` or ``str``), ``0 <= n <= 2^53-1``.
Callers MUST treat any exception from these functions as a refused reservation
(fail closed).

tz data (owner ruling "tzdata", S01-ratified §8.5, contract 0.3.2): zones are
loaded **only from the pinned ``tzdata`` package** (``load_spend_window_zone``),
never from the host's tz database (``zoneinfo.TZPATH``), so every host computes
the same windows from the same data. The API calls ``load_spend_window_zone``
on its configured zone at startup and **refuses to start** on
``SpendWindowZoneError``.

Pure module: stdlib plus the ``tzdata`` data package. No I/O beyond reading tz
data from that package.
"""

from __future__ import annotations

import functools
import re
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from importlib import resources
from typing import Final
from zoneinfo import ZoneInfo

from ._limits import MAX_SAFE_INTEGER

__all__ = [
    "SPEND_CAP_CURRENCY",
    "SPEND_CAP_GLOBAL_MONTH_MINOR",
    "SPEND_CAP_PER_GOAL_MINOR",
    "SPEND_CAP_PER_TENANT_DAY_MINOR",
    "SPEND_WINDOW_TZ",
    "SpendWindow",
    "SpendWindowZoneError",
    "SpendWindowZoneErrorReason",
    "load_spend_window_zone",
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

# Q-87 (Q-13): default time zone of the calendar windows. Configured per deployment;
# the deployment passes its configured zone as ``tz``.
SPEND_WINDOW_TZ: Final = "Asia/Kolkata"


class SpendWindow(StrEnum):
    """Calendar window of a cap (Q-87 (Q-13))."""

    DAY = "day"  # tenant-day cap: resets at local midnight
    MONTH = "month"  # global-month cap: resets on the 1st at local midnight


# ---- Q-85 (Q-11): remaining budget and reservation ------------------------------------------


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
    """Q-85 (Q-11): the budget a reservation may use is the **lowest** of the three."""
    return min(
        _amount(goal_remaining, "goal_remaining"),
        _amount(tenant_day_remaining, "tenant_day_remaining"),
        _amount(global_month_remaining, "global_month_remaining"),
    )


def reservation_allowed(estimate_minor: int, remaining_minor: int) -> bool:
    """Q-85 (Q-11): ``True`` iff a call estimated at ``estimate_minor`` may be reserved.

    No clamping: an estimate above ``remaining_minor`` is refused (``False``);
    the caller then refuses the reservation and moves the goal to
    ``paused_budget``. It never shrinks the call to fit.

    ``estimate_minor`` must be at least 1 paisa (ADR question Q-95 (Q-11a), accepted
    by the owner in S01-ratified §8.5): a zero estimate would pass an exhausted
    cap (``0 <= 0``), so it raises ``ValueError`` instead.
    """
    estimate = _amount(estimate_minor, "estimate_minor")
    remaining = _amount(remaining_minor, "remaining_minor")
    if estimate < 1:
        raise ValueError("estimate_minor must be at least 1 paisa")
    return estimate <= remaining


# ---- Q-87 (Q-13): calendar windows ----------------------------------------------------------


def _utc_instant(now_utc: object) -> datetime:
    if not isinstance(now_utc, datetime) or now_utc.utcoffset() is None:
        raise ValueError("now_utc must be a timezone-aware datetime")
    if now_utc.utcoffset() != timedelta(0):
        raise ValueError("now_utc must be in UTC (offset 0)")
    return now_utc.astimezone(UTC)


# ---- tz data (owner ruling "tzdata", §8.5) --------------------------------------------


class SpendWindowZoneErrorReason(StrEnum):
    """Why ``load_spend_window_zone`` refused a zone (safe to log; no value echoed)."""

    NOT_A_ZONE_NAME = "not_a_zone_name"  # not a str, empty, path-like, bad characters
    HOST_DEPENDENT = "host_dependent"  # localtime / posixrules / Factory / posix/ / right/
    UNKNOWN_ZONE = "unknown_zone"  # well-formed, but not a zone in the pinned tzdata
    TZDATA_UNAVAILABLE = "tzdata_unavailable"  # the tzdata package is missing or broken
    UNREADABLE = "unreadable"  # the zone file in tzdata could not be parsed


class SpendWindowZoneError(ValueError):
    """The spend-window zone cannot be loaded from the pinned ``tzdata`` package.

    A ``ValueError`` subclass, so the window functions keep raising
    ``ValueError`` for a bad ``tz``. The API treats it as a startup refusal.
    The message carries only the ``reason``, never the configured value.
    """

    def __init__(self, reason: SpendWindowZoneErrorReason) -> None:
        self.reason = reason
        super().__init__(f"spend-window time zone refused: {reason.value}")


# An IANA key: "/"-separated components of letters, digits, "_", "+", "-". This
# excludes absolute paths, "." / ".." components, whitespace and empty names.
_ZONE_NAME: Final = re.compile(r"[A-Za-z0-9_+-]{1,64}(?:/[A-Za-z0-9_+-]{1,64}){0,3}")
# Keys that are not a fixed IANA zone: ``localtime`` follows the host's setting,
# ``posixrules`` is a host/legacy rule file, ``Factory`` means "unset" (and is
# shipped by tzdata, so it must be refused by name). ``posix/`` and ``right/``
# are host tz-database trees that tzdata does not ship. Matched case-insensitively
# (a case-insensitive host filesystem could resolve ``LOCALTIME``).
_HOST_DEPENDENT: Final = frozenset({"localtime", "posixrules", "factory"})
_HOST_DEPENDENT_PREFIXES: Final = ("posix/", "right/")


@functools.cache
def _tzdata_zone_names() -> frozenset[str]:
    # tzdata ships the list of its keys; membership bounds the cache below.
    try:
        text = resources.files("tzdata").joinpath("zones").read_text(encoding="utf-8")
    except (ImportError, OSError, UnicodeDecodeError):
        raise SpendWindowZoneError(SpendWindowZoneErrorReason.TZDATA_UNAVAILABLE) from None
    names = frozenset(text.split())
    if not names:
        raise SpendWindowZoneError(SpendWindowZoneErrorReason.TZDATA_UNAVAILABLE)
    return names


@functools.cache
def _zone_from_tzdata(name: str) -> ZoneInfo:
    # ``name`` is a validated member of ``_tzdata_zone_names()`` (bounded cache).
    *dirs, leaf = name.split("/")
    package = ".".join(["tzdata.zoneinfo", *dirs])
    try:
        with resources.files(package).joinpath(leaf).open("rb") as fh:
            return ZoneInfo.from_file(fh, key=name)
    except (ImportError, OSError):
        raise SpendWindowZoneError(SpendWindowZoneErrorReason.TZDATA_UNAVAILABLE) from None
    except ValueError:
        raise SpendWindowZoneError(SpendWindowZoneErrorReason.UNREADABLE) from None


def load_spend_window_zone(name: str = SPEND_WINDOW_TZ) -> ZoneInfo:
    """Load the spend-window zone (Q-87 (Q-13)) from the pinned ``tzdata`` package only.

    Never reads the host's tz database (``zoneinfo.TZPATH``), so the result does
    not depend on the machine. Raises ``SpendWindowZoneError`` (a
    ``ValueError``) with a ``reason`` when the name is not an IANA key, is
    host-dependent (``localtime``, ``posixrules``, ``Factory``, ``posix/…``,
    ``right/…``), is not a zone in the pinned tzdata, or tzdata is missing or
    broken. Names are exact and case-sensitive (``asia/kolkata`` is refused).

    The API MUST call this on its configured zone at startup and refuse to start
    on the exception (owner ruling "tzdata", §8.5).
    """
    if not isinstance(name, str) or _ZONE_NAME.fullmatch(name) is None:
        raise SpendWindowZoneError(SpendWindowZoneErrorReason.NOT_A_ZONE_NAME)
    lowered = name.lower()
    if lowered in _HOST_DEPENDENT or lowered.startswith(_HOST_DEPENDENT_PREFIXES):
        raise SpendWindowZoneError(SpendWindowZoneErrorReason.HOST_DEPENDENT)
    if name not in _tzdata_zone_names():
        raise SpendWindowZoneError(SpendWindowZoneErrorReason.UNKNOWN_ZONE)
    return _zone_from_tzdata(name)


# ---- Q-87 (Q-13): window arithmetic -----------------------------------------------------------


def _zone(tz: object) -> ZoneInfo:
    # Same loader as startup: the windows use exactly the pinned tz data.
    return load_spend_window_zone(tz)  # type: ignore[arg-type]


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
    """Q-87 (Q-13): ``Retry-After`` delta-seconds until the window resets (integer, >= 1).

    Rounded **up**, so a client that waits exactly this long is never early.
    When several windowed caps are breached, send the **largest** value.
    """
    delta = window_reset_utc(now_utc, tz, period) - _utc_instant(now_utc)
    # Exact integer arithmetic (no float): whole seconds, plus one for any remainder.
    seconds = delta.days * 86_400 + delta.seconds + (1 if delta.microseconds else 0)
    return max(1, seconds)
