"""What a model may answer, and the readers that accept or refuse it (contract 0.6.0).

Design: ``docs/architecture/S04_PLANNER_DESIGN.md`` §3 and §8.

``read_plan_answer`` and ``read_step_answer`` are the only way from the bytes of a model to a
value. They never raise: every input gives an answer or an ``AnswerRefused`` with a fixed code,
which repeats nothing of the input. **No field can hold free text**, so nothing a model wrote can
later be read as an instruction or reach a log. What the server decides (tenant, budget, timeout,
risk tier, rights) is not a field: sending it refuses the whole answer.

An accepted answer is a proposal, not an authority. ``use_run`` reads the stored answer again,
together with ``check_plan_limits``, and the gateway decides about each tool.

Pure module: no clock, no database.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Any, Final, Literal

from pydantic import AfterValidator, Field, StrictInt, TypeAdapter, ValidationError

from ._base import ContractModel
from .agent_limits import (
    MAX_ANSWER_BYTES,
    MAX_ANSWER_DEPTH,
    MAX_PLAN_CHAIN,
    MAX_PLAN_TASKS,
    MAX_STEP_ANSWER_BYTES,
    MAX_TASK_CALLS,
    MODEL_CALL_LIMIT_SECONDS,
)
from .jcs import CanonicalJsonError, CanonicalJsonReason, check_json_depth, parse_json_strict
from .prices import MODEL_CALL_ESTIMATE_MINOR

__all__ = [
    "AGENT_TOOLS",
    "DIRECTOR_AGENT",
    "TOOL_ARGUMENTS",
    "AnswerRefusalCode",
    "AnswerRefused",
    "CannotPlanReason",
    "CannotPlanV1",
    "ClarificationQuestion",
    "EvidenceKind",
    "FinishResult",
    "FinishV1",
    "NeedsClarificationV1",
    "PlanAnswerV1",
    "PlanTaskV1",
    "PlanV1",
    "ReadGoalSummaryArgumentsV1",
    "ReadGoalSummaryRequestV1",
    "ReadSyntheticAccountsArgumentsV1",
    "ReadSyntheticAccountsRequestV1",
    "SpecialistAgent",
    "StepAnswerV1",
    "ToolName",
    "ToolRequestV1",
    "check_plan_limits",
    "plan_budget_minor",
    "plan_chain_seconds",
    "read_plan_answer",
    "read_step_answer",
]

# ---- closed lists ------------------------------------------------------------------------------

# The agent that plans. It is not a ``SpecialistAgent``, so no answer can start a planner.
DIRECTOR_AGENT: Final = "revenue_director"


class SpecialistAgent(StrEnum):
    RESEARCH = "research"
    QUALIFICATION = "qualification"


class ToolName(StrEnum):
    """The tools of S04. Both only read."""

    READ_GOAL_SUMMARY = "read_goal_summary"
    READ_SYNTHETIC_ACCOUNTS = "read_synthetic_accounts"


# Which tools a task of an agent may name. The release file must say the same (``packages/policy``).
AGENT_TOOLS: Mapping[SpecialistAgent, frozenset[ToolName]] = MappingProxyType(
    {
        SpecialistAgent.RESEARCH: frozenset({ToolName.READ_GOAL_SUMMARY, ToolName.READ_SYNTHETIC_ACCOUNTS}),
        SpecialistAgent.QUALIFICATION: frozenset({ToolName.READ_GOAL_SUMMARY}),
    }
)


class EvidenceKind(StrEnum):
    GOAL_SUMMARY = "goal_summary"
    SYNTHETIC_ACCOUNT = "synthetic_account"


class ClarificationQuestion(StrEnum):
    TARGET_MARKET_UNCLEAR = "target_market_unclear"
    SUCCESS_UNCLEAR = "success_unclear"
    DEADLINE_TOO_SHORT = "deadline_too_short"


class CannotPlanReason(StrEnum):
    OUTSIDE_SCOPE = "outside_scope"
    NO_SUITABLE_AGENT = "no_suitable_agent"


class FinishResult(StrEnum):
    DONE = "done"
    NOTHING_FOUND = "nothing_found"
    CANNOT_DO = "cannot_do"


def _each_once[T](values: tuple[T, ...]) -> tuple[T, ...]:
    if len(set(values)) != len(values):
        raise ValueError("must not contain a value twice")
    return values


# After the ``Field``: before it, the length would be missing in the JSON Schema.
_ONCE: Final = AfterValidator(_each_once)
_UNIQUE: Final = {"uniqueItems": True}

# ---- the plan (§3.1) ---------------------------------------------------------------------------

_TaskNo = Annotated[StrictInt, Field(ge=1, le=MAX_PLAN_TASKS)]


class PlanTaskV1(ContractModel):
    """One task. Owner, budget, timeout, tier and right are added by the server (§3.2)."""

    no: Annotated[_TaskNo, Field(description="Position in the list, from 1")]
    agent: SpecialistAgent
    depends_on: Annotated[
        tuple[_TaskNo, ...],
        Field(max_length=MAX_PLAN_TASKS, description="Smaller task numbers only", json_schema_extra=_UNIQUE),
        _ONCE,
    ]
    tools: Annotated[tuple[ToolName, ...], Field(max_length=3, json_schema_extra=_UNIQUE), _ONCE]
    max_calls: Annotated[StrictInt, Field(ge=1, le=MAX_TASK_CALLS)]
    evidence: Annotated[
        tuple[EvidenceKind, ...], Field(min_length=1, max_length=3, json_schema_extra=_UNIQUE), _ONCE
    ]


class PlanV1(ContractModel):
    kind: Literal["plan"]
    tasks: Annotated[tuple[PlanTaskV1, ...], Field(min_length=1, max_length=MAX_PLAN_TASKS)]


class NeedsClarificationV1(ContractModel):
    kind: Literal["needs_clarification"]
    questions: Annotated[
        tuple[ClarificationQuestion, ...], Field(min_length=1, max_length=3, json_schema_extra=_UNIQUE), _ONCE
    ]


class CannotPlanV1(ContractModel):
    kind: Literal["cannot_plan"]
    reason: CannotPlanReason


PlanAnswerV1 = PlanV1 | NeedsClarificationV1 | CannotPlanV1

# ---- the answer of a specialist (§7.1, §8) ------------------------------------------------------


class ReadGoalSummaryArgumentsV1(ContractModel):
    """None: the gateway finds the goal in the database."""


class ReadSyntheticAccountsArgumentsV1(ContractModel):
    limit: Annotated[StrictInt, Field(ge=1, le=20)]


class ReadGoalSummaryRequestV1(ContractModel):
    kind: Literal["tool_request"]
    tool: Literal[ToolName.READ_GOAL_SUMMARY]
    arguments: ReadGoalSummaryArgumentsV1


class ReadSyntheticAccountsRequestV1(ContractModel):
    kind: Literal["tool_request"]
    tool: Literal[ToolName.READ_SYNTHETIC_ACCOUNTS]
    arguments: ReadSyntheticAccountsArgumentsV1


class FinishV1(ContractModel):
    kind: Literal["finish"]
    result: FinishResult


ToolRequestV1 = ReadGoalSummaryRequestV1 | ReadSyntheticAccountsRequestV1
StepAnswerV1 = ToolRequestV1 | FinishV1

# The argument schema of each tool, for the gateway.
TOOL_ARGUMENTS: Mapping[
    ToolName, type[ReadGoalSummaryArgumentsV1] | type[ReadSyntheticAccountsArgumentsV1]
] = MappingProxyType(
    {
        ToolName.READ_GOAL_SUMMARY: ReadGoalSummaryArgumentsV1,
        ToolName.READ_SYNTHETIC_ACCOUNTS: ReadSyntheticAccountsArgumentsV1,
    }
)

# ---- refusals ------------------------------------------------------------------------------------


class AnswerRefusalCode(StrEnum):
    """Why an answer was refused, in the order of the checks (§3.3)."""

    TOO_LARGE = "too_large"
    TOO_DEEP = "too_deep"
    NOT_JSON = "not_json"
    DUPLICATE_KEY = "duplicate_key"
    NUMBER_FORM = "number_form"
    SCHEMA = "schema"
    TASK_NUMBERS = "task_numbers"
    DEPENDENCY_ORDER = "dependency_order"
    PLAN_TOO_DEEP = "plan_too_deep"
    TOOL_NOT_ALLOWED = "tool_not_allowed"
    BUDGET_EXCEEDS_GOAL = "budget_exceeds_goal"
    DEADLINE_TOO_SHORT = "deadline_too_short"


@dataclass(frozen=True, slots=True)
class AnswerRefused:
    """The answer is not usable. ``code`` may be logged and stored; the answer may not."""

    code: AnswerRefusalCode


_C = AnswerRefusalCode
_JSON_CODES: Final[Mapping[CanonicalJsonReason, AnswerRefusalCode]] = MappingProxyType(
    {
        CanonicalJsonReason.TOO_DEEP: _C.TOO_DEEP,
        CanonicalJsonReason.DUPLICATE_KEY: _C.DUPLICATE_KEY,
        CanonicalJsonReason.NON_FINITE_NUMBER: _C.NUMBER_FORM,
        CanonicalJsonReason.NON_INTEGER_NUMBER: _C.NUMBER_FORM,
        CanonicalJsonReason.NEGATIVE_ZERO: _C.NUMBER_FORM,
        CanonicalJsonReason.INTEGER_OUT_OF_RANGE: _C.NUMBER_FORM,
    }
)

# ---- readers -------------------------------------------------------------------------------------

_PLAN: TypeAdapter[PlanAnswerV1] = TypeAdapter(Annotated[PlanAnswerV1, Field(discriminator="kind")])
_STEP: TypeAdapter[StepAnswerV1] = TypeAdapter(
    Annotated[
        Annotated[ToolRequestV1, Field(discriminator="tool")] | FinishV1, Field(discriminator="kind")
    ]
)


def _read[A](raw: object, max_bytes: int, adapter: TypeAdapter[A]) -> A | AnswerRefusalCode:
    """Steps 1 to 5: size and nesting on the bytes, then strict JSON, then the schema."""
    if not isinstance(raw, bytes):
        return _C.NOT_JSON
    if len(raw) > max_bytes:
        return _C.TOO_LARGE
    try:
        check_json_depth(raw.decode("latin-1"), MAX_ANSWER_DEPTH)  # one character per byte: any bytes will do
        value: dict[str, Any] = parse_json_strict(raw)
    except CanonicalJsonError as error:
        return _JSON_CODES.get(error.reason, _C.NOT_JSON)
    try:
        return adapter.validate_python(value)
    except ValidationError:
        return _C.SCHEMA


def read_plan_answer(raw: bytes) -> PlanAnswerV1 | AnswerRefused:
    """Steps 1 to 8 of §3.3 for the answer of the Revenue Director. The first check that fails gives the code."""
    answer = _read(raw, MAX_ANSWER_BYTES, _PLAN)
    if isinstance(answer, AnswerRefusalCode):
        return AnswerRefused(answer)
    if isinstance(answer, PlanV1):
        code = _check_tasks(answer.tasks)
        if code is not None:
            return AnswerRefused(code)
    return answer


def read_step_answer(raw: bytes) -> StepAnswerV1 | AnswerRefused:
    """The same for the answer of a specialist. Whether its task may use the tool, the gateway decides."""
    answer = _read(raw, MAX_STEP_ANSWER_BYTES, _STEP)
    return AnswerRefused(answer) if isinstance(answer, AnswerRefusalCode) else answer


def _check_tasks(tasks: tuple[PlanTaskV1, ...]) -> AnswerRefusalCode | None:
    if [task.no for task in tasks] != list(range(1, len(tasks) + 1)):
        return _C.TASK_NUMBERS
    # A cycle needs a dependency on an equal or larger number, so this also excludes every cycle.
    if any(other >= task.no for task in tasks for other in task.depends_on):
        return _C.DEPENDENCY_ORDER
    if _longest_chain(tasks, {task.no: 1 for task in tasks}) > MAX_PLAN_CHAIN:
        return _C.PLAN_TOO_DEEP
    if any(not AGENT_TOOLS[task.agent].issuperset(task.tools) for task in tasks):
        return _C.TOOL_NOT_ALLOWED
    return None


def _longest_chain(tasks: tuple[PlanTaskV1, ...], weight: Mapping[int, int]) -> int:
    """The heaviest path through the tasks. They are in an order that has every dependency first."""
    until: dict[int, int] = {}
    for task in tasks:
        until[task.no] = weight[task.no] + max((until[other] for other in task.depends_on), default=0)
    return max(until.values())


# ---- what a plan costs (§3.2, steps 9 and 10) ------------------------------------------------------


def plan_budget_minor(plan: PlanV1) -> int:
    """The budget of all tasks: ``max_calls`` times the fixed estimate of a call."""
    return sum(task.max_calls for task in plan.tasks) * MODEL_CALL_ESTIMATE_MINOR


def plan_chain_seconds(plan: PlanV1) -> int:
    """The timeouts along the longest chain. A task has ``max_calls`` times the limit of a call."""
    return _longest_chain(plan.tasks, {task.no: task.max_calls * MODEL_CALL_LIMIT_SECONDS for task in plan.tasks})


def check_plan_limits(plan: PlanV1, *, remaining_minor: int, seconds_left: int) -> AnswerRefused | None:
    """Steps 9 and 10, for ``use_run``: ``None`` means that the plan fits.

    ``remaining_minor`` is the lowest of the three limits (``remaining_budget_minor``), and
    ``seconds_left`` the time to the deadline on database time, both read in the transaction that
    stores the plan. ``seconds_left`` is rounded up, so an equal number is too late.
    """
    if plan_budget_minor(plan) > remaining_minor:
        return AnswerRefused(_C.BUDGET_EXCEEDS_GOAL)
    if plan_chain_seconds(plan) >= seconds_left:
        return AnswerRefused(_C.DEADLINE_TOO_SHORT)
    return None
