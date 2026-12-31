"""Revenue OS policy: the reviewed release, the decision about a tool, and the tool gateway (S04_PLANNER_DESIGN.md §7).

A process calls ``load_release()`` when it starts, and does not start if that raises. ``Gateway(release)`` is the only way
to a tool. It works inside the caller's transaction, finds everything in the database and never changes a goal.
"""

from .decision import ROLE_RIGHTS, UNCOUNTED_REASONS, Decision, Facts, RunFacts, decide, decide_plan, run_rights
from .gateway import Gateway, GatewayAnswer
from .release import (
    AGENT_RIGHTS,
    ALWAYS_DENIED,
    RELEASE_SHA256,
    AgentRelease,
    Release,
    ReleaseError,
    ToolRelease,
    load_release,
)
from .tools import ToolFailed

__all__ = [
    "AGENT_RIGHTS",
    "ALWAYS_DENIED",
    "RELEASE_SHA256",
    "ROLE_RIGHTS",
    "UNCOUNTED_REASONS",
    "AgentRelease",
    "Decision",
    "Facts",
    "Gateway",
    "GatewayAnswer",
    "Release",
    "ReleaseError",
    "RunFacts",
    "ToolFailed",
    "ToolRelease",
    "decide",
    "decide_plan",
    "load_release",
    "run_rights",
]
