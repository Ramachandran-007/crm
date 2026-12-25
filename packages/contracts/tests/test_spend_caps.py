"""Q-70 (Q-8) / Q-85 (Q-11) / Q-87 (Q-13) spend-cap contract surface (S01-ratified §8, §8.4). Enforcement is S04."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from enum import IntEnum
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from revenueos_contracts import (
    AMOUNT_MINOR_MAX,
    SPEND_CAP_GLOBAL_MONTH_MINOR,
    SPEND_CAP_PER_GOAL_MINOR,
    SPEND_CAP_PER_TENANT_DAY_MINOR,
    SPEND_WINDOW_TZ,
    SpendWindow,
    SpendWindowZoneError,
    SpendWindowZoneErrorReason,
    load_spend_window_zone,
    remaining_budget_minor,
    reservation_allowed,
    retry_after_seconds,
    window_remaining_minor,
    window_reset_utc,
    window_start_utc,
)

IST = "Asia/Kolkata"
DAY, MONTH = SpendWindow.DAY, SpendWindow.MONTH


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)  # type: ignore[misc]


# ---- Q-85 (Q-11): remaining budget = lowest of the three; no clamping -----------------------------

def test_remaining_is_the_lowest_of_the_three() -> None:
    assert remaining_budget_minor(50_000, 200_000, 2_500_000) == 50_000
    assert remaining_budget_minor(50_000, 1_234, 2_500_000) == 1_234
    assert remaining_budget_minor(50_000, 200_000, 7) == 7
    assert remaining_budget_minor(0, 200_000, 2_500_000) == 0
    assert remaining_budget_minor(AMOUNT_MINOR_MAX, AMOUNT_MINOR_MAX, AMOUNT_MINOR_MAX) == AMOUNT_MINOR_MAX
    assert type(remaining_budget_minor(3, 2, 1)) is int


def test_window_remaining_never_negative() -> None:
    assert window_remaining_minor(SPEND_CAP_PER_TENANT_DAY_MINOR, 0) == 200_000
    assert window_remaining_minor(SPEND_CAP_PER_TENANT_DAY_MINOR, 199_999) == 1
    assert window_remaining_minor(SPEND_CAP_PER_TENANT_DAY_MINOR, 200_000) == 0
    # reconciliation overran the reservation: exhausted, not negative
    assert window_remaining_minor(SPEND_CAP_PER_TENANT_DAY_MINOR, 200_001) == 0


@pytest.mark.parametrize(
    ("estimate", "remaining", "allowed"),
    [(1, 1, True), (49_999, 50_000, True), (50_000, 50_000, True), (50_001, 50_000, False),
     (1, 0, False), (AMOUNT_MINOR_MAX, AMOUNT_MINOR_MAX, True), (AMOUNT_MINOR_MAX, AMOUNT_MINOR_MAX - 1, False)],
)
def test_reservation_allowed_no_clamping(estimate: int, remaining: int, allowed: bool) -> None:
    assert reservation_allowed(estimate, remaining) is allowed


def test_end_to_end_refusal_when_any_cap_is_lower() -> None:
    # goal has budget, tenant-day nearly spent: a call that fits the goal is still refused
    remaining = remaining_budget_minor(
        window_remaining_minor(SPEND_CAP_PER_GOAL_MINOR, 10_000),
        window_remaining_minor(SPEND_CAP_PER_TENANT_DAY_MINOR, 195_000),
        window_remaining_minor(SPEND_CAP_GLOBAL_MONTH_MINOR, 0),
    )
    assert remaining == 5_000
    assert reservation_allowed(5_000, remaining)
    assert not reservation_allowed(5_001, remaining)  # refused whole, never shrunk to 5_000


def test_zero_estimate_is_refused() -> None:
    # Restrictive (ADR Q-95 (Q-11a)): a 0 estimate would pass an exhausted cap (0 <= 0).
    with pytest.raises(ValueError):
        reservation_allowed(0, 0)
    with pytest.raises(ValueError):
        reservation_allowed(0, 50_000)


class _Paise(IntEnum):
    ONE = 1


NOT_INT: list[Any] = [True, False, 1.0, 0.5, Decimal(1), "1", None, b"1", _Paise.ONE, [1]]
OUT_OF_RANGE: list[int] = [-1, -(2**53), 2**53, 2**63]


@pytest.mark.parametrize("bad", NOT_INT)
def test_strict_int_only(bad: Any) -> None:
    with pytest.raises(TypeError):
        remaining_budget_minor(bad, 1, 1)
    with pytest.raises(TypeError):
        remaining_budget_minor(1, bad, 1)
    with pytest.raises(TypeError):
        remaining_budget_minor(1, 1, bad)
    with pytest.raises(TypeError):
        reservation_allowed(bad, 10)
    with pytest.raises(TypeError):
        reservation_allowed(1, bad)
    with pytest.raises(TypeError):
        window_remaining_minor(bad, 0)
    with pytest.raises(TypeError):
        window_remaining_minor(10, bad)


@pytest.mark.parametrize("bad", OUT_OF_RANGE)
def test_money_rule_range(bad: int) -> None:
    with pytest.raises(ValueError):
        remaining_budget_minor(bad, 1, 1)
    with pytest.raises(ValueError):
        remaining_budget_minor(1, 1, bad)
    with pytest.raises(ValueError):
        reservation_allowed(bad, 10)
    with pytest.raises(ValueError):
        reservation_allowed(1, bad)
    with pytest.raises(ValueError):
        window_remaining_minor(bad, 0)
    with pytest.raises(ValueError):
        window_remaining_minor(10, bad)


# ---- Q-87 (Q-13): calendar windows in Asia/Kolkata, stored in UTC ---------------------------------

def test_default_window_tz() -> None:
    assert SPEND_WINDOW_TZ == "Asia/Kolkata"
    assert ZoneInfo(SPEND_WINDOW_TZ).utcoffset(datetime(2026, 12, 12)) == timedelta(hours=5, minutes=30)
    assert [w.value for w in SpendWindow] == ["day", "month"]


# IST midnight is 18:30 UTC on the previous calendar day.
DAY_CASES = [
    # now (UTC)                         start (UTC)                reset (UTC)                retry-after
    (utc(2026, 12, 12, 18, 29, 59), utc(2026, 12, 11, 18, 30), utc(2026, 12, 12, 18, 30), 1),
    (utc(2026, 12, 12, 18, 30, 0), utc(2026, 12, 12, 18, 30), utc(2026, 12, 13, 18, 30), 86_400),
    (utc(2026, 12, 12, 18, 30, 1), utc(2026, 12, 12, 18, 30), utc(2026, 12, 13, 18, 30), 86_399),
    (utc(2026, 12, 12, 0, 0, 0), utc(2026, 12, 11, 18, 30), utc(2026, 12, 12, 18, 30), 66_600),
    # UTC midnight is NOT a boundary: 23:59:59Z and 00:00:00Z are in the same IST day
    (utc(2026, 12, 12, 23, 59, 59), utc(2026, 12, 12, 18, 30), utc(2026, 12, 13, 18, 30), 66_601),
    (utc(2026, 12, 13, 0, 0, 0), utc(2026, 12, 12, 18, 30), utc(2026, 12, 13, 18, 30), 66_600),
    # year rollover
    (utc(2026, 12, 31, 18, 29, 59), utc(2026, 12, 30, 18, 30), utc(2026, 12, 31, 18, 30), 1),
    (utc(2026, 12, 31, 18, 30, 0), utc(2026, 12, 31, 18, 30), utc(2027, 1, 1, 18, 30), 86_400),
]


@pytest.mark.parametrize(("now", "start", "reset", "retry"), DAY_CASES)
def test_day_window_ist(now: datetime, start: datetime, reset: datetime, retry: int) -> None:
    assert window_start_utc(now, IST, DAY) == start
    assert window_reset_utc(now, IST, DAY) == reset
    assert retry_after_seconds(now, IST, DAY) == retry
    assert window_reset_utc(now, IST, "day") == reset  # string form accepted
    assert window_reset_utc(now, IST, DAY).utcoffset() == timedelta(0)  # stored in UTC
    assert window_start_utc(now, IST, DAY).utcoffset() == timedelta(0)


MONTH_CASES = [
    # last second of Dec 2026 IST -> resets at 2027-01-01 00:00 IST (year rollover)
    (utc(2026, 12, 31, 18, 29, 59), utc(2026, 11, 30, 18, 30), utc(2026, 12, 31, 18, 30), 1),
    # first instant of Jan 2027 IST (still Dec 31 in UTC)
    (utc(2026, 12, 31, 18, 30, 0), utc(2026, 12, 31, 18, 30), utc(2027, 1, 31, 18, 30), 31 * 86_400),
    (utc(2026, 12, 31, 20, 0, 0), utc(2026, 12, 31, 18, 30), utc(2027, 1, 31, 18, 30), 31 * 86_400 - 5_400),
    # Nov -> Dec boundary
    (utc(2026, 11, 30, 18, 30, 0), utc(2026, 11, 30, 18, 30), utc(2026, 12, 31, 18, 30), 31 * 86_400),
    (utc(2026, 11, 30, 18, 29, 59), utc(2026, 10, 31, 18, 30), utc(2026, 11, 30, 18, 30), 1),
    # February, non-leap and leap
    (utc(2027, 2, 15, 0, 0, 0), utc(2027, 1, 31, 18, 30), utc(2027, 2, 28, 18, 30), None),
    (utc(2028, 2, 15, 0, 0, 0), utc(2028, 1, 31, 18, 30), utc(2028, 2, 29, 18, 30), None),
    (utc(2028, 2, 29, 18, 29, 59), utc(2028, 1, 31, 18, 30), utc(2028, 2, 29, 18, 30), 1),
]


@pytest.mark.parametrize(("now", "start", "reset", "retry"), MONTH_CASES)
def test_month_window_ist(now: datetime, start: datetime, reset: datetime, retry: int | None) -> None:
    assert window_start_utc(now, IST, MONTH) == start
    assert window_reset_utc(now, IST, MONTH) == reset
    expected = retry if retry is not None else int((reset - now).total_seconds())
    assert retry_after_seconds(now, IST, MONTH) == expected


def test_retry_after_rounds_up_and_is_at_least_one() -> None:
    reset = utc(2026, 12, 12, 18, 30)
    assert retry_after_seconds(reset - timedelta(microseconds=1), IST, DAY) == 1
    assert retry_after_seconds(reset - timedelta(seconds=1, microseconds=1), IST, DAY) == 2
    assert retry_after_seconds(reset - timedelta(milliseconds=500), IST, DAY) == 1
    assert retry_after_seconds(reset, IST, DAY) == 86_400  # new window just started
    for r in (retry_after_seconds(reset - timedelta(microseconds=1), IST, p) for p in SpendWindow):
        assert type(r) is int and r >= 1


def test_utc_tzinfo_variants_are_equivalent() -> None:
    now = utc(2026, 12, 12, 18, 29, 59)
    for tzinfo in (UTC, timezone.utc, ZoneInfo("UTC"), ZoneInfo("Etc/UTC")):
        assert retry_after_seconds(now.replace(tzinfo=tzinfo), IST, DAY) == 1


# The time zone is per deployment: the functions must hold in any IANA zone, including DST
# zones and zones whose local midnight can fall in a DST gap.
@pytest.mark.parametrize("tz", [IST, "UTC", "Europe/London", "America/Santiago", "America/New_York",
                                "Asia/Tokyo", "Pacific/Chatham", "America/St_Johns"])
@pytest.mark.parametrize("period", list(SpendWindow))
def test_window_invariants_in_any_zone(tz: str, period: SpendWindow) -> None:
    zone = ZoneInfo(tz)
    now = utc(2026, 1, 1, 0, 7, 13)
    end = utc(2027, 1, 3)
    while now < end:
        start = window_start_utc(now, tz, period)
        reset = window_reset_utc(now, tz, period)
        assert start <= now < reset
        assert window_start_utc(reset, tz, period) == reset  # windows tile with no gap or overlap
        local_now = now.astimezone(zone).date()
        local_start = start.astimezone(zone)
        assert local_start.date() == (local_now if period is DAY else local_now.replace(day=1))
        # local midnight, or the first instant after a DST gap that swallowed midnight
        assert local_start.minute == 0 and local_start.second == 0 and local_start.hour <= 1
        assert retry_after_seconds(now, tz, period) == int((reset - now).total_seconds()) + (
            1 if (reset - now).microseconds else 0
        )
        now += timedelta(hours=7, minutes=31)


def test_london_spring_forward_day_is_23_hours() -> None:
    # 2026-03-29: clocks go 01:00 GMT -> 02:00 BST; the local day is 23 hours long.
    start = utc(2026, 3, 29, 0, 0)
    assert window_start_utc(start, "Europe/London", DAY) == start
    assert retry_after_seconds(start, "Europe/London", DAY) == 23 * 3_600


@pytest.mark.parametrize(
    "now",
    [datetime(2026, 12, 12, 18, 30), datetime(2026, 12, 13, 0, 0, tzinfo=ZoneInfo(IST)),
     datetime(2026, 12, 13, 0, 0, tzinfo=timezone(timedelta(hours=5, minutes=30))),
     "2026-12-12T18:30:00Z", 1_797_100_000, None],
)
def test_now_must_be_aware_utc(now: Any) -> None:
    for fn in (window_start_utc, window_reset_utc, retry_after_seconds):
        with pytest.raises(ValueError):
            fn(now, IST, DAY)


@pytest.mark.parametrize(
    "tz",
    ["", "IST", "UTC+5:30", "+05:30", "asia/kolkata", " Asia/Kolkata", "Asia", "localtime", "posixrules",
     "Factory", "../etc/passwd", "/etc/localtime", None, 330],
)
def test_tz_must_be_a_real_iana_zone(tz: Any) -> None:
    now = utc(2026, 12, 12)
    for fn in (window_start_utc, window_reset_utc, retry_after_seconds):
        with pytest.raises(ValueError):
            fn(now, tz, DAY)


@pytest.mark.parametrize("period", ["DAY", "Day", "week", "year", "", None, 1, "rolling_24h"])
def test_period_is_day_or_month_only(period: Any) -> None:
    now = utc(2026, 12, 12)
    for fn in (window_start_utc, window_reset_utc, retry_after_seconds):
        with pytest.raises(ValueError):
            fn(now, IST, period)


# ---- tzdata (owner ruling "tzdata", S01-ratified §8.5, contract 0.3.2) ---------------------

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def test_tzdata_is_a_pinned_runtime_dependency() -> None:
    import tomllib

    deps = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["dependencies"]
    tz = [d for d in deps if d.split("==")[0].strip().lower() == "tzdata"]
    assert len(tz) == 1 and tz[0].count("==") == 1, tz  # exact pin, no range
    import tzdata  # the installed version is the pinned one

    assert tz[0].split("==")[1].strip() == tzdata.__version__


def test_default_zone_loads_from_tzdata() -> None:
    zone = load_spend_window_zone()
    assert str(zone) == SPEND_WINDOW_TZ == "Asia/Kolkata"
    assert zone.utcoffset(datetime(2026, 12, 12)) == timedelta(hours=5, minutes=30)
    assert load_spend_window_zone(SPEND_WINDOW_TZ) is zone  # cached
    # same answer as the stdlib lookup for this instant
    now = utc(2026, 12, 12, 18, 30)
    assert now.astimezone(zone).replace(tzinfo=None) == now.astimezone(ZoneInfo(IST)).replace(tzinfo=None)


@pytest.mark.parametrize("name", ["UTC", "Etc/UTC", "Europe/London", "America/Argentina/Buenos_Aires",
                                  "Etc/GMT+5", "America/Port-au-Prince", "Asia/Calcutta"])
def test_other_iana_zones_load(name: str) -> None:
    assert str(load_spend_window_zone(name)) == name


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("localtime", SpendWindowZoneErrorReason.HOST_DEPENDENT),
        ("posixrules", SpendWindowZoneErrorReason.HOST_DEPENDENT),
        ("Factory", SpendWindowZoneErrorReason.HOST_DEPENDENT),  # shipped by tzdata, refused by name
        ("posix/Asia/Kolkata", SpendWindowZoneErrorReason.HOST_DEPENDENT),
        ("right/Asia/Kolkata", SpendWindowZoneErrorReason.HOST_DEPENDENT),
        ("LOCALTIME", SpendWindowZoneErrorReason.HOST_DEPENDENT),
        ("factory", SpendWindowZoneErrorReason.HOST_DEPENDENT),
        ("Right/UTC", SpendWindowZoneErrorReason.HOST_DEPENDENT),
        ("/etc/localtime", SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        ("/usr/share/zoneinfo/Asia/Kolkata", SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        ("../etc/passwd", SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        ("Asia/../Asia/Kolkata", SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        ("Asia/./Kolkata", SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        (" Asia/Kolkata", SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        ("Asia/Kolkata\n", SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        ("Asia/Kolkata\x00", SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        ("Asia//Kolkata", SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        ("", SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        ("UTC+5:30", SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        ("A" * 65, SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        (None, SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        (330, SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        (b"Asia/Kolkata", SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
        ("asia/kolkata", SpendWindowZoneErrorReason.UNKNOWN_ZONE),  # exact, case-sensitive
        ("IST", SpendWindowZoneErrorReason.UNKNOWN_ZONE),
        ("Asia", SpendWindowZoneErrorReason.UNKNOWN_ZONE),  # a directory, not a zone
        ("Mars/Olympus_Mons", SpendWindowZoneErrorReason.UNKNOWN_ZONE),
        ("zone1970.tab", SpendWindowZoneErrorReason.NOT_A_ZONE_NAME),
    ],
)
def test_zone_refusals(name: Any, reason: SpendWindowZoneErrorReason) -> None:
    with pytest.raises(SpendWindowZoneError) as info:
        load_spend_window_zone(name)
    assert info.value.reason is reason
    assert isinstance(info.value, ValueError)  # window functions keep raising ValueError
    if isinstance(name, str) and name:
        assert name not in str(info.value)  # the configured value is never echoed
    # the window functions use the same loader, so they refuse the same names
    with pytest.raises(SpendWindowZoneError):
        window_reset_utc(utc(2026, 12, 12), name, DAY)


def _run_isolated(code: str, env_tzpath: str) -> dict[str, Any]:
    env = {k: v for k, v in os.environ.items() if k not in ("TZ", "PYTHONTZPATH")}
    env["PYTHONTZPATH"] = env_tzpath
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, env=env,
                         check=False, timeout=60)
    assert out.returncode == 0, out.stderr
    result: dict[str, Any] = json.loads(out.stdout)
    return result


_PROBE = """
import json, os, zoneinfo
from datetime import datetime, UTC
from revenueos_contracts import load_spend_window_zone, window_reset_utc
on_tzpath = any(os.path.exists(os.path.join(p, "Asia", "Kolkata")) for p in zoneinfo.TZPATH)
try:  # what a plain stdlib lookup does with this host (TZPATH first, then tzdata)
    zoneinfo.ZoneInfo.no_cache("Asia/Kolkata")
    stdlib = "ok"
except ValueError:
    stdlib = "invalid_host_file"
z = load_spend_window_zone()
print(json.dumps({
    "tzpath": list(zoneinfo.TZPATH),
    "found_on_tzpath": on_tzpath,
    "stdlib": stdlib,
    "zone": str(z),
    "offset_s": z.utcoffset(datetime(2026, 12, 12)).total_seconds(),
    "reset": window_reset_utc(datetime(2026, 12, 12, 18, 29, 59, tzinfo=UTC), "Asia/Kolkata", "day").isoformat(),
}))
"""


def test_kolkata_loads_from_tzdata_without_system_tz_database(tmp_path: Path) -> None:
    # PYTHONTZPATH="" -> zoneinfo.TZPATH is empty: no system tz database is visible at all.
    r = _run_isolated(_PROBE, "")
    assert r["tzpath"] == []
    assert r["found_on_tzpath"] is False
    assert r["zone"] == "Asia/Kolkata"
    assert r["offset_s"] == 19_800.0
    assert r["reset"] == "2026-12-12T18:30:00+00:00"
    # PYTHONTZPATH=<empty dir> -> TZPATH holds only a directory with no zone files.
    empty = tmp_path / "empty-tzpath"
    empty.mkdir()
    r = _run_isolated(_PROBE, str(empty))
    assert r["tzpath"] == [str(empty)]
    assert r["found_on_tzpath"] is False
    assert r["zone"] == "Asia/Kolkata"
    assert r["reset"] == "2026-12-12T18:30:00+00:00"


def test_host_tz_database_is_never_read(tmp_path: Path) -> None:
    # A host tz database whose Asia/Kolkata is garbage must not change the result: the loader
    # reads only the pinned tzdata package.
    fake = tmp_path / "fake-zoneinfo"
    (fake / "Asia").mkdir(parents=True)
    (fake / "Asia" / "Kolkata").write_bytes(b"not a tzif file")
    r = _run_isolated(_PROBE, str(fake))
    assert r["tzpath"] == [str(fake)]
    assert r["found_on_tzpath"] is True
    assert r["stdlib"] == "invalid_host_file"  # a plain ZoneInfo() would have read the host file
    assert r["zone"] == "Asia/Kolkata"
    assert r["offset_s"] == 19_800.0


def test_missing_tzdata_refuses() -> None:
    # Simulate an environment without the tzdata package: the loader must refuse, never fall
    # back to the host database.
    code = """
import json, sys
sys.modules["tzdata"] = None  # import of tzdata now raises ImportError
from revenueos_contracts import SpendWindowZoneError, load_spend_window_zone
try:
    load_spend_window_zone()
except SpendWindowZoneError as e:
    print(json.dumps({"reason": e.reason.value}))
else:
    print(json.dumps({"reason": None}))
"""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONTZPATH"}
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, env=env,
                         check=False, timeout=60)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == {"reason": "tzdata_unavailable"}
