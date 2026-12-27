"""Bounds of plans, model calls and tools (contract 0.6.0).

Design: ``docs/architecture/S04_PLANNER_DESIGN.md`` §3, §4.4, §5.4, §7.1, §8 and §9.2. Constants
in code: never read from a plan, a request or a setting. A change needs a review (OD-10).

``MODEL_CALL_LIMIT_SECONDS`` and ``RUN_SECONDS`` are written in migration 0005 as well; a test
compares the two. Only profile ``test`` may lower the heartbeat times.
"""

from __future__ import annotations

from typing import Final

__all__ = [
    "CLAIM_WAIT_SECONDS",
    "HEARTBEAT_SECONDS",
    "HEARTBEAT_TIMEOUT_SECONDS",
    "MAX_ANSWER_BYTES",
    "MAX_ANSWER_DEPTH",
    "MAX_CALLS_PER_AGENT_PROCESS",
    "MAX_CALLS_PER_PHASE",
    "MAX_CONTEXT_BYTES",
    "MAX_COUNTED_ATTEMPTS",
    "MAX_INSTRUCTIONS_BYTES",
    "MAX_OUTPUT_TOKENS",
    "MAX_PLAN_CHAIN",
    "MAX_PLAN_TASKS",
    "MAX_PLAUSIBLE_TOKENS_IN",
    "MAX_PLAUSIBLE_TOKENS_OUT",
    "MAX_RUN_NO",
    "MAX_STEP_ANSWER_BYTES",
    "MAX_TASK_CALLS",
    "MAX_TASK_TOOL_CALLS",
    "MAX_TOOL_RESULT_BYTES",
    "MODEL_CALL_LIMIT_SECONDS",
    "MODEL_CALL_SECONDS",
    "NOT_STARTED_WAIT_SECONDS",
    "RUN_SECONDS",
    "SETTLEMENT_MISSING_AFTER_SECONDS",
    "SETTLE_RETRY_SECONDS",
]

# ---- plan and tasks (§3.1, §8) ----
MAX_PLAN_TASKS: Final = 12
MAX_PLAN_CHAIN: Final = 4  # tasks that wait for each other, in a row
MAX_TASK_CALLS: Final = 3
MAX_TASK_TOOL_CALLS: Final = MAX_TASK_CALLS - 1  # the last call must be ``finish``
MAX_COUNTED_ATTEMPTS: Final = 2  # per phase; then the goal is blocked (§5.5)
# Every call of a phase that was started, whatever came of it (SR-143). It leaves room for calls that a person stopped,
# and ``reserve`` enforces it, so no outcome that the agent process can choose makes the reservations go on.
MAX_CALLS_PER_PHASE: Final = 5
MAX_RUN_NO: Final = 999

# ---- sizes (§3.3, §4.4, §5.2, §7.1) ----
MAX_ANSWER_BYTES: Final = 16_384
MAX_STEP_ANSWER_BYTES: Final = 4_096
MAX_ANSWER_DEPTH: Final = 8
MAX_INSTRUCTIONS_BYTES: Final = 8_192
MAX_CONTEXT_BYTES: Final = 16_384  # the ``data`` part of a request
MAX_OUTPUT_TOKENS: Final = 4_096
# No call has more tokens than these: a token has at least one byte, and the request limits the output. A higher count
# is not true and has no cost (``prices``). The two together cost exactly the estimate (SR-143).
MAX_PLAUSIBLE_TOKENS_IN: Final = MAX_INSTRUCTIONS_BYTES + MAX_CONTEXT_BYTES
MAX_PLAUSIBLE_TOKENS_OUT: Final = MAX_OUTPUT_TOKENS
MAX_TOOL_RESULT_BYTES: Final = 4_096

# ---- times in seconds (§5.4, §5.5, §9.2, §11.1) ----
MODEL_CALL_SECONDS: Final = 120  # our own timer around the adapter
MODEL_CALL_LIMIT_SECONDS: Final = 150  # from the claim, on database time; also start-to-close
CLAIM_WAIT_SECONDS: Final = 300  # schedule-to-start: no agent worker takes the call
RUN_SECONDS: Final = CLAIM_WAIT_SECONDS + MODEL_CALL_LIMIT_SECONDS  # from the reservation to its end time
HEARTBEAT_SECONDS: Final = 5  # also how often a running call asks the database
HEARTBEAT_TIMEOUT_SECONDS: Final = 20
SETTLE_RETRY_SECONDS: Final = 60  # how long the workflow waits if ``settle_run`` itself fails
NOT_STARTED_WAIT_SECONDS: Final = 300  # the workflow parks after a call nobody claimed
SETTLEMENT_MISSING_AFTER_SECONDS: Final = 900  # after the end time: a finding of the monitor

MAX_CALLS_PER_AGENT_PROCESS: Final = 4  # at the same time
