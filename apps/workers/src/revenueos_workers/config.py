"""Settings from environment variables, and what each process may hold. Pure: no I/O.

Design: ``S02_DB_RELAY_DESIGN.md`` sections 3.1 and 10, ``S03_WORKFLOW_DESIGN.md`` sections 9 and 12,
``S04_PLANNER_DESIGN.md`` sections 4.2 and 14.

An invalid value raises ``ConfigError(var)``. The value itself is never kept or shown.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from revenueos_contracts.workflow import GoalActivity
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
MONITOR_DSN_ENV: Final = "REVENUEOS_MONITOR_DATABASE_URL"
AGENT_DSN_ENV: Final = "REVENUEOS_AGENT_DATABASE_URL"  # the agent worker only, and never beside another one (D-61)
TEMPORAL_ADDRESS_ENV: Final = "REVENUEOS_TEMPORAL_ADDRESS"

FAULT_INJECT_ENV: Final = "REVENUEOS_FAULT_INJECT"
FAULT_EVENT_ENV: Final = "REVENUEOS_FAULT_EVENT_ID"
TEST_LEASE_ENV: Final = "REVENUEOS_RELAY_TEST_LEASE_MS"
# Shorter times for tests. Each can only shorten the value that the process uses otherwise.
TEST_REFUSAL_WAIT_ENV: Final = "REVENUEOS_RELAY_TEST_REFUSAL_WAIT_MS"
TEST_READ_INTERVAL_ENV: Final = "REVENUEOS_WORKFLOW_TEST_READ_INTERVAL_MS"
TEST_PARK_ENV: Final = "REVENUEOS_WORKFLOW_TEST_PARK_MS"
TEST_MONITOR_LIMIT_ENV: Final = "REVENUEOS_MONITOR_TEST_LIMIT_MS"  # one value for every limit of the monitor
# Refused by every process outside the profile ``test``, also if the variable belongs to another process.
TEST_ONLY_ENV: Final = (
    FAULT_INJECT_ENV,
    FAULT_EVENT_ENV,
    TEST_LEASE_ENV,
    TEST_REFUSAL_WAIT_ENV,
    TEST_READ_INTERVAL_ENV,
    TEST_PARK_ENV,
    TEST_MONITOR_LIMIT_ENV,
)
STARTUP_WAIT_ENV: Final = "REVENUEOS_DB_STARTUP_WAIT_S"
SPEND_WINDOW_TZ_ENV: Final = "REVENUEOS_SPEND_WINDOW_TZ"  # the same value as in the API

# There is no adapter for a real AI provider and no switch for one (D-62). A setting that looks like one stops every
# process in every profile: whoever set it expects something that would not happen, or must not.
PROVIDER_PREFIXES: Final = (
    "REVENUEOS_MODEL_", "AI21_", "ANTHROPIC_", "AZURE_AI_", "AZURE_OPENAI_", "COHERE_", "DEEPSEEK_", "FIREWORKS_", "GEMINI_",
    "GOOGLE_GENAI_", "GOOGLE_GENERATIVE_AI_", "GROQ_", "HUGGINGFACE_", "LITELLM_", "MISTRAL_", "OLLAMA_", "OPENAI_",
    "OPENROUTER_", "PERPLEXITY_", "REPLICATE_", "TOGETHER_", "VERTEXAI_", "VERTEX_AI_", "VOYAGE_", "XAI_",
)  # fmt: skip
PROVIDER_NAMES: Final = frozenset({"AWS_BEARER_TOKEN_BEDROCK", "CO_API_KEY", "GOOGLE_API_KEY", "HF_TOKEN"})

# Listed here, so that the startup check does not import the fault module (design 10.5).
RELAY_FAULT_POINTS: Final = frozenset(
    {
        "relay_kill_before_claim",
        "relay_kill_before_claim_commit",
        "relay_kill_after_claim",
        "relay_poison_kill",
        "relay_error_before_signal",  # not a kill: an error in our own code before Temporal is called
        "relay_kill_after_signal",  # Temporal has answered, no receipt yet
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
# The activities that write, as in ``revenueos_orchestrator.activities.FAULT_POINTS``. ``slow`` holds the transaction open
# for SLOW_STEP_SECONDS before its commit; ``hold_before_transaction`` holds one attempt per goal for HOLD_STEP_SECONDS.
ACTIVITY_FAULT_POINTS: Final = frozenset(
    f"{activity}_{moment}"
    for activity in GoalActivity
    if activity not in (GoalActivity.READ_GOAL, GoalActivity.CALL_MODEL)
    for moment in ("kill_before_transaction", "hold_before_transaction", "slow", "kill_before_commit", "kill_after_commit")
)
# As in ``revenueos_agents.CALL_FAULT_POINTS``.
AGENT_FAULT_POINTS: Final = frozenset(
    f"{GoalActivity.CALL_MODEL}_kill_{moment}" for moment in ("before_claim", "after_claim", "after_answer", "after_store")
)
MONITOR_FAULT_POINTS: Final = frozenset({"monitor_kill_before_start"})  # between describe and start

KNOWN_PROFILES: Final = frozenset({"local", "test", "staging", "pilot", "production"})
LOCAL_TEST_PROFILES: Final = frozenset({"local", "test"})

LEASE_RESERVE_SECONDS: Final = 10
MIN_MAX_ATTEMPTS: Final = 8  # the refusal statement in queue.py counts on it (S03 design 2.4)
CONSUMERS: Final = 1  # design 2.9; the startup check refuses any other number


@dataclass(frozen=True)
class Process:
    """What one process may hold (S03 design, table in section 9). Anything else stops it at the start."""

    name: str  # also its fixed identity in Temporal (SR-119)
    dsns: tuple[str, ...] = ()
    fault_points: frozenset[str] = frozenset()
    temporal: bool = True
    local_only: bool = True


RELAY: Final = Process("revenueos-relay", (RELAY_DSN_ENV, APP_DSN_ENV), RELAY_FAULT_POINTS)
WORKFLOW_WORKER: Final = Process("revenueos-workflow-worker")
ACTIVITY_WORKER: Final = Process("revenueos-activity-worker", (APP_DSN_ENV,), ACTIVITY_FAULT_POINTS)
AGENT_WORKER: Final = Process("revenueos-agent-worker", (AGENT_DSN_ENV,), AGENT_FAULT_POINTS)
MONITOR: Final = Process("revenueos-monitor", (MONITOR_DSN_ENV,), MONITOR_FAULT_POINTS)
PURGE: Final = Process("revenueos-purge", (PURGE_DSN_ENV,), PURGE_FAULT_POINTS, temporal=False, local_only=False)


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


_LOOPBACK_ADDRESS = re.compile(r"127\.0\.0\.1:([1-9][0-9]{0,4})")


def temporal_address(env: Mapping[str, str]) -> str:
    """``127.0.0.1:<port>`` and nothing else: no URL, no name, not even ``localhost`` (OD-9, S03-SEC-45)."""
    value = env.get(TEMPORAL_ADDRESS_ENV) or ""
    match = _LOOPBACK_ADDRESS.fullmatch(value)
    if match is None or int(match[1]) > 65535:
        raise ConfigError(TEMPORAL_ADDRESS_ENV)
    return value


def shortened_ms(env: Mapping[str, str], var: str, default_ms: int) -> int:
    """A time in ms that a test may shorten. ``check_environment`` has refused ``var`` outside the test profile."""
    if var not in env:
        return default_ms
    if not env[var]:
        raise ConfigError(var)
    return _int(env, var, 0, 10, default_ms)


def provider_setting(env: Mapping[str, str]) -> str | None:
    """The name of one setting for an AI provider, if there is any. An empty one counts too."""
    return next((v for v in sorted(env) if v.upper() in PROVIDER_NAMES or v.upper().startswith(PROVIDER_PREFIXES)), None)


def startup_wait_seconds(env: Mapping[str, str], default: int) -> int:
    return _int(env, STARTUP_WAIT_ENV, default, 0, 600)


@dataclass(frozen=True)
class WorkflowTimers:
    """Times of the goal workflow (S03 design, sections 3 and 6)."""

    read_interval_ms: int = 3_600_000  # it reads the goal at least this often
    park_ms: int = 300_000  # after the last attempt of an activity

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> WorkflowTimers:
        return cls(
            read_interval_ms=shortened_ms(env, TEST_READ_INTERVAL_ENV, cls.read_interval_ms),
            park_ms=shortened_ms(env, TEST_PARK_ENV, cls.park_ms),
        )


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
    refusal_wait_ms: int = RELAY_MAX_BACKOFF_SECONDS * 1000  # from the fourth refusal on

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
            max_attempts=_int(env, "REVENUEOS_RELAY_MAX_ATTEMPTS", cls.max_attempts, MIN_MAX_ATTEMPTS, 100),
            backoff_base_seconds=_int(env, "REVENUEOS_RELAY_BACKOFF_BASE_S", min(cls.backoff_base_seconds, cap), 1, cap),
            backoff_cap_seconds=cap,
            poll_interval_ms=_int(env, "REVENUEOS_RELAY_POLL_INTERVAL_MS", cls.poll_interval_ms, 10, 60_000),
            refusal_wait_ms=shortened_ms(env, TEST_REFUSAL_WAIT_ENV, cls.refusal_wait_ms),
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

    def refusal_wait(self, attempts: int) -> int:
        """Milliseconds to wait after a refusal: as above for the first three, then always the same."""
        return self.backoff_seconds(attempts) * 1000 if attempts <= 3 else self.refusal_wait_ms
