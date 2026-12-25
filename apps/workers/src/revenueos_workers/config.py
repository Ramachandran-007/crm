"""Settings from environment variables (design 3.1 and 10). Pure: no I/O.

An invalid value raises ``ConfigError(var)``. The value itself is never kept or shown.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from revenueos_persistence.held_events import (
    HELD_EVENT_LIMIT_ENV,
    HELD_EVENT_LIMIT_SECONDS,
    HeldEventSettingsError,
    assert_limit_covers_settings,
)
from revenueos_persistence.role_catalog import RELAY_MAX_BACKOFF_SECONDS, RELAY_MAX_LEASE_SECONDS

RELAY_DSN_ENV: Final = "REVENUEOS_RELAY_DATABASE_URL"
APP_DSN_ENV: Final = "REVENUEOS_APP_DATABASE_URL"
PURGE_DSN_ENV: Final = "REVENUEOS_PURGE_DATABASE_URL"

FAULT_INJECT_ENV: Final = "REVENUEOS_FAULT_INJECT"
FAULT_EVENT_ENV: Final = "REVENUEOS_FAULT_EVENT_ID"
TEST_LEASE_ENV: Final = "REVENUEOS_RELAY_TEST_LEASE_MS"
STARTUP_WAIT_ENV: Final = "REVENUEOS_DB_STARTUP_WAIT_S"

# Listed here, so that the startup check does not import the fault module (design 10.5).
RELAY_FAULT_POINTS: Final = frozenset(
    {
        "relay_kill_before_claim",
        "relay_kill_before_claim_commit",
        "relay_kill_after_claim",
        "relay_poison_kill",
        "consumer_kill_before_commit",
        "relay_kill_after_deliver",
        "relay_kill_before_ack_commit",
        "relay_kill_after_ack",
        "relay_slow_past_lease",
        "consumer_no_receipt",
        "consumer_error",
    }
)
PURGE_FAULT_POINTS: Final = frozenset({"purge_kill"})

KNOWN_PROFILES: Final = frozenset({"local", "test", "staging", "pilot", "production"})
LOCAL_TEST_PROFILES: Final = frozenset({"local", "test"})

LEASE_RESERVE_SECONDS: Final = 10
CONSUMERS: Final = 1  # design 2.9; the startup check refuses any other number


class ConfigError(ValueError):
    def __init__(self, var: str) -> None:
        self.var = var
        super().__init__(f"{var} is missing or invalid")


def resolve_profile(env: Mapping[str, str]) -> str:
    """Unset or empty means ``production`` (D-12). Not trimmed, not case-folded."""
    return env.get("REVENUEOS_ENV") or "production"


def _int(env: Mapping[str, str], var: str, default: int, low: int, high: int) -> int:
    raw = env.get(var)
    if raw is None or raw == "":
        return default
    if not raw.isascii() or not raw.isdigit() or len(raw) > 9 or not low <= int(raw) <= high:
        raise ConfigError(var)
    return int(raw)


def required_dsn(env: Mapping[str, str], var: str) -> str:
    value = (env.get(var) or "").strip()
    if not value:
        raise ConfigError(var)
    return value


def startup_wait_seconds(env: Mapping[str, str], default: int) -> int:
    return _int(env, STARTUP_WAIT_ENV, default, 0, 600)


@dataclass(frozen=True)
class RelaySettings:
    batch: int = 5
    per_tenant: int = 3
    dispatch_timeout_seconds: int = 10
    lease_ms: int = 60_000
    max_attempts: int = 8
    backoff_base_seconds: int = 1
    backoff_cap_seconds: int = RELAY_MAX_BACKOFF_SECONDS
    poll_interval_ms: int = 1_000

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> RelaySettings:
        batch = _int(env, "REVENUEOS_RELAY_BATCH", cls.batch, 1, 100)
        timeout = _int(env, "REVENUEOS_RELAY_DISPATCH_TIMEOUT_S", cls.dispatch_timeout_seconds, 1, 60)
        if batch > (RELAY_MAX_LEASE_SECONDS - LEASE_RESERVE_SECONDS) // (CONSUMERS * timeout):  # SR-94
            raise ConfigError("REVENUEOS_RELAY_BATCH")
        cap = _int(env, "REVENUEOS_RELAY_BACKOFF_CAP_S", cls.backoff_cap_seconds, 1, RELAY_MAX_BACKOFF_SECONDS)
        lease = _int(env, "REVENUEOS_RELAY_LEASE_S", cls.lease_ms // 1000, 1, RELAY_MAX_LEASE_SECONDS)
        if lease < batch * CONSUMERS * timeout + LEASE_RESERVE_SECONDS:
            raise ConfigError("REVENUEOS_RELAY_LEASE_S")
        lease_ms = lease * 1000
        if TEST_LEASE_ENV in env:  # the startup guard has refused it outside the test profile
            if not env[TEST_LEASE_ENV]:
                raise ConfigError(TEST_LEASE_ENV)
            lease_ms = _int(env, TEST_LEASE_ENV, 0, 10, RELAY_MAX_LEASE_SECONDS * 1000)
        settings = cls(
            batch=batch,
            per_tenant=_int(env, "REVENUEOS_RELAY_PER_TENANT", min(cls.per_tenant, batch), 1, batch),
            dispatch_timeout_seconds=timeout,
            lease_ms=lease_ms,
            max_attempts=_int(env, "REVENUEOS_RELAY_MAX_ATTEMPTS", cls.max_attempts, 1, 100),
            backoff_base_seconds=_int(env, "REVENUEOS_RELAY_BACKOFF_BASE_S", min(cls.backoff_base_seconds, cap), 1, cap),
            backoff_cap_seconds=cap,
            poll_interval_ms=_int(env, "REVENUEOS_RELAY_POLL_INTERVAL_MS", cls.poll_interval_ms, 10, 60_000),
        )
        # The operator may set a shorter limit, never one above the reviewed hour (design 3.8).
        limit = _int(env, HELD_EVENT_LIMIT_ENV, HELD_EVENT_LIMIT_SECONDS, 1, HELD_EVENT_LIMIT_SECONDS)
        try:
            assert_limit_covers_settings(
                max_attempts=settings.max_attempts,
                lease_seconds=max(lease, -(-lease_ms // 1000)),
                backoff_cap_seconds=cap,
                limit_seconds=limit,
            )
        except HeldEventSettingsError:
            raise ConfigError(HELD_EVENT_LIMIT_ENV) from None
        return settings

    def backoff_seconds(self, attempts: int) -> int:
        """Wait after attempt number ``attempts``: least(cap, base * 2^(attempts - 1))."""
        return min(self.backoff_cap_seconds, self.backoff_base_seconds << min(max(attempts - 1, 0), 30))
