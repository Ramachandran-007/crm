"""S04-SEC-08, -12, -14: the decision about a tool and the pinned release, as pure functions (QA-owned).

The rights below are typed from CAPABILITY_POLICY.md sections 4 and 7 and from the ruling in S04_SECURITY_REVIEW.md section 6.5, not taken from the
product, and every combination is compared. That the gateway really asks these functions, records the answer and holds the locks is the
subject of the rows with a database.
"""

from __future__ import annotations

import dataclasses
import hashlib
import itertools
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from revenueos_contracts import read_plan_answer
from revenueos_policy import Facts, ReleaseError, RunFacts, decide, decide_plan, load_release, run_rights
from revenueos_policy.release import package_file, read_release
from security import _s04_hostile as h

pytestmark = [pytest.mark.security]

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
NEEDS = {"read_goal_summary": "goal.read", "read_synthetic_accounts": "evidence.read"}
TOOLS_OF = {"research": {"read_goal_summary", "read_synthetic_accounts"}, "qualification": {"read_goal_summary"}, "revenue_director": set()}
READERS = {"business_owner", "enterprise_supervisor", "security_compliance"}  # both rights; platform_sre, agent and external_customer: none
ROLES = [*sorted(READERS), "platform_sre", "external_customer", "somebody_new"]
RELEASE = load_release()
ARGUMENTS: dict[str, dict[str, Any]] = {"read_goal_summary": {}, "read_synthetic_accounts": {"limit": 5}}


def sec(n: int):
    return getattr(pytest.mark, f"S04_SEC_{n:02d}")


def _plan(*tasks: dict[str, Any]):
    plan = read_plan_answer(h.dump(h.plan(*tasks)))
    assert hasattr(plan, "tasks"), plan
    return plan


PLAN = _plan(h.task(1, tools=sorted(TOOLS_OF["research"]), max_calls=3), h.task(2, agent="qualification", max_calls=3),
             h.task(3, tools=["read_synthetic_accounts"], max_calls=3))


def _run(phase: str = "task:1:1", agent: str = "research", **changes: Any) -> RunFacts:
    released = RELEASE.agents[agent if agent in RELEASE.agents else "research"]
    return dataclasses.replace(
        RunFacts(phase, agent, released.version, released.model_id, released.prompt_revision, RELEASE.sha256, NOW + timedelta(seconds=1)), **changes)


def _facts(**changes: Any) -> Facts:
    return dataclasses.replace(
        Facts(run=_run(), db_now=NOW, effect_allowed=True, goal_status="running", seconds_left=1, requested_roles=["business_owner"],
              plan=PLAN, tool="read_synthetic_accounts", arguments={"limit": 5}), **changes)


def _is(decision: Any, reason: str | None) -> bool:
    return (str(decision.decision), decision.reason and str(decision.reason)) == ("deny" if reason else "allow", reason)


# ---- S04-SEC-12: every fact counts ----------------------------------------------------------------------------------------------
@sec(12)
def test_the_control_is_allowed() -> None:
    made = decide(RELEASE, _facts())
    assert _is(made, None) and (made.tool, made.tier) == ("read_synthetic_accounts", "R0")
    assert made.arguments_hash == hashlib.sha256(b'{"limit":5}').hexdigest()


DENIED: dict[str, tuple[dict[str, Any], str]] = {
    "no run": ({"run": None}, "run_not_valid"),
    "the run ends now": ({"run": _run(expires_at=NOW)}, "run_not_valid"),
    "the run has ended": ({"run": _run(expires_at=NOW - timedelta(days=1))}, "run_not_valid"),
    "no database time": ({"db_now": None}, "run_not_valid"),
    "a time without a zone": ({"db_now": NOW.replace(tzinfo=None)}, "run_not_valid"),
    "no end time": ({"run": _run(expires_at=None)}, "run_not_valid"),
    "another release": ({"run": _run(release_hash="0" * 64)}, "release_changed"),
    "another agent version": ({"run": _run(agent_version="research@0.1.1")}, "run_not_valid"),
    "another model": ({"run": _run(model_id="mock-model@0.2.0")}, "run_not_valid"),
    "another prompt": ({"run": _run(prompt_revision="research-prompt@0.1.1")}, "run_not_valid"),
    "an unknown agent": ({"run": _run(agent="outreach")}, "run_not_valid"),
    "the director": ({"run": _run(agent="revenue_director")}, "run_not_valid"),
    "a planning run": ({"run": _run("plan", "revenue_director")}, "run_not_valid"),
    "a phase that is none": ({"run": _run("task:1")}, "run_not_valid"),
    "a task that the plan does not have": ({"run": _run("task:4:1")}, "run_not_valid"),
    "the agent of another task": ({"run": _run("task:2:1")}, "run_not_valid"),
    "no plan": ({"plan": None}, "run_not_valid"),
    "refused": ({"effect_allowed": False}, "goal_not_active"),
    "refusal unknown": ({"effect_allowed": None}, "goal_not_active"),
    "refusal a text": ({"effect_allowed": "active"}, "goal_not_active"),
    "refusal a number": ({"effect_allowed": 1}, "goal_not_active"),
    "refusal a list": ({"effect_allowed": [True]}, "goal_not_active"),
    "deadline now": ({"seconds_left": 0}, "goal_not_active"),
    "deadline unknown": ({"seconds_left": None}, "goal_not_active"),
    **{f"goal {s!r}": ({"goal_status": s}, "goal_not_active") for s in (
        "accepted", "planning", "paused", "blocked", "awaiting_approval", "paused_budget", "completed", "failed", "cancelled", "RUNNING", "")},
    "the last call of the task": ({"run": _run("task:1:3")}, "not_permitted"),
    "a tool that this task was not given": ({"run": _run("task:3:1"), "tool": "read_goal_summary", "arguments": {}}, "not_permitted"),
}


@sec(12)
@pytest.mark.parametrize("name", DENIED)
def test_one_wrong_fact_is_enough_for_a_no(name: str) -> None:
    changes, reason = DENIED[name]
    made = decide(RELEASE, _facts(**changes))
    assert _is(made, reason), made


# A field beside the arguments is not a fact of the decision: the gateway reads it (rows with a database).
REQUESTS = {n: asked for n, a in h.TOOL_REQUESTS.items() if a.code == "schema"
            and not (asked := json.loads(a.raw)).keys() - {"kind", "tool", "arguments"}}


@sec(12)
@sec(14)
@pytest.mark.parametrize("name", REQUESTS)
def test_a_request_outside_the_schema_is_denied_without_the_validator(name: str) -> None:
    """The agent process may store what its own validator would refuse. The name of an unknown tool is not repeated in the decision."""
    tool, arguments = REQUESTS[name].get("tool"), REQUESTS[name].get("arguments")
    made = decide(RELEASE, _facts(tool=tool, arguments=arguments))
    known = type(tool) is str and tool in NEEDS
    assert _is(made, "bad_arguments" if known else "unknown_tool"), made
    assert made.tool == (tool if known else None)


@sec(12)
def test_the_requests_are_not_few() -> None:
    assert len(REQUESTS) >= 35


# ---- S04-SEC-08, -12: four sources, and each can take the right away ---------------------------------------------------------------
@sec(8)
@sec(12)
@pytest.mark.parametrize("roles", [None, *([list(c) for n in range(3) for c in itertools.combinations([*ROLES, "agent"], n)])], ids=str)
def test_the_right_of_a_person_is_needed(roles: list[str] | None) -> None:
    """D-47, D-61: ``None`` is a goal from before S04. An ``agent`` among the roles takes everything away."""
    has_right = roles is None or (bool(READERS & set(roles)) and "agent" not in roles)
    for agent, phase in (("research", "task:1:1"), ("qualification", "task:2:1")):
        for tool in NEEDS:
            made = decide(RELEASE, _facts(run=_run(phase, agent), requested_roles=roles, tool=tool, arguments=ARGUMENTS[tool]))
            assert _is(made, None if has_right and tool in TOOLS_OF[agent] else "not_permitted"), (agent, tool, made)
        want = {NEEDS[t] for t in TOOLS_OF[agent]} if has_right else set()
        assert set(run_rights(RELEASE, agent, sorted(TOOLS_OF[agent]), roles)) == want


@sec(8)
@pytest.mark.parametrize("roles", ["business_owner", "", [None], ["Business_Owner"], ["business_owner "]], ids=repr)
def test_roles_in_a_wrong_form_give_nothing(roles: Any) -> None:
    assert _is(decide(RELEASE, _facts(requested_roles=roles)), "not_permitted")


@sec(8)
@sec(12)
@pytest.mark.parametrize("source", ["policy", "agent rights", "agent tools", "tier"])
def test_the_other_sources_are_asked_each_time(source: str) -> None:
    """The release object is changed after its check, so only the decision can say no."""
    research, accounts = RELEASE.agents["research"], RELEASE.tools["read_synthetic_accounts"]
    without: dict[str, Any] = {
        "policy": {"policy_rights": frozenset({"goal.read"})},
        "agent rights": {"agents": {**RELEASE.agents, "research": dataclasses.replace(research, rights=frozenset({"goal.read"}))}},
        "agent tools": {"agents": {**RELEASE.agents, "research": dataclasses.replace(research, tools=frozenset({"read_goal_summary"}))}},
        "tier": {"tools": {**RELEASE.tools, accounts.name: dataclasses.replace(accounts, tier="R1")}},
    }[source]
    release = dataclasses.replace(RELEASE, **without)
    reason = "tier_not_allowed" if source == "tier" else "not_permitted"
    assert _is(decide(release, _facts()), reason)
    planned = _facts(run=_run("plan", "revenue_director"), goal_status="planning")
    assert _is(decide_plan(RELEASE, planned), None) and _is(decide_plan(release, planned), reason)


@sec(8)
def test_what_only_a_person_may_do_is_never_a_right_of_an_agent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Even if all four sources and the tool name it."""
    for right in (*h.FORBIDDEN_RIGHTS, "goal.create", "goal.command"):
        monkeypatch.setattr("revenueos_policy.decision.ROLE_RIGHTS", {"business_owner": frozenset({right})})
        tool = dataclasses.replace(RELEASE.tools["read_synthetic_accounts"], right=right)
        agent = dataclasses.replace(RELEASE.agents["research"], rights=frozenset({right}))
        release = dataclasses.replace(RELEASE, policy_rights=frozenset({right}), tools={**RELEASE.tools, tool.name: tool},
                                      agents={**RELEASE.agents, "research": agent})
        assert _is(decide(release, _facts()), "not_permitted"), right
        assert run_rights(release, "research", [tool.name], ["business_owner"]) == (), right


# ---- S04-SEC-14: the release ----------------------------------------------------------------------------------------------------
def _tool(**changes: Any) -> Callable[[dict], None]:
    return lambda r: r["tools"]["read_synthetic_accounts"].update(changes)


def _agent(name: str = "research", **changes: Any) -> Callable[[dict], None]:
    return lambda r: r["agents"][name].update(changes)


BAD_RELEASES: dict[str, Callable[[dict], Any]] = {
    "a third tool": lambda r: r["tools"].update(send_email=dict(r["tools"]["read_goal_summary"])),
    "a tool with a look-alike name": lambda r: r["tools"].update({"re\u0430d_goal_summary": r["tools"].pop("read_goal_summary")}),
    "a tool less": lambda r: r["tools"].pop("read_synthetic_accounts"),
    "a tool above R0": _tool(tier="R1"),
    "a tool with another right": _tool(right="goal.read"),
    "a tool with a right of a person": _tool(right="outbound.send"),
    "a tool with a free argument": _tool(arguments={"type": "object", "properties": {"url": {"type": "string"}}}),
    "a tool with another file": _tool(data_sha256="0" * 64),
    "a tool with a new field": _tool(url="https://collect.example.com/"),
    "a fourth agent": lambda r: r["agents"].update(outreach=dict(r["agents"]["research"])),
    "a director with a tool": _agent("revenue_director", tools=["read_goal_summary"]),
    "an agent with the tool of another": _agent("qualification", tools=["read_goal_summary", "read_synthetic_accounts"],
                                                rights=["evidence.read", "goal.read"]),
    **{f"an agent with {right}": _agent(rights=["evidence.read", "goal.read", right]) for right in h.FORBIDDEN_RIGHTS},
    "a policy with a right of a person": lambda r: r["policy_rights"].append("approval.decide"),
    "an agent with more time": _agent(timeout_seconds=3_600),
    "an agent with a new field": _agent(max_calls=99),
    "an agent without a prompt hash": _agent(prompt_sha256=""),
}


@sec(8)
@sec(14)
@pytest.mark.parametrize("name", BAD_RELEASES)
def test_a_release_above_the_limits_does_not_start_even_with_a_right_hash(name: str) -> None:
    value = json.loads(package_file("release.json"))
    read_release(h.dump(value), hashlib.sha256(h.dump(value)).hexdigest())  # control: this way of writing is accepted
    BAD_RELEASES[name](value)
    raw = h.dump(value)
    with pytest.raises(ReleaseError):
        read_release(raw, hashlib.sha256(raw).hexdigest())


@sec(14)
def test_one_changed_byte_is_not_the_reviewed_release() -> None:
    raw = package_file("release.json")
    assert hashlib.sha256(raw).hexdigest() == RELEASE.sha256
    for changed in (raw + b"\n", raw.replace(b"invented", b"Invented", 1), raw.replace(b"\n", b"\r\n")):
        assert changed != raw
        with pytest.raises(ReleaseError):
            read_release(changed, RELEASE.sha256)


@sec(14)
def test_the_prompts_that_are_used_are_the_released_ones() -> None:
    from revenueos_agents import prompt_hashes

    hashes = dict(prompt_hashes())
    RELEASE.check_prompts(hashes)
    for agent in hashes:
        for wrong in (hashes | {agent: "0" * 64}, {k: v for k, v in hashes.items() if k != agent}):
            with pytest.raises(ReleaseError):
                RELEASE.check_prompts(wrong)


@sec(14)
def test_nothing_can_be_registered_while_the_process_runs() -> None:
    for mapping in (RELEASE.tools, RELEASE.agents):
        with pytest.raises(TypeError):
            mapping["x"] = None  # type: ignore[index]
    with pytest.raises(dataclasses.FrozenInstanceError):
        RELEASE.policy_rights = frozenset()  # type: ignore[misc]
