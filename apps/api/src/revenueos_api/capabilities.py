"""Capability matrix (docs/security/CAPABILITY_POLICY.md §4; S02_COMMAND_CONTRACT.md §3). Server-derived only.

Capabilities are the union over the principal's KNOWN roles. Unknown role names grant nothing
(``["superadmin"]`` -> 403). Client-supplied capabilities are never read (the body rejects them
as unknown fields). Two rules come before the union, so adding a role to a token never bypasses
a ruling:

1. ``agent`` together with a human role is not a principal at all (D-47): ``tokens`` refuses the
   token with ``mixes_agent_and_human``, on every route. Every role below must therefore be in
   exactly one of ``HUMAN_ROLES`` and ``AGENT_ROLES``; ``role_classification_problems`` names the
   ones that are not, and a test fails on them (NEG-67).
2. A token that holds a role in ``STEP_UP_ROLES`` may not resume, whatever else it holds (D-35).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from types import MappingProxyType
from typing import Final

from revenueos_contracts import CommandRefusalReason

__all__ = [
    "AGENT_ROLES",
    "GOAL_COMMAND",
    "GOAL_COMMAND_RESUME",
    "GOAL_CREATE",
    "GOAL_EVENTS_READ",
    "GOAL_READ",
    "HUMAN_ROLES",
    "ROLE_CAPABILITIES",
    "STEP_UP_ROLES",
    "command_route_refusal",
    "has_capability",
    "is_agent",
    "known_roles",
    "mixes_agent_and_human",
    "resume_refusal",
    "role_classification_problems",
]

GOAL_CREATE: Final = "goal.create"
GOAL_READ: Final = "goal.read"
GOAL_EVENTS_READ: Final = "goal.events.read"
GOAL_COMMAND: Final = "goal.command"  # may send at least one command: pause and cancel
GOAL_COMMAND_RESUME: Final = "goal.command.resume"  # the policy's separate "resume" row

ROLE_CAPABILITIES: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "business_owner": frozenset({GOAL_CREATE, GOAL_READ, GOAL_EVENTS_READ, GOAL_COMMAND, GOAL_COMMAND_RESUME}),
        "enterprise_supervisor": frozenset({GOAL_CREATE, GOAL_READ, GOAL_EVENTS_READ, GOAL_COMMAND}),
        "security_compliance": frozenset({GOAL_READ, GOAL_EVENTS_READ, GOAL_COMMAND}),  # safety stop only
        "platform_sre": frozenset(),  # admin plane only; never tenant data (§4.1)
        "agent": frozenset(),  # no agent runtime; an agent sends no command
    }
)

# D-47: an agent is a separate service identity and never acts as a person.
AGENT_ROLES: Final = frozenset({"agent"})
HUMAN_ROLES: Final = frozenset({"business_owner", "enterprise_supervisor", "security_compliance", "platform_sre"})
# D-35: resume by these roles needs a step-up that does not exist before S09.
STEP_UP_ROLES: Final = frozenset({"enterprise_supervisor"})


def role_classification_problems(roles: Collection[str]) -> list[str]:
    """Role names that are not in exactly one of ``HUMAN_ROLES`` and ``AGENT_ROLES``."""
    return sorted(role for role in roles if (role in HUMAN_ROLES) == (role in AGENT_ROLES))


def known_roles(roles: frozenset[str]) -> tuple[str, ...]:
    """The known role names of a token, sorted. Unknown names are dropped (audit record, §6.2)."""
    return tuple(sorted(roles & ROLE_CAPABILITIES.keys()))


def mixes_agent_and_human(roles: frozenset[str]) -> bool:
    """D-47. Names are compared exactly; an unknown name (``Agent``, ``superadmin``) is neither."""
    return not roles.isdisjoint(AGENT_ROLES) and not roles.isdisjoint(HUMAN_ROLES)


def is_agent(roles: frozenset[str]) -> bool:
    """The only known role is an agent role."""
    known = known_roles(roles)
    return bool(known) and AGENT_ROLES.issuperset(known)


def has_capability(roles: frozenset[str], capability: str) -> bool:
    return any(capability in ROLE_CAPABILITIES.get(role, frozenset()) for role in roles)


def command_route_refusal(roles: frozenset[str]) -> CommandRefusalReason | None:
    """Step 4 of the command route: may this principal send any command at all?"""
    if is_agent(roles):
        return CommandRefusalReason.AGENT_NOT_PERMITTED
    if not has_capability(roles, GOAL_COMMAND):
        return CommandRefusalReason.CAPABILITY_MISSING
    return None


def resume_refusal(roles: frozenset[str]) -> CommandRefusalReason | None:
    """Step 6a (D-43): may this principal send ``resume``? The step-up rule comes before the union."""
    if not roles.isdisjoint(STEP_UP_ROLES):
        return CommandRefusalReason.STEP_UP_UNAVAILABLE
    if not has_capability(roles, GOAL_COMMAND_RESUME):
        return CommandRefusalReason.COMMAND_NOT_PERMITTED
    return None
