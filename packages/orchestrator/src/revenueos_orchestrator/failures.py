"""No error text may reach the Temporal history: any local process can read it, and histories are published as test files
(docs/architecture/S03_WORKFLOW_DESIGN.md section 6; SR-120, S03-SEC-47).

Two parts, and a process needs both:

* ``FixedErrorInterceptor`` (activity worker) replaces every error of an activity by a fixed code and the name of its type,
  before the SDK writes it to its log or to the history.
* ``DATA_CONVERTER`` (every client) writes failures without stack trace, cause, details and foreign text. The SDK adds the
  stack trace, with the paths of this computer, after the interceptor. Errors in a workflow task, and in reading the input
  of an activity, do not pass the interceptor at all.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Final

from temporalio.api.failure.v1 import Failure
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.converter import DataConverter, DefaultFailureConverter, PayloadConverter
from temporalio.exceptions import ApplicationError, CancelledError
from temporalio.worker import ActivityInboundInterceptor, ExecuteActivityInput, Interceptor

from revenueos_contracts import NOT_THIS_GOAL

__all__ = ["ACTIVITY_FAILED", "DATA_CONVERTER", "HIDDEN", "INVALID_INPUT", "FixedErrorInterceptor", "FixedFailureConverter"]

ACTIVITY_FAILED: Final = "activity_failed"
INVALID_INPUT: Final = "invalid_input"
HIDDEN: Final = "error_text_removed"
_FIXED_CODES: Final = frozenset({ACTIVITY_FAILED, INVALID_INPUT, NOT_THIS_GOAL})
_SDK_INVALID_INPUT: Final = "Failed decoding arguments"  # the SDK's own text for an input that does not fit the types


class FixedFailureConverter(DefaultFailureConverter):
    def to_failure(self, exception: BaseException, payload_converter: PayloadConverter, failure: Failure) -> None:
        super().to_failure(exception, payload_converter, failure)
        for field in ("cause", "stack_trace", "encoded_attributes"):
            failure.ClearField(field)
        if failure.HasField("canceled_failure_info"):
            failure.canceled_failure_info.ClearField("details")
        if failure.HasField("timeout_failure_info"):
            failure.timeout_failure_info.ClearField("last_heartbeat_details")
        if failure.HasField("application_failure_info"):
            info = failure.application_failure_info
            info.ClearField("details")
            if failure.message == _SDK_INVALID_INPUT:  # trying again cannot help
                failure.message = info.type = INVALID_INPUT
                info.non_retryable = True
        if failure.message not in _FIXED_CODES:
            failure.message = HIDDEN


DATA_CONVERTER: Final[DataConverter] = replace(pydantic_data_converter, failure_converter_class=FixedFailureConverter)


def _fixed(error: Exception) -> ApplicationError:
    if isinstance(error, ApplicationError):  # from our own code, which may forbid another try
        code = NOT_THIS_GOAL if error.type == NOT_THIS_GOAL else ACTIVITY_FAILED
        return ApplicationError(code, type=code, non_retryable=error.non_retryable)
    return ApplicationError(ACTIVITY_FAILED, type=type(error).__name__)


class _FixedErrors(ActivityInboundInterceptor):
    async def execute_activity(self, input: ExecuteActivityInput) -> Any:
        try:
            return await self.next.execute_activity(input)
        except CancelledError:  # the worker stops; the SDK has its own fixed text for it
            raise
        except Exception as error:
            fixed = _fixed(error)
        raise fixed from None  # outside the handler, so that the first error is not even its context


class FixedErrorInterceptor(Interceptor):
    def intercept_activity(self, next: ActivityInboundInterceptor) -> ActivityInboundInterceptor:
        return _FixedErrors(next)
