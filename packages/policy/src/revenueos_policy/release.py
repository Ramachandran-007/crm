"""The reviewed release: which tools and agents exist, and what each may do (S04_PLANNER_DESIGN.md §7.1).

``release.json`` is the only list. Its SHA-256 is ``RELEASE_SHA256`` here and a second constant in ``tests/ci``. A process
that uses the release calls ``load_release`` when it starts and does not start if it raises. Nothing can be registered
while it runs, and there is no MCP server.

The hash proves that the file is the reviewed one. The checks below prove that a reviewed file cannot go beyond the fixed
limits: only the tools and agents of the contract, only tier R0, and no right that ``AGENT_RIGHTS`` does not list.
A description never grants anything: no code reads it.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields
from importlib.resources import files
from types import MappingProxyType
from typing import Any, Final

from revenueos_contracts import (
    AGENT_TOOLS,
    DIRECTOR_AGENT,
    MODEL_CALL_LIMIT_SECONDS,
    TOOL_ARGUMENTS,
    CanonicalJsonError,
    ToolName,
    parse_json_strict,
)

__all__ = [
    "AGENT_RIGHTS",
    "ALWAYS_DENIED",
    "RELEASE_SHA256",
    "AgentRelease",
    "Release",
    "ReleaseError",
    "ToolRelease",
    "load_release",
]

RELEASE_SHA256: Final = "1468fe1d86fcbf178f372058d9b1c8d6c6e0f5f42bf02343a56a7dc463dd1e13"

# CAPABILITY_POLICY.md §7, last line, and what only a person or the gateway itself does. No source can give one to an agent.
ALWAYS_DENIED: Final = frozenset(
    {
        "approval.decide", "audit.export", "breakglass.access", "budget.change", "goal.command", "goal.create",
        "integration.connect", "killswitch.global", "killswitch.tenant", "membership.manage", "model.release",
        "outbound.campaign.authorize", "outbound.send", "policy.change", "policy.global_change", "privacy.request.fulfill",
        "tenant.provision", "tenant.suspend",
    }
)  # fmt: skip

# The most that a release may give: CAPABILITY_POLICY.md §7. ``goal.read`` of the two specialists goes beyond that table: it
# is the ruling in S04_SECURITY_REVIEW.md §6.5, and holds only for the goal of their own run. The gateway finds that goal in
# the database, and no tool takes an ID.
AGENT_RIGHTS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        DIRECTOR_AGENT: frozenset({"goal.read"}),
        "research": frozenset({"goal.read", "evidence.read"}),
        "qualification": frozenset({"goal.read", "evidence.read"}),
    }
)
_TOOL_RIGHTS: Final = {"read_goal_summary": "goal.read", "read_synthetic_accounts": "evidence.read"}
# What a tool gives reaches a model, so a file that a tool reads is pinned as well.
_DATA_FILES: Final = {"read_synthetic_accounts": "synthetic_accounts.json"}

_VERSION = re.compile(r"[a-z][a-z0-9_-]{0,63}@(0|[1-9][0-9]{0,5})(\.(0|[1-9][0-9]{0,5})){2}")
_SHA256 = re.compile(r"[0-9a-f]{64}")


class ReleaseError(Exception):
    """The release cannot be used, and the process must not start. The text names a field, never a value."""


@dataclass(frozen=True, slots=True)
class ToolRelease:
    name: str
    description: str
    tier: str
    right: str


@dataclass(frozen=True, slots=True)
class AgentRelease:
    name: str
    version: str  # also the agent's principal in a decision record
    model_id: str
    prompt_revision: str
    prompt_sha256: str
    tools: frozenset[str]
    rights: frozenset[str]
    timeout_seconds: int


@dataclass(frozen=True, slots=True)
class Release:
    sha256: str
    version: str
    policy_version: str
    policy_rights: frozenset[str]
    tools: Mapping[str, ToolRelease]
    agents: Mapping[str, AgentRelease]

    def check_prompts(self, hashes: Mapping[str, str]) -> None:
        """``hashes``: agent -> SHA-256 of the prompt file that the process will really use."""
        if dict(hashes) != {name: agent.prompt_sha256 for name, agent in self.agents.items()}:
            raise ReleaseError("a prompt is not the released one")


def load_release() -> Release:
    """The release of this package, checked. Call it once, when the process starts."""
    return read_release(package_file("release.json"), RELEASE_SHA256)


def package_file(name: str) -> bytes:
    return files(__package__).joinpath(name).read_bytes()


def read_release(raw: bytes, sha256: str) -> Release:
    actual = hashlib.sha256(raw).hexdigest()
    if actual != sha256:
        raise ReleaseError("the hash of the release file is not the reviewed one")
    try:
        top = parse_json_strict(raw)
    except CanonicalJsonError:
        raise ReleaseError("the release file is not strict JSON") from None
    if not isinstance(top, dict):
        raise ReleaseError("the release file is not an object")
    _keys(top, {"release", "policy_version", "policy_rights", "tools", "agents"}, "release")
    release = Release(
        sha256=actual,
        version=_version(top["release"], "release"),
        policy_version=_version(top["policy_version"], "policy_version"),
        policy_rights=_names(top["policy_rights"], "policy_rights"),
        tools=_each(top["tools"], _tool, "tools"),
        agents=_each(top["agents"], _agent, "agents"),
    )
    _check_limits(release)
    return release


def _check_limits(release: Release) -> None:
    contract = {DIRECTOR_AGENT: frozenset[str](), **{str(agent): frozenset(map(str, t)) for agent, t in AGENT_TOOLS.items()}}
    if release.tools.keys() != set(map(str, TOOL_ARGUMENTS)):
        raise ReleaseError("tools: not exactly the tools of the contract")
    if release.agents.keys() != contract.keys():
        raise ReleaseError("agents: not exactly the agents of the contract")
    if not release.policy_rights <= frozenset().union(*AGENT_RIGHTS.values()) - ALWAYS_DENIED:
        raise ReleaseError("policy_rights: a right that no agent may have")
    for name, agent in release.agents.items():
        if agent.tools != contract[name]:
            raise ReleaseError("agents: the tools of an agent are not those of the contract")
        if not agent.rights <= AGENT_RIGHTS[name] - ALWAYS_DENIED:
            raise ReleaseError("agents: a right above the limit of this agent")
        # Least right: what its tools need. The Director has no tool, and needs the goal that it plans.
        if agent.rights != ({release.tools[tool].right for tool in agent.tools} or {"goal.read"}):
            raise ReleaseError("agents: not exactly the rights that an agent needs")


def _tool(name: str, value: dict[str, Any]) -> ToolRelease:
    _keys(value, {"description", "arguments", "tier", "right", "data_sha256"}, "tools")
    if name not in _TOOL_RIGHTS:
        raise ReleaseError("tools: not exactly the tools of the contract")
    if value["arguments"] != TOOL_ARGUMENTS[ToolName(name)].model_json_schema():
        raise ReleaseError("arguments: not the schema of the contract")
    if value["tier"] != "R0":
        raise ReleaseError("tier: S04 has no tool above R0")
    if value["right"] != _TOOL_RIGHTS[name]:
        raise ReleaseError("right: not the right of this tool")
    if type(value["description"]) is not str:
        raise ReleaseError("description: not a text")
    data = _DATA_FILES.get(name)
    if value["data_sha256"] != (hashlib.sha256(package_file(data)).hexdigest() if data else None):
        raise ReleaseError("data_sha256: not the hash of the file that the tool reads")
    return ToolRelease(name, value["description"], value["tier"], value["right"])


def _agent(name: str, value: dict[str, Any]) -> AgentRelease:
    _keys(value, {f.name for f in fields(AgentRelease)} - {"name"}, "agents")
    if type(value["prompt_sha256"]) is not str or not _SHA256.fullmatch(value["prompt_sha256"]):
        raise ReleaseError("prompt_sha256: not a hash")
    if type(value["timeout_seconds"]) is not int or value["timeout_seconds"] != MODEL_CALL_LIMIT_SECONDS:
        raise ReleaseError("timeout_seconds: not the limit of a call")
    if not _version(value["version"], "version").startswith(f"{name}@"):
        raise ReleaseError("version: not a version of this agent")
    return AgentRelease(
        name=name,
        version=value["version"],
        model_id=_version(value["model_id"], "model_id"),
        prompt_revision=_version(value["prompt_revision"], "prompt_revision"),
        prompt_sha256=value["prompt_sha256"],
        tools=_names(value["tools"], "tools"),
        rights=_names(value["rights"], "rights"),
        timeout_seconds=value["timeout_seconds"],
    )


def _each[T](value: object, read: Callable[[str, dict[str, Any]], T], name: str) -> Mapping[str, T]:
    if not isinstance(value, dict) or not all(isinstance(one, dict) for one in value.values()):
        raise ReleaseError(f"{name}: not an object of objects")
    return MappingProxyType({key: read(key, one) for key, one in value.items()})


def _keys(value: dict[str, Any], expected: set[str], name: str) -> None:
    if value.keys() != expected:
        raise ReleaseError(f"{name}: a field is missing or unknown")


def _version(value: object, name: str) -> str:
    if type(value) is not str or not _VERSION.fullmatch(value):
        raise ReleaseError(f"{name}: not a version")
    return value


def _names(value: object, name: str) -> frozenset[str]:
    if not isinstance(value, list) or not all(type(one) is str for one in value) or len(set(value)) != len(value):
        raise ReleaseError(f"{name}: not a list of different names")
    return frozenset(value)
