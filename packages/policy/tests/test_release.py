"""The reviewed release file (S04 design §7.1; row S04-SEC-14 is QA's). The negative cases come first."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from revenueos_contracts import AGENT_TOOLS, DIRECTOR_AGENT, MAX_INSTRUCTIONS_BYTES, MODEL_CALL_LIMIT_SECONDS, TOOL_ARGUMENTS

import revenueos_policy
from revenueos_policy import RELEASE_SHA256, ReleaseError, load_release
from revenueos_policy.release import read_release

FILE = Path(revenueos_policy.__file__).with_name("release.json")
PROMPTS = Path(__file__).resolve().parents[2] / "agents" / "src" / "revenueos_agents" / "prompts"
Change = Callable[[dict[str, Any]], Any]


def _read(raw: bytes) -> object:
    """With the right hash for these bytes, so that only the content decides."""
    return read_release(raw, hashlib.sha256(raw).hexdigest())


def _changed(change: Change) -> bytes:
    value = json.loads(FILE.read_bytes())
    change(value)
    return json.dumps(value).encode()


@pytest.mark.parametrize("change", [
    lambda raw: raw.replace(b"Gives", b"Sends", 1), lambda raw: raw + b"\n", lambda raw: raw.replace(b" ", b"", 1), lambda _raw: b"",
], ids=["description", "one byte more", "one space less", "empty"])
def test_any_other_byte_is_refused(change: Callable[[bytes], bytes]) -> None:
    raw = change(FILE.read_bytes())
    assert raw != FILE.read_bytes()
    with pytest.raises(ReleaseError, match="hash"):
        read_release(raw, RELEASE_SHA256)


def _tool(name: str, **over: Any) -> Change:
    return lambda v: v["tools"][name].update(over)


def _agent(name: str, **over: Any) -> Change:
    return lambda v: v["agents"][name].update(over)


SCHEMA = {"type": "object", "properties": {"limit": {"type": "integer"}, "url": {"type": "string"}}}
BAD: dict[str, Change] = {
    "tier above R0": _tool("read_goal_summary", tier="R1"),
    "no tier": lambda v: v["tools"]["read_goal_summary"].pop("tier"),
    "a tool that sends": lambda v: v["tools"].update(send_email=dict(v["tools"]["read_goal_summary"])),
    "one tool less": lambda v: v["tools"].pop("read_goal_summary"),
    "a tool with another right": _tool("read_goal_summary", right="audit.export"),
    "a schema with an address": _tool("read_synthetic_accounts", arguments=SCHEMA),
    "an open schema": lambda v: v["tools"]["read_synthetic_accounts"]["arguments"].pop("additionalProperties"),
    "a field nobody knows": _tool("read_goal_summary", server="https://mcp.example.com"),
    "an unknown field at the top": lambda v: v.update(mcp=[]),
    "another data file": _tool("read_synthetic_accounts", data_sha256="0" * 64),
    "no data hash": _tool("read_synthetic_accounts", data_sha256=None),
    "an agent that approves": _agent("research", rights=["approval.decide"]),
    "an agent that sends": _agent("research", rights=["evidence.read", "goal.read", "outbound.send"]),
    "a director that reads evidence": _agent("revenue_director", rights=["evidence.read", "goal.read"]),
    "a director with a tool": _agent("revenue_director", tools=["read_goal_summary"]),
    "an agent with one tool more": _agent("qualification", tools=["read_goal_summary", "read_synthetic_accounts"]),
    "an agent with one tool less": _agent("research", tools=["read_goal_summary"]),
    "a tool without its right": _agent("research", rights=["goal.read"]),
    "a right without a tool": _agent("qualification", rights=["evidence.read", "goal.read"]),
    "a new agent": lambda v: v["agents"].update(engagement=dict(v["agents"]["research"])),
    "an agent less": lambda v: v["agents"].pop("qualification"),
    "a longer call": _agent("research", timeout_seconds=600),
    "a prompt without a hash": _agent("research", prompt_sha256=""),
    "a version with a space": _agent("research", version="research 0.1.0"),
    "the version of another agent": _agent("research", version="qualification@0.1.0"),
    "a policy that sends": lambda v: v.update(policy_rights=["evidence.read", "goal.read", "outbound.send"]),
    "rights twice": lambda v: v.update(policy_rights=["evidence.read", "goal.read", "goal.read"]),
    "rights as text": lambda v: v.update(policy_rights="goal.read"),
    "a description that is no text": _tool("read_goal_summary", description=1),
}


@pytest.mark.parametrize("name", list(BAD))
def test_a_release_with_too_much_or_too_little_is_refused(name: str) -> None:
    """Also with a matching hash: a new constant alone does not make a wrong release right."""
    with pytest.raises(ReleaseError):
        _read(_changed(BAD[name]))


@pytest.mark.parametrize("raw", [b"{}", b"[]", b"null", b"\xff", b'{"release": 1, "release": 2}'], ids=repr)
def test_not_a_release(raw: bytes) -> None:
    with pytest.raises(ReleaseError):
        _read(raw)


def test_an_error_repeats_no_content() -> None:
    with pytest.raises(ReleaseError) as e:
        _read(_changed(_tool("read_goal_summary", tier="PLANTED")))
    assert "PLANTED" not in str(e.value)


@pytest.mark.parametrize("change", [
    lambda h: h.update(research="0" * 64), lambda h: h.pop("research"), lambda h: h.update(other="0" * 64), lambda h: h.clear(),
], ids=["changed", "missing", "one more", "none"])
def test_prompts_that_are_not_the_released_ones(change: Callable[[dict[str, str]], Any]) -> None:
    release = load_release()
    hashes = {name: agent.prompt_sha256 for name, agent in release.agents.items()}
    release.check_prompts(hashes)
    change(hashes)
    with pytest.raises(ReleaseError, match="prompt"):
        release.check_prompts(hashes)


def test_the_file_is_read_again_from_unchanged_content() -> None:
    assert _read(_changed(lambda _v: None)) != load_release()  # another hash
    assert read_release(FILE.read_bytes(), RELEASE_SHA256) == load_release()


def test_the_release_says_the_same_as_the_contract() -> None:
    release = load_release()
    assert release.sha256 == RELEASE_SHA256 == hashlib.sha256(FILE.read_bytes()).hexdigest()
    specialists = {name: set(agent.tools) for name, agent in release.agents.items() if name != DIRECTOR_AGENT}
    assert specialists == {str(agent): {str(t) for t in tools} for agent, tools in AGENT_TOOLS.items()}
    assert set(release.agents) == {DIRECTOR_AGENT, *map(str, AGENT_TOOLS)}
    written = json.loads(FILE.read_bytes())["tools"]
    assert {name: written[name]["arguments"] for name in written} == {
        str(tool): arguments.model_json_schema() for tool, arguments in TOOL_ARGUMENTS.items()}
    assert {name: (tool.tier, tool.right) for name, tool in release.tools.items()} == {
        "read_goal_summary": ("R0", "goal.read"), "read_synthetic_accounts": ("R0", "evidence.read")}
    assert {agent.timeout_seconds for agent in release.agents.values()} == {MODEL_CALL_LIMIT_SECONDS}


def test_nothing_can_be_registered_while_it_runs() -> None:
    release = load_release()
    with pytest.raises(TypeError):
        release.tools["send_email"] = release.tools["read_goal_summary"]  # type: ignore[index]
    with pytest.raises(AttributeError):
        release.policy_rights = frozenset()  # type: ignore[misc]


def test_the_prompt_files_are_the_released_ones() -> None:
    if not PROMPTS.is_dir():
        pytest.skip("BLOCKED: packages/agents (A6) has no prompt files yet")
    files = {p.stem: p.read_bytes() for p in PROMPTS.glob("*.md")}
    assert all(0 < len(raw) <= MAX_INSTRUCTIONS_BYTES for raw in files.values())
    load_release().check_prompts({name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()})
