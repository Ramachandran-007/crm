"""What may be written about an error (SR-120), without a server."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from temporalio.api.failure.v1 import Failure
from temporalio.exceptions import ActivityError, ApplicationError, CancelledError, RetryState, TerminatedError, TimeoutError
from temporalio.worker import ActivityInboundInterceptor

from revenueos_orchestrator.failures import DATA_CONVERTER, FixedErrorInterceptor
from revenueos_orchestrator.timers import GoalTimers, current_timers, set_timers

M = "marker-4711"


def raised(error: BaseException, cause: BaseException | None = None) -> BaseException:
    """With a traceback, a cause and a context."""
    try:
        try:
            raise KeyError(M)
        except KeyError:
            raise error from cause
    except BaseException as e:
        return e


ERRORS = {
    "plain": ValueError(M),
    "application": ApplicationError(M, M, type="ValueError"),
    "cancelled": CancelledError(M, M),
    "timeout": TimeoutError(M, type=None, last_heartbeat_details=[M]),
    "terminated": TerminatedError(M),
    "activity": ActivityError(M, scheduled_event_id=1, started_event_id=2, identity="revenueos-activity-worker",
                              activity_type="read_goal", activity_id="1", retry_state=RetryState.TIMEOUT),
}  # fmt: skip


@pytest.mark.parametrize("cause", (None, RuntimeError(M)), ids=("context", "cause"))
@pytest.mark.parametrize("name", ERRORS)
def test_a_failure_says_nothing_of_its_own(name: str, cause: BaseException | None) -> None:
    failure = Failure()
    DATA_CONVERTER.failure_converter.to_failure(raised(ERRORS[name], cause), DATA_CONVERTER.payload_converter, failure)
    assert failure.message == "error_text_removed"
    assert not failure.stack_trace and not failure.HasField("cause")
    assert M.encode() not in failure.SerializeToString()
    if name in ("plain", "application"):
        assert failure.application_failure_info.type == "ValueError"


@pytest.mark.parametrize(
    "error, message, kind, final",
    [
        (raised(ValueError(M), RuntimeError(M)), "activity_failed", "ValueError", False),
        (ApplicationError(M, M, type=M, non_retryable=True), "activity_failed", "activity_failed", True),
        (ApplicationError(M, type="not_this_goal", non_retryable=True), "not_this_goal", "not_this_goal", True),
    ],
)
def test_the_interceptor_replaces_the_error(error: Exception, message: str, kind: str, final: bool) -> None:
    class Fails(ActivityInboundInterceptor):
        def __init__(self) -> None:
            pass

        async def execute_activity(self, input: Any) -> Any:
            raise error

    with pytest.raises(ApplicationError) as e:
        asyncio.run(FixedErrorInterceptor().intercept_activity(Fails()).execute_activity(None))  # type: ignore[arg-type]
    fixed = e.value
    assert (fixed.message, fixed.type, fixed.non_retryable, list(fixed.details)) == (message, kind, final, [])
    assert fixed.__cause__ is None and fixed.__context__ is None


def test_timers_are_positive_and_have_the_values_of_the_design() -> None:
    for wrong in ({"read_interval_ms": 0}, {"park_ms": -1}):
        with pytest.raises(ValueError, match="at least 1 ms"):
            GoalTimers(**wrong)
    assert (current_timers().read_interval.total_seconds(), current_timers().park.total_seconds()) == (3600, 300)
    set_timers(GoalTimers(read_interval_ms=5))
    assert current_timers().read_interval_ms == 5
