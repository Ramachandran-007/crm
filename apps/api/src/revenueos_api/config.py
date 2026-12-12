"""Process configuration from environment variables (documented in docs/architecture/API_DESIGN.md §6).

Pure module: no FastAPI. Every value is validated here; an invalid value raises
``ConfigError(var)``, which the run command reports as ``startup_refused:config:<VAR>``
without echoing the value (it may be a DSN with a password).

Profiles (D-12, ADR-Q5): ``REVENUEOS_ENV`` unset or empty means ``production``. Known values
are exactly ``local``, ``test``, ``staging``, ``pilot``, ``production`` (case-sensitive, no
whitespace trimming). Any other value is refused by ``assert_profile_safety()``.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from .dev.synthetic_key import (
    SYNTHETIC_PUBLIC_KEY_PATH,
    SYNTHETIC_TOKEN_AUDIENCE,
    SYNTHETIC_TOKEN_ISSUER,
    SYNTHETIC_TOKEN_KID,
)

__all__ = [
    "APPLICATION_NAME",
    "KNOWN_PROFILES",
    "LOCAL_TEST_PROFILES",
    "ConfigError",
    "Settings",
    "resolve_profile",
]

APPLICATION_NAME: Final = "revenueos-api"  # H-SEC-3: pg_stat_activity.application_name
KNOWN_PROFILES: Final = frozenset({"local", "test", "staging", "pilot", "production"})
LOCAL_TEST_PROFILES: Final = frozenset({"local", "test"})

DEFAULT_HOST: Final = "127.0.0.1"
DEFAULT_PORT: Final = 8000
DEFAULT_POOL_SIZE: Final = 5
DEFAULT_LOCK_TIMEOUT_MS: Final = 5000  # D-09
DEFAULT_DB_STARTUP_WAIT_S: Final = 30
DEFAULT_SKEW_SECONDS: Final = 30
MAX_SKEW_SECONDS: Final = 60  # D-11
MAX_LIFETIME_SECONDS: Final = 900  # D-11: 15 minutes


class ConfigError(ValueError):
    """A configuration variable is missing or invalid. ``var`` names it; the value is never kept."""

    def __init__(self, var: str, problem: str) -> None:
        self.var = var
        super().__init__(f"{var}: {problem}")


def resolve_profile(env: Mapping[str, str]) -> str:
    """Return the raw profile string: unset or empty means ``production`` (D-12).

    The value is NOT trimmed or case-folded (``" test"`` and ``"Test"`` are unknown).
    """
    raw = env.get("REVENUEOS_ENV")
    return "production" if raw is None or raw == "" else raw


def _int(env: Mapping[str, str], var: str, default: int, lo: int, hi: int) -> int:
    raw = env.get(var)
    if raw is None or raw == "":
        return default
    if not raw.isascii() or not raw.isdigit():
        raise ConfigError(var, "must be a decimal integer")
    value = int(raw)
    if not (lo <= value <= hi):
        raise ConfigError(var, f"must be in {lo}..{hi}")
    return value


def _str(env: Mapping[str, str], var: str, default: str) -> str:
    raw = env.get(var)
    if raw is None or raw == "":
        return default
    if len(raw) > 256 or not raw.isprintable():
        raise ConfigError(var, "must be printable and at most 256 characters")
    return raw


@dataclass(frozen=True)
class Settings:
    profile: str
    database_url: str
    host: str
    port: int
    db_pool_size: int
    db_lock_timeout_ms: int
    db_startup_wait_s: int
    token_public_key_file: Path
    token_issuer: str
    token_audience: str
    token_kid: str
    token_skew_seconds: int
    token_max_lifetime_seconds: int
    fault_inject: str | None
    log_level: str

    @property
    def is_local_or_test(self) -> bool:
        return self.profile in LOCAL_TEST_PROFILES

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        dsn = (env.get("REVENUEOS_DATABASE_URL") or "").strip()
        if not dsn:
            raise ConfigError("REVENUEOS_DATABASE_URL", "is required (app-role DSN, never the superuser)")
        key_file = env.get("REVENUEOS_TOKEN_PUBLIC_KEY_FILE") or ""
        log_level = _str(env, "REVENUEOS_LOG_LEVEL", "INFO").upper()
        if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
            raise ConfigError("REVENUEOS_LOG_LEVEL", "must be DEBUG, INFO, WARNING or ERROR")
        return cls(
            profile=resolve_profile(env),
            database_url=dsn,
            host=_str(env, "REVENUEOS_API_HOST", DEFAULT_HOST),
            port=_int(env, "REVENUEOS_API_PORT", DEFAULT_PORT, 1, 65535),
            db_pool_size=_int(env, "REVENUEOS_DB_POOL_SIZE", DEFAULT_POOL_SIZE, 1, 100),
            db_lock_timeout_ms=_int(env, "REVENUEOS_DB_LOCK_TIMEOUT_MS", DEFAULT_LOCK_TIMEOUT_MS, 1, 600_000),
            db_startup_wait_s=_int(env, "REVENUEOS_DB_STARTUP_WAIT_S", DEFAULT_DB_STARTUP_WAIT_S, 0, 600),
            # Unset -> the committed synthetic public key. Outside local/test the startup guard
            # then refuses to boot (fail closed): production must configure its own key.
            token_public_key_file=Path(key_file) if key_file else SYNTHETIC_PUBLIC_KEY_PATH,
            token_issuer=_str(env, "REVENUEOS_TOKEN_ISSUER", SYNTHETIC_TOKEN_ISSUER),
            token_audience=_str(env, "REVENUEOS_TOKEN_AUDIENCE", SYNTHETIC_TOKEN_AUDIENCE),
            token_kid=_str(env, "REVENUEOS_TOKEN_KID", SYNTHETIC_TOKEN_KID),
            token_skew_seconds=_int(env, "REVENUEOS_TOKEN_SKEW_SECONDS", DEFAULT_SKEW_SECONDS, 0, MAX_SKEW_SECONDS),
            token_max_lifetime_seconds=_int(
                env, "REVENUEOS_TOKEN_MAX_LIFETIME_SECONDS", MAX_LIFETIME_SECONDS, 1, MAX_LIFETIME_SECONDS
            ),
            fault_inject=env.get("REVENUEOS_FAULT_INJECT"),
            log_level=log_level,
        )
