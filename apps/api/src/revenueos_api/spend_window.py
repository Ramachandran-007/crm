"""Spend-window time zone (Q-87 (Q-13), S01-ratified §8.4; tzdata ruling §8.5).

The Q-70 (Q-8) spend caps use calendar windows in the deployment's time zone (default ``Asia/Kolkata``,
configured per deployment with ``REVENUEOS_SPEND_WINDOW_TZ``). From S04 on, ``GoalStore``
passes this name to ``revenueos_usage``, which calculates the windows; the activity worker must have
the same value. The owner ruled (§8.5 "tzdata") that the process must **refuse to start** in every
profile if the configured zone cannot be loaded. The startup guard (``profile_safety``, check
``spend_window_tz``) calls ``load_spend_window_zone`` exactly once.

The loader is the contracts one (``revenueos_contracts.load_spend_window_zone``, contracts
0.3.2), so the API and the window arithmetic use exactly the same zone data: zones come **only
from the pinned ``tzdata`` package**, never from the host's tz database. It refuses (raising
``SpendWindowZoneError``, a ``ValueError``) a name that is not an exact IANA key (empty, padded,
absolute path, ``..``, POSIX TZ string), a host-dependent key (``localtime``, ``posixrules``,
``Factory``, ``posix/...``, ``right/...``), a key the pinned tzdata does not ship, and a missing
or broken tzdata package.

This module adds only the API's resolution rule: unset means ``SPEND_WINDOW_TZ``
(``Asia/Kolkata``); a variable that is **present but empty** is passed through as ``""`` and
therefore refused (no silent default for an explicit empty value). The value is never trimmed or
case-folded. Errors carry no value: the caller reports only the check name.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from revenueos_contracts import SPEND_WINDOW_TZ, SpendWindowZoneError, load_spend_window_zone

__all__ = [
    "DEFAULT_SPEND_WINDOW_TZ",
    "SPEND_WINDOW_TZ_ENV",
    "SpendWindowZoneError",
    "load_spend_window_zone",
    "spend_window_tz_name",
]

SPEND_WINDOW_TZ_ENV: Final = "REVENUEOS_SPEND_WINDOW_TZ"
DEFAULT_SPEND_WINDOW_TZ: Final = SPEND_WINDOW_TZ  # "Asia/Kolkata" (contracts, Q-87 (Q-13))


def spend_window_tz_name(env: Mapping[str, str]) -> str:
    """The configured zone name, exactly as given. Unset means the default; empty stays empty."""
    raw = env.get(SPEND_WINDOW_TZ_ENV)
    return DEFAULT_SPEND_WINDOW_TZ if raw is None else raw
