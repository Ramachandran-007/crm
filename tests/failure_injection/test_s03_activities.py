"""The four activities of S03, asked one by one (S03_SECURITY_TEST_LIST.md rows S03-SEC-10 to -12, -14 to -17 and -20).

``Temporal.activity`` starts a workflow of the test under any ID and asks the real activity worker for one activity. That is what
everybody who reaches Temporal can do, so it is also the test of "the input is not trusted" (design section 4.4). A goal in a state
that S03 does not write is made with operator SQL in a throwaway database. ``synthetic_step`` is still there for the workflows of S03 that are
open at the upgrade; a new workflow never asks for it. The activities of S04 are in the ``test_s04_*`` files.
"""

from __future__ import annotations

import json
import math
import shlex
import sys
import time
import uuid
from pathlib import Path

import pytest

from security._proc import RUN_ENV
from security._relay import CLOCK
from security._s02 import applied, command_body
from security._s03 import ACTIVITY, FAULT, READ_INTERVAL, RELAY, TC, USED, WORKFLOW, settle, work
from security._s04_stage import AGENT, S04_ENV, AgentStage
from security._scratch import TA, TB
from security._temporal import goal_ref, until, workflow_id

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.requires_env(*S04_ENV, *RUN_ENV)]
EFFECTS = {"start_planning": {"row_version": 1}, "synthetic_step": {"step": 1}, "fail_goal": {"row_version": 1}}
# state -> interrupted_status, which the schema asks for in three of them
STATES = {"accepted": None, "planning": None, "awaiting_approval": None, "running": None, "completed": None, "failed": None,
          "cancelled": None, "paused": "planning", "paused_budget": "planning", "blocked": "planning"}
ENDED_BY_DEADLINE = ("accepted", "planning", "paused", "running", "blocked")  # D-56; the last two with D-65 (S04)
KEEP_REFUSED = """
import contextlib, revenueos_orchestrator.activities as a
real = a.tenant_transaction
@contextlib.contextmanager
def commits(engine, tenant):
    refused = None
    with real(engine, tenant) as conn:
        try:
            yield conn
        except a._RefusedError as r:
            refused = r
    if refused is not None:
        raise refused
a.tenant_transaction = commits
"""


def sec(n: int):
    return getattr(pytest.mark, f"S03_SEC_{n:02d}")


def _ask(stage: AgentStage, goal, name: str, *, tenant: uuid.UUID = TA, under: str = "", **more) -> str | dict:
    """The answer, or the type of the error. No answer of these tests may need a second attempt."""
    answer, attempts = stage.temporal.activity(under or workflow_id(tenant, goal), name, goal_ref(tenant, goal) | more)
    assert attempts == 1, (name, answer, attempts)
    return answer


def _outcome(answer: str | dict) -> str:
    return answer["outcome"] if isinstance(answer, dict) else answer


def _in_every_state(stage: AgentStage) -> dict[str, str]:
    goals = dict(zip(STATES, stage.goals_of(*[TA] * len(STATES)), strict=True))
    for status, goal in goals.items():
        stage.set_goal(goal, status=status, interrupted_status=STATES[status])
    stage.by_the_operator.add("a goal in running without a plan")
    return goals


@sec(10)
def test_a_refused_operation_leaves_no_key(stage: AgentStage) -> None:
    stage.tenant(TC)
    fresh, planned, overdue, cancelled, suspended = stage.goals_of(TA, TA, TA, TA, TC)
    stage.set_goal(cancelled, status="cancelled", deadline="-1 minute")
    stage.db.sql(f"UPDATE tenants SET status = 'suspended' WHERE id = '{TC}';")
    stage.set_goal(suspended, deadline="-1 minute")  # overdue: the tenant's state comes first (D-54)
    worker = stage.start(ACTIVITY)
    for goal in (planned, overdue):
        assert _outcome(_ask(stage, goal, "start_planning", row_version=1)) == "applied"
    stage.set_goal(overdue, deadline="-1 minute")
    with stage.no_effect():
        for version in (1, 3):  # the deadline has passed, so only the version refuses this
            assert _outcome(_ask(stage, overdue, "fail_goal", row_version=version)) == "stale", version
        assert _outcome(_ask(stage, planned, "start_planning", row_version=1)) == "repeated"
        for name, version in (("start_planning", 2), ("start_planning", 7), ("fail_goal", 1), ("fail_goal", 2)):
            assert _outcome(_ask(stage, planned, name, row_version=version)) == "stale", (name, version)
        assert _outcome(_ask(stage, fresh, "start_planning", row_version=2)) == "stale"
        assert _outcome(_ask(stage, fresh, "fail_goal", row_version=1)) == "stale", "failed before the deadline"
        assert _outcome(_ask(stage, cancelled, "fail_goal", row_version=1)) == "stale"
        absent = uuid.uuid4()
        for name, more in EFFECTS.items():
            assert _outcome(_ask(stage, suspended, name, tenant=TC, **more)) == "tenant_not_active", name
            assert _ask(stage, absent, name, **more) == {"outcome": "goal_not_found", "status": None, "row_version": None, "seconds_left": None}
    stage.end(worker, how="stop")
    # mutation: a refused transaction is committed. The key stays, and the image above would differ
    stage.start(ACTIVITY, change=KEEP_REFUSED)
    assert _outcome(_ask(stage, fresh, "start_planning", row_version=2)) == "stale"
    assert stage.ops(fresh) == ["planning:2"], "the check above does not see the mutation"


@sec(9)
def test_the_key_is_what_makes_a_second_run_harmless(stage: AgentStage) -> None:
    """MUT of row 09: without ``ON CONFLICT DO NOTHING`` the second run of each activity ends with an error instead of ``repeated``."""
    planned, overdue = stage.goals_of(TA, TA)
    stage.set_goal(overdue, deadline="-1 minute")
    stage.start(ACTIVITY, change="import revenueos_orchestrator.activities as a; from sqlalchemy import text\n"
                                 "old = str(a._OPERATION_SQL.text); new = old.replace('ON CONFLICT DO NOTHING', '')\n"
                                 "assert new != old; a._OPERATION_SQL = text(new)")
    for goal, name in ((planned, "start_planning"), (planned, "synthetic_step"), (overdue, "fail_goal")):
        under, argument = stage.workflow(goal), goal_ref(TA, goal) | EFFECTS[name]
        assert _outcome(stage.temporal.activity(under, name, argument)[0]) == "applied", name
        assert stage.temporal.activity(under, name, argument, attempts=1) == ("IntegrityError", 1), "row 09 would not see the mutation"


@sec(11)
def test_no_activity_crosses_tenants(stage: AgentStage) -> None:
    goal, _ = stage.goals_of(TA, TB)
    stage.start(ACTIVITY)
    with stage.no_effect():
        for name, more in ({"read_goal": {}} | EFFECTS).items():
            assert _outcome(_ask(stage, goal, name, tenant=TB, **more)) == "goal_not_found", name
            assert _ask(stage, goal, name, tenant=TB, under=workflow_id(TA, goal), **more) == "not_this_goal", name
    assert _outcome(_ask(stage, goal, "read_goal")) == "read"  # control: its own tenant


@sec(12)
def test_a_workflow_id_that_does_not_match_does_nothing(stage: AgentStage) -> None:
    goal, other = stage.goals_of(TA, TA)
    stage.start(ACTIVITY)
    with stage.no_effect():
        for name, more in ({"read_goal": {}} | EFFECTS).items():
            for under in (workflow_id(TA, goal), "qa-any", f"goal/{TA}", workflow_id(TA, other).upper()):
                assert _ask(stage, other, name, under=under, **more) == "not_this_goal", (name, under)


@sec(14)
def test_a_suspended_tenants_goals_do_nothing(stage: AgentStage) -> None:
    """D-54: also no ``failed``. The events are still delivered. After activation everything goes on by itself."""
    stage.tenant(TC)
    accepted, planning, overdue = goals = stage.goals_of(TC, TC, TC)
    stage.set_goal(planning, status="planning")
    stage.set_goal(overdue, deadline="-1 minute")
    stage.db.sql(f"UPDATE tenants SET status = 'suspended' WHERE id = '{TC}';")
    before = {g: stage.state(g) for g in goals}
    stage.fleet(**{READ_INTERVAL: 1000})
    until(stage.delivered, 30, "the events of the suspended tenant are delivered")
    stage.inbox_is_exact()
    until(lambda: all([n for n, *_ in stage.temporal.activities(stage.workflow(g))].count("read_goal") >= 3 for g in goals), 30, "three reads of each goal")
    assert {g: stage.state(g) for g in goals} == before and not any(stage.ops(g) for g in goals)
    asked = {(name, answer["outcome"]) for g in goals for name, _, _, answer in stage.temporal.activities(stage.workflow(g)) if answer}
    # S04: the money of an open call is settled in every state of the tenant, and here is none
    assert asked == {("read_goal", "tenant_not_active"), ("settle_run", "nothing_open")}
    stage.db.sql(f"UPDATE tenants SET status = 'active' WHERE id = '{TC}';")
    stage.wait_planned(accepted, planning)
    until(lambda: stage.state(overdue) == ("failed", 2), 30, "the overdue goal fails now")


@sec(14)
def test_a_suspension_before_the_transaction_stops_the_effect(stage: AgentStage) -> None:
    """The use of the plan is held before its transaction (12 s, beyond start-to-close). The suspension is committed in between: the paid
    answer stays unused, and no plan is stored."""
    stage.tenant(TC)
    goal, = stage.goals_of(TC)
    stage.fleet(RELAY, WORKFLOW, AGENT)
    stage.start(ACTIVITY, **{FAULT: "use_run_hold_before_transaction"})
    until(lambda: stage.temporal.runs(stage.workflow(goal)) and stage.temporal.running(stage.workflow(goal)) == [("use_run", 1)],
          30, "the held use of the plan")
    assert stage.state(goal) == ("planning", 2)
    stage.db.sql(f"UPDATE tenants SET status = 'suspended' WHERE id = '{TC}';")
    settle(14)  # the held attempt and the one after it
    assert (stage.ops(goal), stage.state(goal)) == (["planning:1"], ("planning", 2))
    assert [r[0] for r in stage.calls(goal)] == ["plan"], "another call was reserved"


@sec(15)
@sec(16)
def test_effects_only_from_their_own_state(stage: AgentStage) -> None:
    goals = _in_every_state(stage)
    with stage.api() as cast:
        again = stage.goal(cast)
        applied(cast.own.send(again, command_body("pause", 1)), status="paused", version=2)
        applied(cast.own.send(again, command_body("resume", 2)), status="accepted", version=3)
    stage.start(ACTIVITY)
    with stage.no_effect():
        for status, goal in goals.items():
            if status != "planning":
                assert _outcome(_ask(stage, goal, "synthetic_step", step=1)) == "stale", status
            if status != "accepted":
                assert _outcome(_ask(stage, goal, "start_planning", row_version=1)) == "stale", status
        assert _outcome(_ask(stage, goals["accepted"], "start_planning", row_version=2)) == "stale"
        for version in (1, 2, 4):  # accepted again after a pause: older and newer versions than its 3
            assert _outcome(_ask(stage, again, "start_planning", row_version=version)) == "stale", version
    assert _ask(stage, goals["accepted"], "start_planning", row_version=1).items() >= {
        "outcome": "applied", "status": "planning", "row_version": 2}.items()
    assert (stage.state(goals["accepted"]), stage.events(goals["accepted"])) == (("planning", 2), ["goal.created", "goal.planning_started"])
    assert _outcome(_ask(stage, goals["planning"], "synthetic_step", step=1)) == "applied" and stage.ops(goals["planning"]) == ["step:1"]
    assert stage.state(goals["planning"]) == ("planning", 1), "a step changed its goal"


@sec(17)
@sec(20)
def test_only_an_open_goal_fails_and_only_by_its_deadline(stage: AgentStage) -> None:
    goals = _in_every_state(stage)
    stage.start(ACTIVITY)
    with stage.no_effect():
        for status in ENDED_BY_DEADLINE:
            assert _outcome(_ask(stage, goals[status], "fail_goal", row_version=1)) == "stale", (status, "before its deadline")
    for goal in goals.values():
        stage.set_goal(goal, deadline="-1 second")
    for status, goal in goals.items():
        before = stage.image()
        answer = _outcome(_ask(stage, goal, "fail_goal", row_version=1))
        if status not in ENDED_BY_DEADLINE:
            assert (answer, stage.image()) == ("stale", before), status
            continue
        assert (answer, stage.state(goal), stage.ops(goal)) == ("applied", ("failed", 2), ["failed:1"]), status
        # row 20: the fields of a system event, and no audit row
        created, failed = stage.db.sql(
            "SELECT id, correlation_id, actor_type, actor_id, coalesce(causation_id::text, ''), coalesce(trace_id, ''), "
            f"occurred_at BETWEEN now() - interval '1 minute' AND now() FROM domain_events WHERE aggregate_id = '{goal}' ORDER BY aggregate_version")
        assert failed[1:] == [created[1], "system", "goal-workflow", created[0], "", "t"], failed
        payload = json.loads(stage.db.one(f"SELECT payload FROM domain_events WHERE id = '{failed[0]}'"))
        assert payload == {"goal_id": goal, "from_status": status, "to_status": "failed", "reason_code": "deadline_passed"}
        assert stage.db.one(f"SELECT count(*) FROM audit_log WHERE goal_id = '{goal}' AND actor_type <> 'human'") == "0"
    stage.consistent("a state that no stage up to S04 writes", "a goal's versions have a gap, or do not end at row_version")


# The mutation of row 18: a goal that was paused in ``accepted`` goes on in ``planning``, as if a workflow had planned it.
_RESUMES_TO_PLANNING = """
import dataclasses, sys
import revenueos_api.store as store
from revenueos_api.cli import main
decide = store.decide_goal_command
def mutated(*args, **kwargs):
    d = decide(*args, **kwargs)
    return dataclasses.replace(d, to_status=type(d.to_status)("planning")) if d.to_status == "accepted" and d.from_status == "paused" else d
store.decide_goal_command = mutated
sys.exit(main())
"""


@sec(18)
def test_a_goal_paused_before_its_plan_is_planned_after_the_resume(stage: AgentStage, monkeypatch) -> None:
    """D-55, over the API: no worker runs until the goal is resumed. Then planning starts exactly once. ``consistent`` checks the states of all
    goals and events; the other states of a pause are in ``test_s02_transitions.py`` (S02-SEC-31, -34)."""
    def resumed() -> str:
        with stage.api() as cast:
            goal = stage.goal(cast)
            applied(cast.own.send(goal, command_body("pause", 1)), status="paused", version=2)
            assert cast.own.send(goal, command_body("resume", 2)).status_code == 200
        return goal

    goal = resumed()
    assert (stage.state(goal), stage.ops(goal)) == (("accepted", 3), [])
    stage.fleet()
    stage.wait_planned(goal)
    assert stage.ops(goal) == work(3) and stage.state(goal) == ("running", 5)
    assert stage.events(goal) == ["goal.created", "goal.paused", "goal.resumed", "goal.planning_started", "goal.plan_accepted"]
    stage.consistent()
    stage.end_all(how="stop")
    monkeypatch.setenv("REVENUEOS_API_RUN_CMD", shlex.join([sys.executable, "-c", _RESUMES_TO_PLANNING]))
    assert stage.state(resumed()) == ("planning", 3), "the first check would not see the mutation"


@sec(17)
def test_seconds_left_is_rounded_up_on_database_time(stage: AgentStage) -> None:
    """The database is asked for its time before and after. Where both give the same rounded value, the answer must be that one."""
    goal, = stage.goals_of(TA)
    stage.start(ACTIVITY)
    conn = stage.db.connect("app")
    seen = set()
    try:
        def left() -> float:
            return float(conn.execute("SELECT extract(epoch FROM %s::timestamptz - clock_timestamp())", (deadline,)).fetchone()[0])

        end = time.monotonic() + 90
        while not {0, 1} <= seen:
            assert time.monotonic() < end, seen
            for offset in ("0.3", "0.6", "0.9", "1.2", "-0.1", "-0.4"):
                stage.set_goal(goal, deadline=f"{offset} seconds")
                deadline = stage.db.one(f"SELECT deadline FROM goals WHERE id = '{goal}'")
                most = left()
                answer = _ask(stage, goal, "read_goal")
                least = left()
                assert math.ceil(least) <= answer["seconds_left"] <= math.ceil(most), (offset, least, answer, most)
                if math.ceil(least) == math.ceil(most) and not float(least).is_integer():
                    seen.add(math.ceil(most))
    finally:
        conn.close()


@sec(17)
def test_the_worker_hosts_clock_decides_nothing(stage: AgentStage, tmp_path: Path) -> None:
    """All three workers one day ahead. A goal due in an hour is worked on and stays; when its deadline passes in the database, it fails."""
    (tmp_path / "sitecustomize.py").write_text(CLOCK.format(shift=86400), encoding="utf-8")
    goal, = stage.goals_of(TA)
    stage.set_goal(goal, deadline="1 hour")
    stage.start(RELAY)
    stage.fleet(WORKFLOW, ACTIVITY, AGENT, PYTHONPATH=tmp_path, **{READ_INTERVAL: 1000})
    stage.wait_planned(goal)
    settle(3)
    assert stage.state(goal) == ("running", 3)
    stage.set_goal(goal, deadline="2 seconds")
    until(lambda: stage.state(goal) == ("failed", 4), 30, "failed by the deadline")
    assert set(USED) <= set(stage.ops(goal))
    stage.consistent()  # row 20: the times of all three system events are the database's


@sec(17)
def test_the_two_mutations_of_the_deadline_rule(stage: AgentStage) -> None:
    early, paused = stage.goals_of(TA, TA)
    stage.set_goal(early, deadline="1 hour")
    stage.set_goal(paused, status="paused", interrupted_status="planning", deadline="-1 second")
    # the worker's own clock, here a day ahead, in place of the database's
    clock = stage.start(ACTIVITY, change="import revenueos_persistence.effect_guard as g; from sqlalchemy import text\n"
                                         "old = str(g._AFTER_LOCKS_SQL.text); new = old.replace('clock_timestamp()', \"(clock_timestamp() + interval '1 day')\")\n"
                                         "assert new != old; g._AFTER_LOCKS_SQL = text(new)")
    assert _outcome(_ask(stage, early, "fail_goal", row_version=1)) == "applied", "the checks above do not see the mutation"
    stage.end(clock, how="stop")
    stage.start(ACTIVITY, change="import revenueos_orchestrator.activities as a; old = a.system_event_allowed_from\n"
                                 "a.system_event_allowed_from = lambda event, status: status != 'paused' and old(event, status)")
    assert _outcome(_ask(stage, paused, "fail_goal", row_version=1)) == "stale", "the checks above do not see the mutation"
