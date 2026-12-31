"""May this agent use this tool now? (S04_PLANNER_DESIGN.md §7.3)

``decide`` is pure: the release and the facts in, allow or deny with one reason out. Every fact comes from the database or
the release, and a fact that is missing or has the wrong type means deny. The rights stored in the run row are a record,
not a fact: the right is calculated again from its four sources each time.
"""

from __future__ import annotations

import hashlib
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Final

from revenueos_contracts import (
    PLAN_PHASE,
    TOOL_ARGUMENTS,
    PlanTaskV1,
    PlanV1,
    PolicyDecision,
    PolicyReasonCode,
    TaskPhase,
    ToolName,
    jcs_canonicalize,
    parse_phase,
)

from .release import ALWAYS_DENIED, AgentRelease, Release, ToolRelease

__all__ = ["ROLE_RIGHTS", "UNCOUNTED_REASONS", "Decision", "Facts", "RunFacts", "decide", "decide_plan", "run_rights"]

_R = PolicyReasonCode

# CAPABILITY_POLICY.md §4, the two rights that a tool of S04 can need. An ``agent`` is no person (D-47).
_READ: Final = frozenset({"goal.read", "evidence.read"})
ROLE_RIGHTS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "business_owner": _READ,
        "enterprise_supervisor": _READ,
        "security_compliance": _READ,
        "platform_sre": frozenset(),
        "agent": frozenset(),
    }
)
# The two roles that can make a goal. One from before S04 has no stored roles, and gets what both of them share.
_CREATING_ROLES: Final = ("business_owner", "enterprise_supervisor")

# The situation changed, not the answer: the step runs again, and this is no failed attempt of the model (§7.1, §7.2).
UNCOUNTED_REASONS: Final = frozenset({_R.RUN_NOT_VALID, _R.RELEASE_CHANGED, _R.GOAL_NOT_ACTIVE})


@dataclass(frozen=True, slots=True)
class RunFacts:
    """The run row, which is the grant."""

    phase: str
    agent: str
    agent_version: str
    model_id: str
    prompt_revision: str
    release_hash: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class Facts:
    run: RunFacts | None
    db_now: datetime | None
    effect_allowed: bool  # ``False`` for every refusal of ``lock_goal_for_effect``, whatever its reason is
    goal_status: str
    seconds_left: int
    requested_roles: Collection[str] | None  # ``None``: a goal from before S04
    plan: PlanV1 | None  # the plan in force; for ``decide_plan`` the proposed one
    tool: object = None  # as the model wrote it
    arguments: object = None


@dataclass(frozen=True, slots=True)
class Decision:
    decision: PolicyDecision
    reason: PolicyReasonCode | None = None
    tool: str | None = None  # only the name of a released tool, never a text of a model
    tier: str | None = None
    arguments_hash: str | None = None


def decide(release: Release, facts: Facts) -> Decision:
    """About one tool call of a specialist. The first check that fails gives the reason."""
    tool = release.tools.get(facts.tool) if type(facts.tool) is str else None
    digest = _arguments_hash(facts.arguments)

    def deny(reason: PolicyReasonCode) -> Decision:
        return _deny(reason, tool, digest)

    # 1. The run, and the task that it belongs to
    agent = _agent_of(release, facts)
    if isinstance(agent, PolicyReasonCode):
        return deny(agent)
    phase = _phase(facts.run)
    task = _task(facts.plan, phase)
    if phase is None or task is None or task.agent != agent.name:
        return deny(_R.RUN_NOT_VALID)
    # 2. to 4.
    if not _goal_is_active(facts, "running"):
        return deny(_R.GOAL_NOT_ACTIVE)
    if tool is None:
        return deny(_R.UNKNOWN_TOOL)
    if tool.tier != "R0":
        return deny(_R.TIER_NOT_ALLOWED)
    # 5. The last call of a task must be ``finish`` (§8).
    if phase.call_no >= task.max_calls or not _permitted(release, agent, task, tool, facts.requested_roles):
        return deny(_R.NOT_PERMITTED)
    # 6.
    if digest is None or not _arguments_fit(tool.name, facts.arguments):
        return deny(_R.BAD_ARGUMENTS)
    return Decision(PolicyDecision.ALLOW, None, tool.name, tool.tier, digest)


def decide_plan(release: Release, facts: Facts) -> Decision:
    """About a plan of the Director: may each task use each of its tools? One no refuses the whole plan.

    An allow names no tool, because it permits none: the gateway decides again about each call. So the end time of the run
    does not matter here, and a plan can still be used after a long pause (§7.2).
    """
    agent = _agent_of(release, facts, ended_is_fine=True)
    if isinstance(agent, PolicyReasonCode):
        return _deny(agent)
    if facts.run is None or facts.run.phase != PLAN_PHASE or facts.plan is None:
        return _deny(_R.RUN_NOT_VALID)
    if not _goal_is_active(facts, "planning"):
        return _deny(_R.GOAL_NOT_ACTIVE)
    for task in facts.plan.tasks:
        specialist = release.agents.get(task.agent)
        for name in task.tools:
            tool = release.tools.get(name)
            if tool is None:
                return _deny(_R.UNKNOWN_TOOL)
            if tool.tier != "R0":
                return _deny(_R.TIER_NOT_ALLOWED, tool)
            if specialist is None or not _permitted(release, specialist, task, tool, facts.requested_roles):
                return _deny(_R.NOT_PERMITTED, tool)
    return Decision(PolicyDecision.ALLOW)


def run_rights(
    release: Release, agent: str, tools: Collection[str], requested_roles: Collection[str] | None
) -> tuple[str, ...]:
    """What ``reserve_run`` writes into ``agent_runs.rights``, sorted: the intersection at that moment. Only a record.

    ``tools`` are those of the task. The Director has no tool, so for it the other three sources count.
    """
    released = release.agents.get(agent)
    if released is None:
        return ()
    rights = (released.rights & release.policy_rights & _rights_of(requested_roles)) - ALWAYS_DENIED
    if released.tools:
        rights &= {release.tools[tool].right for tool in released.tools.intersection(tools)}
    return tuple(sorted(rights))


# ---- the checks ----------------------------------------------------------------------------------------------------


def _deny(reason: PolicyReasonCode, tool: ToolRelease | None = None, digest: str | None = None) -> Decision:
    return Decision(PolicyDecision.DENY, reason, tool.name if tool else None, tool.tier if tool else None, digest)


def _agent_of(release: Release, facts: Facts, *, ended_is_fine: bool = False) -> AgentRelease | PolicyReasonCode:
    """The released agent of the run, if the run is still good on database time and belongs to this release."""
    run = facts.run
    if run is None or not (ended_is_fine or _is_before(facts.db_now, run.expires_at)):
        return _R.RUN_NOT_VALID
    if run.release_hash != release.sha256:
        return _R.RELEASE_CHANGED
    agent = release.agents.get(run.agent)
    if agent is None:
        return _R.RUN_NOT_VALID
    if (run.agent_version, run.model_id, run.prompt_revision) != (agent.version, agent.model_id, agent.prompt_revision):
        return _R.RUN_NOT_VALID
    return agent


def _is_before(now: datetime | None, end: datetime | None) -> bool:
    return now is not None and end is not None and now.tzinfo is not None and end.tzinfo is not None and now < end


def _phase(run: RunFacts | None) -> TaskPhase | None:
    try:
        return None if run is None else parse_phase(run.phase)
    except (TypeError, ValueError):
        return None


def _task(plan: PlanV1 | None, phase: TaskPhase | None) -> PlanTaskV1 | None:
    if plan is None or phase is None:
        return None
    return next((task for task in plan.tasks if task.no == phase.task_no), None)


def _goal_is_active(facts: Facts, status: str) -> bool:
    return (
        facts.effect_allowed is True
        and facts.goal_status == status
        and type(facts.seconds_left) is int
        and facts.seconds_left > 0
    )


def _permitted(
    release: Release, agent: AgentRelease, task: PlanTaskV1, tool: ToolRelease, requested_roles: Collection[str] | None
) -> bool:
    """The tool is in both lists, and its right in all four sources."""
    return (
        tool.name in agent.tools
        and tool.name in task.tools
        and tool.right in agent.rights
        and tool.right in release.policy_rights
        and tool.right in _rights_of(requested_roles)
        and tool.right not in ALWAYS_DENIED
    )


def _rights_of(requested_roles: Collection[str] | None) -> frozenset[str]:
    """Of the person who made the goal. An unknown role gives nothing, and ``agent`` takes everything away (D-47)."""
    if requested_roles is None:
        return ROLE_RIGHTS[_CREATING_ROLES[0]] & ROLE_RIGHTS[_CREATING_ROLES[1]]
    if isinstance(requested_roles, str) or "agent" in requested_roles:
        return frozenset()
    return frozenset().union(*(ROLE_RIGHTS.get(role, frozenset()) for role in requested_roles))


def _arguments_fit(tool: str, arguments: object) -> bool:
    try:
        TOOL_ARGUMENTS[ToolName(tool)].model_validate(arguments)
    except ValueError:  # a ValidationError is one
        return False
    return True


def _arguments_hash(arguments: object) -> str | None:
    """SHA-256 of the canonical JSON; ``None`` if it is not an object of JSON values."""
    if not isinstance(arguments, dict):
        return None
    try:
        return hashlib.sha256(jcs_canonicalize(arguments)).hexdigest()
    except (TypeError, ValueError):
        return None
