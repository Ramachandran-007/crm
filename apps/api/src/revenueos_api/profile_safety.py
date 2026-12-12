"""One startup guard: ``assert_profile_safety()`` (S01-ratified §1.1; D-06, D-11, D-12; ADR-Q5, ADR-Q6).

A test-only capability fails closed outside local/test. Checks, in this order:

1. ``unknown_profile`` – ``REVENUEOS_ENV`` is not exactly one of ``local``, ``test``, ``staging``,
   ``pilot``, ``production``. Unset or empty means ``production`` (§1.1 check 4, D-12).
2. ``inspector_url`` – ``REVENUEOS_INSPECTOR_DATABASE_URL`` is present (even empty) outside
   local/test (§1.1 check 1, D-06). The API never reads that variable.
3. ``fault_inject`` – ``REVENUEOS_FAULT_INJECT`` is present (even empty) and the profile is not
   ``test``; or, in ``test``, names an unknown fault point (§1.1 check 3, D-12).
4. ``synthetic_key`` – outside local/test the loaded verification key's fingerprint equals the
   committed synthetic test key, whatever encoding the file used and whatever any other setting
   says (§1.1 check 2, D-11).
5. ``db_role`` – in EVERY profile, the runtime DB role is a superuser / BYPASSRLS / owner / member
   of another role, or the DSN names a forbidden user (ADR-Q6 restrictive default, P15).

On failure ``ProfileSafetyError(check)`` is raised. The run command prints exactly one stderr
line ``profile_safety_refused:<check>`` and exits non-zero before binding the port (H-SEC-1).
Messages never include a DSN, password or key material.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from sqlalchemy import Engine

from .config import KNOWN_PROFILES, LOCAL_TEST_PROFILES, resolve_profile
from .dev.synthetic_key import SYNTHETIC_PUBLIC_KEY_SHA256
from .keys import VerificationKey

__all__ = [
    "FAULT_INJECT_ENV",
    "INSPECTOR_URL_ENV",
    "SUPPORTED_FAULT_POINTS",
    "ProfileSafetyError",
    "assert_db_role_check",
    "assert_env_profile_safety",
    "assert_profile_safety",
]

INSPECTOR_URL_ENV: Final = "REVENUEOS_INSPECTOR_DATABASE_URL"
FAULT_INJECT_ENV: Final = "REVENUEOS_FAULT_INJECT"
SUPPORTED_FAULT_POINTS: Final = frozenset({"after_goal_insert"})

CHECKS: Final = ("unknown_profile", "inspector_url", "fault_inject", "synthetic_key", "db_role")


class ProfileSafetyError(RuntimeError):
    def __init__(self, check: str, detail: str) -> None:
        if check not in CHECKS:  # programming error guard: only documented names are printed
            raise ValueError("unknown profile-safety check name")
        self.check = check
        self.detail = detail
        super().__init__(f"profile_safety_refused:{check} {detail}")


def assert_env_profile_safety(env: Mapping[str, str]) -> str:
    """Checks 1-3 (environment only, no I/O). Returns the resolved profile."""
    profile = resolve_profile(env)
    if profile not in KNOWN_PROFILES:
        raise ProfileSafetyError("unknown_profile", "REVENUEOS_ENV is not a known profile")
    local_or_test = profile in LOCAL_TEST_PROFILES
    if not local_or_test and INSPECTOR_URL_ENV in env:
        raise ProfileSafetyError("inspector_url", f"{INSPECTOR_URL_ENV} must be absent outside local/test")
    if FAULT_INJECT_ENV in env:
        if profile != "test":
            raise ProfileSafetyError("fault_inject", f"{FAULT_INJECT_ENV} is honoured only when REVENUEOS_ENV=test")
        if env[FAULT_INJECT_ENV] not in SUPPORTED_FAULT_POINTS:
            raise ProfileSafetyError("fault_inject", f"{FAULT_INJECT_ENV} names an unsupported fault point")
    return profile


def assert_synthetic_key_check(profile: str, key: VerificationKey) -> None:
    """Check 4. Applies to every profile outside local/test, regardless of any other flag."""
    if profile not in LOCAL_TEST_PROFILES and key.fingerprint == SYNTHETIC_PUBLIC_KEY_SHA256:
        raise ProfileSafetyError("synthetic_key", "the committed synthetic test key is not allowed outside local/test")


def assert_db_role_check(engine: Engine) -> None:
    """Check 5, all profiles: the connected runtime role must pass ``assert_db_role_safe``."""
    from revenueos_persistence import UnsafeDatabaseRoleError, assert_db_role_safe

    try:
        with engine.connect() as conn:
            assert_db_role_safe(conn)
            conn.rollback()
    except UnsafeDatabaseRoleError as exc:
        raise ProfileSafetyError("db_role", "runtime DB role refused: " + ",".join(exc.problems)) from None


def assert_profile_safety(
    env: Mapping[str, str],
    *,
    verification_key: VerificationKey,
    engine: Engine | None,
) -> str:
    """Run every check (1-5) in order; returns the resolved profile.

    ``engine`` may be ``None`` only in unit tests of checks 1-4; the run command always
    passes the real engine so check 5 runs before the app accepts traffic.
    """
    profile = assert_env_profile_safety(env)
    assert_synthetic_key_check(profile, verification_key)
    if engine is not None:
        assert_db_role_check(engine)
    return profile
