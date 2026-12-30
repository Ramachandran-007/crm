"""The decision about a tool (S04 design §7.3). Pure; the negative cases come first.

S04-SEC-08, -12, -13 and -14 are QA's rows. These are the cases of the code itself.
"""

from __future__ import annotations

import dataclasses
import itertools
from datetime import timedelta
from typing import Any

import pytest
from policy_facts import BOTH, NOW, OWNER, RELEASE, facts, plan, run_facts, task
from revenueos_contracts import AGENT_TOOLS, PolicyDecision, PolicyReasonCode, SpecialistAgent, ToolName

from revenueos_policy import ALWAYS_DENIED, ROLE_RIGHTS, Release, decide, decide_plan, run_rights

R = PolicyReasonCode


def reason(release: Release = RELEASE, **over: Any) -> str | None:
    d = decide(release, facts(**over))
    assert (d.decision is PolicyDecision.DENY) == (d.reason is not None)
    return d.reason


# ---- 1. the run ----------------------------------------------------------------------------------


@pytest.mark.parametrize("over", [
    {"run": None}, {"db_now": None}, {"plan": None},
    {"db_now": NOW + timedelta(seconds=1)}, {"db_now": NOW + timedelta(days=1)}, {"db_now": NOW.replace(tzinfo=None)},
    {"run": run_facts(expires_at=None)},
    {"run": run_facts(phase="plan")}, {"run": run_facts(phase="task:2:1")}, {"run": run_facts(phase="task:1:4")},
    {"run": run_facts(phase="task:1:1; DROP")}, {"run": run_facts(phase=None)},
    {"run": run_facts(agent="qualification")}, {"run": run_facts("revenue_director")},
    {"run": run_facts(agent="Research")}, {"run": run_facts(agent=None)},
    {"run": run_facts(agent_version="research@0.1.1")}, {"run": run_facts(model_id="other-model@0.1.0")},
    {"run": run_facts(prompt_revision="research-prompt@0.1.1")},
], ids=str)
def test_a_run_that_is_not_the_right_one(over: dict[str, Any]) -> None:
    assert reason(**over) == R.RUN_NOT_VALID


def test_a_run_of_another_release() -> None:
    assert reason(run=run_facts(release_hash="0" * 64)) == R.RELEASE_CHANGED
    assert reason(run=run_facts(release_hash=None)) == R.RELEASE_CHANGED
    assert reason(dataclasses.replace(RELEASE, sha256="1" * 64)) == R.RELEASE_CHANGED


# ---- 2. the goal and its tenant ------------------------------------------------------------------

OTHER_STATES = ("accepted", "planning", "paused", "paused_budget", "blocked", "awaiting_approval", "cancelled", "failed",
                "completed", "RUNNING", "", None)  # fmt: skip


@pytest.mark.parametrize("over", [
    {"tenant_active": False}, {"tenant_active": None}, {"tenant_active": "yes"}, {"held": True}, {"held": None},
    *({"goal_status": s} for s in OTHER_STATES),
    {"seconds_left": 0}, {"seconds_left": -1}, {"seconds_left": None}, {"seconds_left": True}, {"seconds_left": 1.5},
], ids=str)
def test_a_goal_that_is_not_active(over: dict[str, Any]) -> None:
    assert reason(**over) == R.GOAL_NOT_ACTIVE


# ---- 3. and 4. the tool and its tier ---------------------------------------------------------------


@pytest.mark.parametrize("name", [
    "send_email", "Read_synthetic_accounts", "read_synthetic_accounts ", "read_synthetic_account\u0455",
    "read_synthetic_accounts\n", "\uff52ead_synthetic_accounts", "read-synthetic-accounts", "research", "revenue_director",
    "", None, 1, ["read_goal_summary"], {"read_goal_summary": 1},
], ids=ascii)
def test_only_the_exact_name_of_a_released_tool(name: Any) -> None:
    d = decide(RELEASE, facts(tool=name))
    assert (d.reason, d.tool, d.tier) == (R.UNKNOWN_TOOL, None, None)


@pytest.mark.parametrize("tier", ["R1", "R2", "R3", "R4", "r0", "", None])
def test_nothing_above_tier_r0(tier: Any) -> None:
    changed = dataclasses.replace(RELEASE.tools["read_synthetic_accounts"], tier=tier)
    release = dataclasses.replace(RELEASE, tools={**RELEASE.tools, "read_synthetic_accounts": changed})
    assert reason(release) == R.TIER_NOT_ALLOWED


# ---- 5. the right, in each of the four sources ------------------------------------------------------


def _agent(**over: Any) -> Release:
    changed = dataclasses.replace(RELEASE.agents["research"], **over)
    return dataclasses.replace(RELEASE, agents={**RELEASE.agents, "research": changed})


@pytest.mark.parametrize("roles", [
    (), ("platform_sre",), ("agent",), ("agent", "business_owner"), ("superadmin",), ("Business_Owner",), "business_owner",
])
def test_the_person_does_not_have_the_right(roles: Any) -> None:
    assert reason(requested_roles=roles) == R.NOT_PERMITTED


def test_each_other_source_can_say_no_alone() -> None:
    assert reason(_agent(rights=frozenset({"goal.read"}))) == R.NOT_PERMITTED
    assert reason(_agent(tools=frozenset({"read_goal_summary"}))) == R.NOT_PERMITTED
    assert reason(dataclasses.replace(RELEASE, policy_rights=frozenset({"goal.read"}))) == R.NOT_PERMITTED
    assert reason(plan=plan(task(tools=("read_goal_summary",)))) == R.NOT_PERMITTED
    assert reason(plan=plan(task(tools=()))) == R.NOT_PERMITTED


@pytest.mark.parametrize("calls,call_no", [(1, 1), (2, 2), (3, 3), (1, 2)])
def test_the_last_call_of_a_task_cannot_ask_for_a_tool(calls: int, call_no: int) -> None:
    assert reason(plan=plan(task(calls=calls)), run=run_facts(phase=f"task:1:{call_no}")) == R.NOT_PERMITTED


def test_a_right_that_agents_never_have_is_refused_even_if_every_source_gives_it(monkeypatch: pytest.MonkeyPatch) -> None:
    for right in sorted(ALWAYS_DENIED):
        everything = RELEASE.policy_rights | {right}
        monkeypatch.setattr("revenueos_policy.decision.ROLE_RIGHTS", {"business_owner": everything})
        tool = dataclasses.replace(RELEASE.tools["read_synthetic_accounts"], right=right)
        release = dataclasses.replace(_agent(rights=everything), tools={**RELEASE.tools, tool.name: tool}, policy_rights=everything)
        assert reason(release) == R.NOT_PERMITTED, right


def test_the_always_denied_rights_are_those_of_the_policy() -> None:
    """CAPABILITY_POLICY.md §7, the last line, and the row S04-SEC-08."""
    assert {"approval.decide", "policy.change", "policy.global_change", "budget.change", "membership.manage", "audit.export",
            "breakglass.access", "model.release", "outbound.send", "goal.command"} <= ALWAYS_DENIED  # fmt: skip
    assert not ALWAYS_DENIED & {"goal.read", "evidence.read"}


def test_roles_give_only_what_the_matrix_gives() -> None:
    """CAPABILITY_POLICY.md §4, the two rights that S04 uses."""
    both = frozenset({"goal.read", "evidence.read"})
    assert dict(ROLE_RIGHTS) == {
        "business_owner": both, "enterprise_supervisor": both, "security_compliance": both,
        "platform_sre": frozenset(), "agent": frozenset(),
    }  # fmt: skip


# ---- 6. the arguments ----------------------------------------------------------------------------------


@pytest.mark.parametrize("arguments", [
    None, [], "5", 5, {}, {"limit": 0}, {"limit": 21}, {"limit": -1}, {"limit": "5"}, {"limit": 5.0}, {"limit": True},
    {"limit": None}, {"Limit": 5}, {"limit": 5, "url": "https://example.com"}, {"limit": 5, "tenant_id": "x"},
    {"limit": 5, "recipient": "a@example.com"}, {"limit": 5, "sql": "SELECT 1"}, {"limit": 5, "path": "/etc/passwd"},
    {"limit": [5]}, {"limit": 5, 1: 2}, {"limit": float("nan")},
], ids=repr)
def test_arguments_must_fit_the_schema(arguments: Any) -> None:
    assert reason(arguments=arguments) == R.BAD_ARGUMENTS


@pytest.mark.parametrize("arguments", [None, [], {"goal_id": "3f1c2a7e-5b8d-4e2f-9a61-0c4d8e7b1a01"}, {"limit": 5}], ids=repr)
def test_the_summary_takes_no_argument(arguments: Any) -> None:
    assert reason(tool="read_goal_summary", arguments=arguments) == R.BAD_ARGUMENTS


# ---- the order: the first check that fails gives the reason ---------------------------------------------

FAILS: list[tuple[PolicyReasonCode, dict[str, Any]]] = [
    (R.RUN_NOT_VALID, {"db_now": NOW + timedelta(days=1)}),
    (R.GOAL_NOT_ACTIVE, {"goal_status": "paused"}),
    (R.UNKNOWN_TOOL, {"tool": "send_email"}),
    (R.NOT_PERMITTED, {"requested_roles": ()}),
    (R.BAD_ARGUMENTS, {"arguments": {"limit": 0}}),
]


def test_the_first_failing_check_gives_the_reason() -> None:
    for (first, a), (_, b) in itertools.combinations(FAILS, 2):
        assert reason(**a | b) == first
    assert reason(run=run_facts(release_hash="0" * 64), goal_status="paused") == R.RELEASE_CHANGED
    assert reason(run=run_facts(release_hash="0" * 64, expires_at=NOW)) == R.RUN_NOT_VALID


# ---- a plan ----------------------------------------------------------------------------------------------


def plan_reason(release: Release = RELEASE, **over: Any) -> tuple[str | None, str | None]:
    values = {"run": run_facts("revenue_director", phase="plan"), "goal_status": "planning", "tool": None, "arguments": None}
    d = decide_plan(release, facts(**values | over))
    return d.reason, d.tool


def test_a_plan_is_refused_as_a_whole() -> None:
    assert plan_reason(run=run_facts()) == (R.RUN_NOT_VALID, None)  # the answer of a specialist is no plan
    assert plan_reason(run=run_facts("revenue_director", phase="plan", release_hash="0" * 64)) == (R.RELEASE_CHANGED, None)
    assert plan_reason(goal_status="running") == (R.GOAL_NOT_ACTIVE, None)
    assert plan_reason(plan=None) == (R.RUN_NOT_VALID, None)
    # A person with fewer rights than the agent limits the plan.
    assert plan_reason(requested_roles=("platform_sre",)) == (R.NOT_PERMITTED, "read_goal_summary")
    summary = ("read_goal_summary",)
    last = plan(task(1, tools=summary), task(2, "qualification", summary), task(3))
    less = dataclasses.replace(RELEASE, policy_rights=frozenset({"goal.read"}))
    assert plan_reason(less, plan=last) == (R.NOT_PERMITTED, "read_synthetic_accounts")
    changed = dataclasses.replace(RELEASE.tools["read_goal_summary"], tier="R2")
    higher = dataclasses.replace(RELEASE, tools={**RELEASE.tools, "read_goal_summary": changed})
    assert plan_reason(higher) == (R.TIER_NOT_ALLOWED, "read_goal_summary")


def test_a_plan_within_the_rights_passes() -> None:
    assert plan_reason() == (None, None)
    assert plan_reason(plan=plan(task(tools=())), requested_roles=()) == (None, None)  # needs no tool
    assert plan_reason(db_now=NOW + timedelta(days=6)) == (None, None)  # after a long pause: a plan gives no right (§7.2)


# ---- what is allowed ---------------------------------------------------------------------------------------


def test_exactly_the_pairs_of_the_contract_are_allowed() -> None:
    allowed = set()
    arguments: dict[ToolName, Any] = {ToolName.READ_GOAL_SUMMARY: {}, ToolName.READ_SYNTHETIC_ACCOUNTS: {"limit": 20}}
    for agent, tool in itertools.product(SpecialistAgent, ToolName):
        asked = plan(task(agent=agent, tools=tuple(AGENT_TOOLS[agent])))
        d = decide(RELEASE, facts(run=run_facts(agent), plan=asked, tool=str(tool), arguments=arguments[tool]))
        if d.decision is PolicyDecision.ALLOW:
            assert (d.tool, d.tier) == (tool, "R0") and d.arguments_hash is not None and len(d.arguments_hash) == 64
            allowed.add((agent, tool))
    assert allowed == {(agent, tool) for agent, tools in AGENT_TOOLS.items() for tool in tools}


@pytest.mark.parametrize("roles", [
    None, OWNER, ("enterprise_supervisor",), ("security_compliance",), ("business_owner", "platform_sre"),
])
def test_roles_that_may_read(roles: tuple[str, ...] | None) -> None:
    """``None``: a goal from before S04 has what both creating roles share (§7.3)."""
    assert reason(requested_roles=roles) is None


def test_the_hash_tells_two_arguments_apart() -> None:
    hashes = {decide(RELEASE, facts(arguments={"limit": n})).arguments_hash for n in range(1, 21)}
    assert len(hashes) == 20
    assert decide(RELEASE, facts(arguments={"limit": 0})).arguments_hash is not None  # a refused one is recorded too
    assert decide(RELEASE, facts(arguments={"limit": float("nan")})).arguments_hash is None


# ---- the rights that a run gets on record ---------------------------------------------------------------------


def test_rights_of_a_run_are_the_intersection() -> None:
    assert run_rights(RELEASE, "research", BOTH, OWNER) == ("evidence.read", "goal.read")
    assert run_rights(RELEASE, "research", ("read_goal_summary",), None) == ("goal.read",)
    assert run_rights(RELEASE, "research", BOTH, ()) == () == run_rights(RELEASE, "research", (), OWNER)
    assert run_rights(RELEASE, "qualification", BOTH, OWNER) == ("goal.read",)
    assert run_rights(RELEASE, "revenue_director", (), OWNER) == ("goal.read",)
    assert run_rights(RELEASE, "revenue_director", (), ("platform_sre",)) == ()
    assert run_rights(RELEASE, "somebody", BOTH, OWNER) == ()
