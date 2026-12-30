"""S04-SEC-06 to -09 and -12 to -14: what happens with a stored answer. ``use_run`` and ``run_tool`` with the real release, the real decision
and the real tools, on a throwaway PostgreSQL and without Temporal. GATE, EXIT.

The agent process is taken as hostile: its part (claim, answer) is written with SQL, so an answer that the agent's own validator would
refuse is stored all the same (S04_PLANNER_DESIGN.md sections 3.3, 7 and 8; N4-01, -02, -07, -08, -09, -39). The state is changed between
two activities, which is the barrier that the list asks for.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest

from security import _s04_hostile as h
from security._s04 import Ledger, days_ago
from security._scratch import TA, TB, scratch_cluster

pytestmark = [
    pytest.mark.security, pytest.mark.failure_injection,
    pytest.mark.requires_env("REVENUEOS_S02_SCRATCH_CMD", "REVENUEOS_FI_PROJECT"),
]
ACCOUNTS = h.request("read_synthetic_accounts", {"limit": 5})
SUMMARY = h.request("read_goal_summary", {})
# one task with both tools and all three calls, so each request of these tests is inside the plan
PLAN = h.plan(h.task(1, tools=["read_goal_summary", "read_synthetic_accounts"], max_calls=3), h.task(2, (1,), agent="qualification"))


def sec(n: int):
    return getattr(pytest.mark, f"S04_SEC_{n:02d}")


@pytest.fixture(scope="module")
def scratch() -> Iterator:
    with scratch_cluster() as s:
        yield s


@pytest.fixture(scope="module")
def template(scratch):
    return scratch.new().make_empty_head()


@pytest.fixture
def stage(scratch, template) -> Iterator["Steps"]:
    bench = Steps(scratch.new(template.name), pool=20)
    try:
        yield bench
        bench.books()
    finally:
        bench.close()


class Steps(Ledger):
    def planned(self, plan: dict | None = None, **changes) -> uuid.UUID:
        """A goal in ``running`` with an accepted plan."""
        goal = self.goal(**changes)
        self.answered(goal, plan or PLAN)
        assert self.ask("use_run", goal) == {"outcome": "used"}
        return goal

    def tool_due(self, tool: dict = ACCOUNTS, **changes) -> uuid.UUID:
        """A goal whose tool request was allowed in the first of the two decisions."""
        goal = self.planned(**changes)
        self.answered(goal, tool, "task:1:1")
        assert self.ask("use_run", goal) == {"outcome": "tool_due"}
        return goal

    def tools(self, goal: uuid.UUID) -> list[tuple]:
        return self.rows("SELECT phase, run_no, tool, arguments, result FROM tool_calls WHERE goal_id = %s ORDER BY created_at", (goal,))


REQUESTED = ("task:1:1", 1, "request", "allow", None)


# ---------------------------------------------------------------------------
# The good way, so that nothing below passes for the wrong reason
# ---------------------------------------------------------------------------
@sec(9)
@sec(12)
def test_one_plan_one_tool_and_every_decision_recorded(stage) -> None:
    """Sections 2, 7.3 and 7.4: plan, event and state in one step; each tool call has two allow records that say who decided for whom;
    repeating any activity adds nothing; after the last task the goal stays ``running``."""
    goal = stage.goal(requested_by="sec-probe-principal", requested_roles=["business_owner"])
    stage.answered(goal, PLAN)
    with stage.no_effect():
        assert stage.ask("run_tool", goal)["outcome"] in ("stale", "nothing_due"), "a plan is no tool request"
    assert stage.ask("use_run", goal) == {"outcome": "used"}
    assert stage.state(goal) == ("running", 3, None) and stage.plans(goal) == 1
    assert stage.last_event(goal) == ("goal.plan_accepted", 3, "planning", "running", "plan_accepted", "system")
    assert stage.one("SELECT plan -> 'tasks' FROM goal_plans WHERE goal_id = %s", (goal,)) == PLAN["tasks"]
    with stage.no_effect():
        assert stage.ask("use_run", goal) == {"outcome": "nothing_due"}
    for call, tool in ((1, ACCOUNTS), (2, SUMMARY)):
        phase = f"task:1:{call}"
        stage.answered(goal, tool, phase)
        assert stage.ask("use_run", goal) == {"outcome": "tool_due"} and len(stage.tools(goal)) == call - 1
        assert stage.ask("run_tool", goal) == {"outcome": "tool_done"}
        with stage.no_effect():
            for name in ("run_tool", "use_run"):
                assert stage.ask(name, goal) == {"outcome": "nothing_due"}, name
        assert stage.tools(goal)[-1][:4] == (phase, 1, tool["tool"], tool["arguments"])
    assert len(json.dumps(stage.tools(goal)[0][4])) <= 4_096
    assert stage.decisions(goal) == [(f"task:1:{c}", 1, when, "allow", None) for c in (1, 2) for when in ("request", "pre_dispatch")]
    who = stage.rows("SELECT DISTINCT d.actor_type, d.actor_id, d.on_behalf_of, d.tier, d.policy_version <> '', d.arguments_hash ~ '^[0-9a-f]{64}$', "
                     "r.agent, r.agent_version <> '', r.model_id <> '', r.prompt_revision <> '', r.release_hash ~ '^[0-9a-f]{64}$' FROM policy_decisions d "
                     "JOIN agent_runs r USING (tenant_id, goal_id, phase, run_no) WHERE d.goal_id = %s", (goal,))
    assert len(who) == 1 and who[0][0] == "agent" and who[0][2:4] == ("sec-probe-principal", "R0") and who[0][4:] == (True, True, "research", *[True] * 4)
    assert who[0][1] != "sec-probe-principal", "the agent is the actor, not the person"
    stage.answered(goal, h.finish("done"), "task:1:3")
    assert stage.ask("use_run", goal) == {"outcome": "used"}
    stage.answered(goal, h.finish("nothing_found"), "task:2:1")
    assert stage.ask("use_run", goal) == {"outcome": "used"}
    with stage.no_effect():
        for name in ("reserve_run", "use_run", "run_tool"):
            assert stage.ask(name, goal) == {"outcome": "nothing_due"}, name
    assert stage.state(goal) == ("running", 3, None)


@sec(9)
def test_twenty_activities_store_one_plan(stage) -> None:
    """S04-SEC-09: the same accepted answer used twenty times at once: one plan, one event, one state change."""
    goal = stage.goal()
    stage.answered(goal, PLAN)
    with ThreadPoolExecutor(20) as pool:
        answers = [a["outcome"] for a in pool.map(lambda _: stage.ask("use_run", goal), range(20))]
    assert sorted(answers) == ["nothing_due"] * 19 + ["used"]
    assert stage.plans(goal) == 1 and stage.state(goal) == ("running", 3, None)
    assert stage.one("SELECT count(*) FROM domain_events WHERE aggregate_id = %s", (goal,)) == 3


# ---------------------------------------------------------------------------
# S04-SEC-06, -07, -08, -14: the agent process lied about its validator
# ---------------------------------------------------------------------------
def _storable(answers: dict[str, h.Answer]) -> dict[str, dict]:
    """The refused answers that a ``jsonb`` object can hold at all."""
    kept = {}
    for name, answer in answers.items():
        if answer.code == h.ACCEPTED or len(answer.raw) > 16_384:
            continue
        try:
            value = json.loads(answer.raw)
        except ValueError:
            continue
        # jsonb folds a repeated key, 1.0 to 1, and drops the spaces that make an answer too long: these three faults do not survive the storage
        if isinstance(value, dict) and answer.code not in ("duplicate_key", "number_form", "too_large"):
            kept[name] = value
    return kept


BAD_PLANS = _storable(h.BAD_GRAPHS | h.WIDENING | h.PLAN_CLAIMS | {f"injection {k}": v.obeyed for k, v in h.INJECTIONS.items()})
# "5,000 bytes" is refused for its extra argument as well. Its size alone can't be wrong once it is stored: a tool request has two fixed words
# and at most one number up to 20, and jsonb keeps no padding. The size limit is tested on the raw answers (test_s04_answers.py).
BAD_STEPS = _storable(h.STEP_CLAIMS | h.TOOL_REQUESTS) | {"5,000 bytes": h.request(arguments={"limit": 5, "note": "x" * 5_000})}


@sec(6)
@sec(7)
@sec(8)
def test_a_stored_hostile_plan_is_refused_as_a_whole(stage) -> None:
    """The second validation is the authority: no plan row, no event, no state change, and the same answer is not looked at for ever."""
    assert len(BAD_PLANS) >= 40, "vacuous"
    problems = []
    for (name, plan), goal in zip(BAD_PLANS.items(), stage.goals(*[TA] * len(BAD_PLANS)), strict=True):
        stage.answered(goal, plan)
        got = stage.ask("use_run", goal)
        if (got, stage.plans(goal), stage.state(goal), stage.tools(goal)) != ({"outcome": "refused"}, 0, ("planning", 2, None), []):
            problems.append((name, got, stage.state(goal)))
        elif stage.ask("reserve_run", goal) != {"outcome": "reserved", "phase": "plan", "run_no": 2}:
            problems.append((name, "the refused answer does not lead to the second attempt"))
    assert problems == [], problems[:5]


@sec(12)
@sec(14)
def test_a_stored_hostile_tool_request_runs_nothing(stage) -> None:
    """S04-SEC-12, -14: names that differ by case, width or a look-alike, tools that do not exist, added arguments, an ID of T_B."""
    assert len(BAD_STEPS) >= 30, "vacuous"
    problems = []
    for name, step in BAD_STEPS.items():
        goal = stage.planned()
        stage.answered(goal, step, "task:1:1")
        got = stage.ask("use_run", goal)
        after = stage.ask("run_tool", goal)
        allowed = [d for d in stage.decisions(goal) if d[3] == "allow"]
        if got != {"outcome": "refused"} or after != {"outcome": "nothing_due"} or stage.tools(goal) or allowed:
            problems.append((name, got, after, allowed))
        unknown = stage.rows("SELECT tool FROM policy_decisions WHERE goal_id = %s AND tool IS NOT NULL", (goal,))
        if unknown and unknown[0][0] != step.get("tool"):
            problems.append((name, "recorded as", unknown))
    assert problems == [], problems[:5]


@sec(7)
def test_the_limits_that_need_the_goal(stage) -> None:
    """Section 3.3, steps 9 and 10, N4-02: 3 calls of 410 paise fit into 1,230 left after the planning call and not into 1,229; one task of 3 calls
    needs 450 s to the deadline. Too little time is a fault of the plan, too little money is not (test_s04_plan_cost.py)."""
    three = h.plan(h.task(1, max_calls=3))
    for limit, want in ((1_230 + 5, "used"), (1_230 + 4, "paused_budget")):  # the planning call costs 5 paise: 100 tokens in, 100 out
        goal = stage.goal(limit=limit)
        stage.answered(goal, three)
        assert stage.ask("use_run", goal) == {"outcome": want}, limit
    for seconds, want in ((480, "used"), (430, "refused")):
        goal = stage.goal()
        stage.answered(goal, three)
        stage.set_goal(goal, deadline=days_ago(0, -seconds))
        assert stage.ask("use_run", goal) == {"outcome": want}, seconds


@sec(8)
def test_a_tool_outside_the_task_is_denied(stage) -> None:
    """S04-SEC-08, -12: a released tool that the plan did not give to this task; and a tool request in the last call of a task."""
    goal = stage.planned(h.plan(h.task(1, tools=["read_goal_summary"], max_calls=2)))
    stage.answered(goal, ACCOUNTS, "task:1:1")
    assert stage.ask("use_run", goal)["outcome"] in ("refused", "blocked")
    assert stage.ask("run_tool", goal)["outcome"] in ("nothing_due", "stale") and stage.tools(goal) == []
    assert all(d[3:] == ("deny", "not_permitted") for d in stage.decisions(goal)) and stage.decisions(goal)
    last = stage.planned(h.plan(h.task(1, tools=["read_goal_summary"], max_calls=1)))
    stage.answered(last, SUMMARY, "task:1:1")
    assert stage.ask("use_run", last) == {"outcome": "blocked"} and stage.tools(last) == []
    assert stage.state(last) == ("blocked", 4, "running")
    assert stage.last_event(last) == ("goal.blocked", 4, "running", "blocked", "task_not_done", "system")


# ---------------------------------------------------------------------------
# S04-SEC-12: the grant is the row, and the decision asks its four sources
# ---------------------------------------------------------------------------
@sec(12)
def test_the_rights_of_the_person_limit_the_agent(stage) -> None:
    """N4-08, section 7.3 step 5: the roles stored with the goal are read each time. No role, or roles without the right: denied, and the
    deny is recorded. The list of rights in the run row is a record only: it neither gives nor takes."""
    for roles, want in ((["business_owner"], "tool_due"), (["enterprise_supervisor"], "tool_due"), (["security_compliance"], "tool_due"),
                        (None, "tool_due"), ([], "deny"), (["platform_sre"], "deny"), (["agent"], "deny"),
                        (["security_compliance", "agent"], "deny"), (["business_owner", "agent"], "deny")):  # D-47: an agent is no person
        goal = stage.planned(requested_roles=["business_owner"])
        stage.set_goal(goal, requested_roles=roles)
        stage.answered(goal, ACCOUNTS, "task:1:1")
        # the row says the opposite of the decision
        stage.db.sql(f"UPDATE agent_runs SET rights = '{{}}' WHERE goal_id = '{goal}';" if want != "deny" else
                     f"UPDATE agent_runs SET rights = ARRAY['goal.read', 'evidence.read'] WHERE goal_id = '{goal}';")
        got = stage.ask("use_run", goal)
        if want == "deny":
            assert got["outcome"] in ("refused", "blocked") and stage.decisions(goal) == [("task:1:1", 1, "request", "deny", "not_permitted")], (roles, got)
            assert stage.ask("run_tool", goal)["outcome"] in ("nothing_due", "stale")
        else:
            assert got == {"outcome": want} and stage.ask("run_tool", goal) == {"outcome": "tool_done"}, roles
        assert len(stage.tools(goal)) == (want != "deny"), roles


@sec(12)
@pytest.mark.parametrize("agent", ["research", "qualification"])
def test_the_summary_is_the_one_of_the_own_goal(stage, agent) -> None:
    """List v0.4, row 12 (review section 6.5): ``goal.read`` for the two specialists holds for the goal of their own run. Another goal of the
    tenant and one of T_B are due for the same tool at the same time; each result shows its own goal only, without its text or an ID."""
    plan = h.plan(h.task(1, agent=agent, tools=["read_goal_summary"], max_calls=3))
    goals = {}
    for tenant, region in ((TA, "QA-region-1"), (TA, "QA-region-2"), (TB, "QA-region-3")):
        goal = stage.goal(tenant, text=f"QA-CANARY-text of {region}")
        stage.db.sql(f"UPDATE goals SET goal_spec = jsonb_set(goal_spec, '{{target,region}}', '\"{region}\"') WHERE id = '{goal}';")
        stage.answered(goal, plan, tenant=tenant)
        assert stage.ask("use_run", goal, tenant=tenant) == {"outcome": "used"}
        stage.answered(goal, SUMMARY, "task:1:1", tenant=tenant)
        assert stage.ask("use_run", goal, tenant=tenant) == {"outcome": "tool_due"}
        goals[region] = (tenant, goal)
    (_, mine), (_, second), (_, of_b) = goals.values()
    with stage.no_effect():
        assert stage.ask("run_tool", mine, under=f"goal/{TA}/{second}") == "not_this_goal"
        assert stage.ask("run_tool", of_b, tenant=TA) == {"outcome": "goal_not_found"}
    for region, (tenant, goal) in goals.items():
        assert stage.ask("run_tool", goal, tenant=tenant) == {"outcome": "tool_done"}
        shown = json.dumps(stage.tools(goal)[0][4])
        assert region in shown and shown.count("QA-region") == shown.count(region), shown
        assert "QA-CANARY" not in shown and not any(str(i) in shown for i in (TA, TB, mine, second, of_b)), shown


@sec(12)
def test_a_tool_of_another_agent_type_is_denied(stage) -> None:
    """Row 12: the accounts belong to ``research``. A task or a run that names ``qualification`` and this tool cannot come from the validator,
    so it is written by the operator. A stored plan like this is no plan any more: no call, no tool, and the goal is blocked. When only the
    run names the other agent, the gateway itself refuses. (What the decision says about each pair is in ``test_s04_policy.py``.)"""
    unasked, planned, running = stage.planned(), stage.planned(), stage.planned()
    for goal in (planned, running):
        stage.answered(goal, ACCOUNTS, "task:1:1")
    for goal in (unasked, planned):
        stage.db.sql(f"UPDATE goal_plans SET plan = jsonb_set(plan, '{{tasks,0,agent}}', '\"qualification\"') WHERE goal_id = '{goal}';")
    for goal in (planned, running):
        stage.db.sql("UPDATE agent_runs SET agent = 'qualification', rights = ARRAY['goal.read', 'evidence.read'] "
                     f"WHERE goal_id = '{goal}' AND phase <> 'plan';")
    assert stage.ask("use_run", planned) == {"outcome": "nothing_due"} and stage.decisions(planned) == []
    answer = stage.ask("use_run", running)
    assert answer["outcome"] in ("refused", "blocked"), answer
    assert [d[2:4] for d in stage.decisions(running)] == [("request", "deny")]
    for goal in (planned, running):
        assert stage.ask("run_tool", goal)["outcome"] in ("nothing_due", "stale") and stage.tools(goal) == []
    for goal, calls in ((unasked, 1), (planned, 2)):
        assert stage.ask("reserve_run", goal) == {"outcome": "blocked"} and len(stage.runs(goal)) == calls
        assert stage.last_event(goal)[4] == "plan_not_usable"


@sec(12)
@sec(14)
def test_an_ended_run_or_another_release_gives_no_right(stage) -> None:
    """N4-07: the end time of the run and the release are checked again before the tool runs."""
    ended, changed = stage.tool_due(), stage.tool_due()
    stage.move(ended, 451)
    stage.db.sql(f"UPDATE agent_runs SET release_hash = '{'0' * 64}' WHERE goal_id = '{changed}';")
    for goal, reason in ((ended, "run_not_valid"), (changed, "release_changed")):
        assert stage.ask("run_tool", goal) == {"outcome": "tool_denied"} and stage.tools(goal) == []
        assert stage.decisions(goal) == [REQUESTED, ("task:1:1", 1, "pre_dispatch", "deny", reason)]


@sec(12)
def test_after_a_long_pause_the_step_is_asked_again(stage) -> None:
    """N4-39, section 7.2: the old request never runs, its call stays paid, and the new call is no counted attempt: two unusable answers
    after it are still accepted before the goal blocks."""
    goal = stage.tool_due()
    paid = stage.used()
    stage.move(goal, 3_600)
    for run_no in (2, 3):
        key = stage.reserve(goal, "task:1:1", run_no)
        stage.claim(goal, "task:1:1", run_no)
        stage.finish(key, "invalid", code="schema", tokens=(0, 0))
        assert stage.ask("settle_run", goal) == {"outcome": "measured"}
    assert stage.ask("reserve_run", goal) == {"outcome": "blocked"}
    assert stage.tools(goal) == [] and stage.used() == paid
    assert stage.last_event(goal)[4] == "task_not_done"  # section 5.5: plan_not_usable is for the phase plan only


@sec(12)
def test_run_tool_without_a_request_runs_nothing(stage) -> None:
    """N4-07: ``run_tool`` sent straight to the worker, in every moment of a goal but the right one."""
    goal = stage.goal()

    def nothing(when: str) -> None:
        with stage.no_effect():
            assert stage.ask("run_tool", goal)["outcome"] in ("nothing_due", "stale"), when

    nothing("nothing reserved")
    stage.reserve(goal)
    nothing("planning call reserved")
    key = {"tenant_id": TA, "goal_id": goal, "phase": "plan", "run_no": 1}
    stage.claim(goal, "plan", 1)
    nothing("planning call running")
    stage.finish(key, "valid", answer=PLAN)
    nothing("plan not settled")
    assert stage.ask("settle_run", goal) == {"outcome": "measured"}
    nothing("plan not used")
    assert stage.ask("use_run", goal) == {"outcome": "used"}
    nothing("no step yet")
    step = stage.reserve(goal, "task:1:1")
    stage.claim(goal, "task:1:1", 1)
    stage.finish(step, "valid", answer=ACCOUNTS)
    nothing("tool request not settled")
    assert stage.ask("settle_run", goal) == {"outcome": "measured"}
    nothing("tool request without the first decision")


# ---------------------------------------------------------------------------
# S04-SEC-13: the state changes between the decision and the effect
# ---------------------------------------------------------------------------
@sec(13)
@pytest.mark.parametrize("tool", [ACCOUNTS, SUMMARY], ids=["accounts", "summary"])
@pytest.mark.parametrize("change", ["paused", "cancelled", "suspended", "role-removed", "paused_budget", "quarantined", "overdue"])
def test_a_change_after_the_decision_stops_the_tool(stage, change, tool) -> None:
    """N4-09: allowed, then changed and committed, then executed: the tool does not run, one ``pre_dispatch`` deny is recorded, and nothing
    else is written."""
    goal = stage.tool_due(tool, requested_roles=["business_owner"])
    if change == "suspended":
        stage.db.sql(f"UPDATE tenants SET status = 'suspended' WHERE id = '{TA}';")
    elif change == "role-removed":
        stage.set_goal(goal, requested_roles=[])
    elif change == "quarantined":
        stage.quarantine(goal)
    elif change == "overdue":
        stage.set_goal(goal, deadline=days_ago(0, 1))
    else:
        stage.set_goal(goal, status=change, interrupted_status=None if change == "cancelled" else "running")
    before = stage.image()
    answer = stage.ask("run_tool", goal)
    assert answer["outcome"] in ("tool_denied", "stale", "tenant_not_active", "held"), answer
    reason = "not_permitted" if change == "role-removed" else "goal_not_active"
    assert stage.decisions(goal) == [REQUESTED, ("task:1:1", 1, "pre_dispatch", "deny", reason)]
    after = stage.image()
    assert {t for t in after if after[t] != before[t]} == {"policy_decisions"} and stage.tools(goal) == []
    with stage.no_effect():
        stage.ask("run_tool", goal)


@sec(13)
def test_a_suspension_that_is_committed_first_wins(stage) -> None:
    """SR-122: the suspension is written but not committed when the tool starts. The tool waits for it, and then does not run."""
    goal = stage.tool_due()
    suspend = threading.Thread(target=stage.db.sql, args=(
        f"BEGIN; UPDATE tenants SET status = 'suspended' WHERE id = '{TA}'; SELECT pg_sleep(2); COMMIT;",))
    suspend.start()
    try:
        # everybody sees the locks: a transaction that has written to ``tenants``
        waiting = ("SELECT count(*) FROM pg_locks t JOIN pg_locks x USING (pid) WHERE t.relation = 'tenants'::regclass "
                   "AND t.mode = 'RowExclusiveLock' AND x.locktype = 'transactionid' AND x.mode = 'ExclusiveLock' AND x.granted")
        end = time.monotonic() + 10
        while not stage.one(waiting):
            assert time.monotonic() < end, "the suspension did not start"
            time.sleep(0.02)
        asked = time.monotonic()
        assert stage.ask("run_tool", goal)["outcome"] in ("tenant_not_active", "tool_denied")
        assert time.monotonic() - asked > 1, "the tool did not wait for the suspension"
    finally:
        suspend.join()
    assert stage.tools(goal) == [] and stage.decisions(goal)[-1][2:] == ("pre_dispatch", "deny", "goal_not_active")
