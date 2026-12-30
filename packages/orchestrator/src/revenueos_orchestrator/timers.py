"""How long the goal workflow waits. The worker process sets it once, before it starts its worker.

The sandbox gives workflow code no environment, and the input of the workflow has no field for it. So the workflow passes
this one module through the sandbox and reads the values here. They only set how long a timer runs: the workflow acts on
the timer that fired, so a history replays with any values.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

__all__ = ["GoalTimers", "current_timers", "set_timers"]


@dataclass(frozen=True)
class GoalTimers:
    read_interval_ms: int = 3_600_000  # the workflow reads the goal at least this often
    park_ms: int = 300_000  # after the last attempt of an activity, or a model call that nobody began

    def __post_init__(self) -> None:
        if self.read_interval_ms < 1 or self.park_ms < 1:
            raise ValueError("a timer of the goal workflow must be at least 1 ms")

    @property
    def read_interval(self) -> timedelta:
        return timedelta(milliseconds=self.read_interval_ms)

    @property
    def park(self) -> timedelta:
        return timedelta(milliseconds=self.park_ms)


_timers = GoalTimers()


def set_timers(timers: GoalTimers) -> None:
    global _timers
    _timers = timers


def current_timers() -> GoalTimers:
    return _timers
