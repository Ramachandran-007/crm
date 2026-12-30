"""S03 kill tests W1 to W6 and W8 to W12: S03-SEC-09, -13, -25, -26, -27, -28, -32, -35, -37, -40, -53, -54. EXIT.

Real processes, real PostgreSQL and a real Temporal dev server (S03_WORKFLOW_DESIGN section 12.1). A kill is SIGKILL, by the
process itself at a fixed point (profile ``test`` only) or from outside. Every test ends with the checks of ``Stage.close``.
W7 (replay) is a test without a server and lies with the history files.
"""

from __future__ import annotations

import os
import random
import signal
import time
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor

import httpx
import pytest

from security._proc import RUN_ENV
from security._relay import KILLED, Run
from security._s02 import Commands, applied, command_body
from security._s03 import (
    ACTIVITY, CLEAN, FAULT, FINDINGS, MONITOR, MONITOR_LIMIT, OPEN, PARK, READ_INTERVAL, REFUSAL_WAIT, RELAY, S03_ENV, STEPS, TC, WORKFLOW,
    Stage, findings, kinds, settle,
)
from security._scratch import TA, TB, scratch_cluster
from security._temporal import Temporal, until

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.requires_env(*S03_ENV, *RUN_ENV)]
EFFECTS = ("start_planning", "synthetic_step", "fail_goal")
KEY = {"start_planning": "planning:1", "synthetic_step": "step:1", "fail_goal": "failed:1"}
SLOW = {FAULT: "synthetic_step_slow"}  # each step holds its transaction for 2 s, so there is time to act in between
LEASE = "REVENUEOS_RELAY_TEST_LEASE_MS"


def sec(n: int):
    return getattr(pytest.mark, f"S03_SEC_{n:02d}")


def _first_step(stage: Stage, goal: str) -> None:
    until(lambda: "step:1" in stage.ops(goal), 30, "the first step")


# ---------------------------------------------------------------------------
# W1, W3: the activity worker dies around its transaction
# ---------------------------------------------------------------------------
@sec(9)
@pytest.mark.parametrize("moment", ["before_transaction", "before_commit", "after_commit"])
@pytest.mark.parametrize("activity", EFFECTS)
def test_w1_w3_a_killed_activity_has_one_effect(stage: Stage, activity: str, moment: str) -> None:
    """W1 (no commit) and W3 (commit, no answer): the second attempt applies it, or finds its key."""
    [goal] = stage.goals_of(TA)
    if activity == "fail_goal":
        stage.set_goal(goal, deadline="-1 second")
    stage.fleet(RELAY, WORKFLOW)
    doomed = stage.start(ACTIVITY, **{FAULT: f"{activity}_kill_{moment}"})
    assert stage.end(doomed).rc == KILLED
    committed = moment == "after_commit"
    assert (KEY[activity] in stage.ops(goal)) is committed
    stage.start(ACTIVITY)
    if activity == "fail_goal":
        until(lambda: stage.state(goal) == ("failed", 2), 60, "failed")
        assert stage.ops(goal) == ["failed:1"] and stage.events(goal) == ["goal.created", "goal.failed"]
    else:
        stage.wait_planned(goal)
        assert stage.ops(goal) == ["planning:1", *STEPS] and stage.events(goal) == ["goal.created", "goal.planning_started"]
    stage.consistent()
    until(lambda: all(answer for *_, answer in stage.temporal.activities(stage.workflow(goal))), 60, "the answer of the second attempt")
    again = [(name, seen, answer["outcome"]) for name, _, seen, answer in stage.temporal.activities(stage.workflow(goal)) if seen > 1]
    assert again == [(activity, 2, "repeated" if committed else "applied")]


# ---------------------------------------------------------------------------
# W2, W4, W4b: the workflow worker, the server, the server with its data
# ---------------------------------------------------------------------------
@sec(54)
def test_w2_a_new_workflow_worker_repeats_no_step(stage: Stage) -> None:
    """W2: killed while the steps run. After the restart every step has attempt 1, and none was asked for twice."""
    [goal] = stage.goals_of(TA)
    stage.fleet(RELAY, WORKFLOW)
    stage.start(ACTIVITY, **SLOW)
    _first_step(stage, goal)
    stage.end_all(WORKFLOW)
    settle(3)  # the running step ends without a workflow worker
    assert "step:3" not in stage.ops(goal), "the steps were over before the kill"
    stage.start(WORKFLOW)
    stage.wait_planned(goal)
    steps = [(a["step"], seen, answer["outcome"]) for name, a, seen, answer in stage.temporal.activities(stage.workflow(goal))
             if name == "synthetic_step"]
    assert steps == [(n, 1, "applied") for n in (1, 2, 3)]
    assert len(stage.temporal.runs(stage.workflow(goal))) == 1
    stage.consistent()


@sec(53)
def test_w4_the_server_comes_back_with_its_data(stage: Stage) -> None:
    [goal] = stage.goals_of(TA)
    stage.fleet(RELAY, WORKFLOW)
    stage.start(ACTIVITY, **SLOW)
    _first_step(stage, goal)
    runs = stage.temporal.runs(stage.workflow(goal))
    with stage.temporal.stopped("killed"):
        settle(3)
    stage.wait_planned(goal)
    assert stage.temporal.runs(stage.workflow(goal)) == runs and len(runs) == 1
    stage.consistent()


@sec(40)
def test_w4b_the_server_loses_everything(stage: Stage) -> None:
    """W4b: every open goal gets exactly one workflow from the monitor, and nothing that was done is done again."""
    goals = stage.goals_of(TA, TB, TA)
    stage.fleet(RELAY, WORKFLOW)
    stage.start(ACTIVITY, **SLOW)
    for goal in goals:
        _first_step(stage, goal)
    stage.end_all()
    stage.lose_everything()
    before = {g: stage.ops(g) for g in goals}
    assert stage.temporal.open_workflows() == {}
    assert stage.once(MONITOR, rc=CLEAN).records, "default limits: these goals are younger than 5 minutes"
    assert stage.temporal.open_workflows() == {}
    report = stage.once(MONITOR, rc=FINDINGS, **{MONITOR_LIMIT: 10})
    assert {(f, i) for f, i in findings(report) if f == "missing_workflow"} == {("missing_workflow", g) for g in goals}
    stage.match()
    first = {i: r for i, (r, _, _) in stage.temporal.open_workflows().items()}
    stage.once(MONITOR, **{MONITOR_LIMIT: 10})
    assert {i: r for i, (r, _, _) in stage.temporal.open_workflows().items()} == first, "the next round started another one"
    stage.fleet()
    stage.wait_planned(*goals)
    assert all(stage.ops(g)[:len(before[g])] == before[g] for g in goals)
    stage.consistent()
    until(stage.delivered)
    settle(1)
    stage.once(MONITOR, rc=CLEAN, **{MONITOR_LIMIT: 1000})


@sec(40)
def test_w12_the_monitor_dies_between_describe_and_start(stage: Stage) -> None:
    goals = stage.goals_of(TA, TB)
    stage.once(RELAY, rc=0)
    stage.lose_everything()
    assert stage.once(MONITOR, **{MONITOR_LIMIT: 10, FAULT: "monitor_kill_before_start"}).rc == KILLED
    assert stage.temporal.open_workflows() == {}
    assert "missing_workflow" in kinds(stage.once(MONITOR, rc=FINDINGS, **{MONITOR_LIMIT: 10}))
    stage.match()
    assert all(len(stage.temporal.runs(stage.workflow(g))) == 1 for g in goals)


# ---------------------------------------------------------------------------
# W5: the relay dies between the parts
# ---------------------------------------------------------------------------
@sec(35)
@pytest.mark.parametrize(("point", "receipts", "signals"),
                         [("relay_kill_after_signal", 0, 2), ("consumer_kill_before_commit", 0, 2), ("relay_kill_after_deliver", 1, 1)])
def test_w5_relay_killed_between_the_parts(stage: Stage, point: str, receipts: int, signals: int) -> None:
    [goal] = stage.goals_of(TA)
    assert stage.once(RELAY, **{FAULT: point}).rc == KILLED
    assert sum(stage.inbox().values()) == receipts and not stage.delivered()
    runs = stage.temporal.runs(stage.workflow(goal))
    stage.end_leases()
    stage.once(RELAY, rc=0)
    assert stage.delivered()
    stage.inbox_is_exact()
    assert stage.temporal.runs(stage.workflow(goal)) == runs and len(runs) == 1
    seen = [e for e in stage.temporal.history(stage.workflow(goal)) if e.HasField("workflow_execution_signaled_event_attributes")]
    assert len(seen) == signals
    stage.fleet(WORKFLOW, ACTIVITY)
    stage.wait_planned(goal)
    stage.consistent()


# ---------------------------------------------------------------------------
# W6: a command without its signal; two attempts of one step
# ---------------------------------------------------------------------------
@sec(26)
@sec(13)
@pytest.mark.parametrize("command", ["pause", "cancel"])
def test_w6_a_committed_command_stops_the_next_effect(stage: Stage, command: str) -> None:
    """W6: no relay runs, so no signal arrives. The command waits for the running step, and no step comes after it. The lost
    resume is found by the periodic read (5 s here, one hour by default)."""
    [goal] = stage.goals_of(TA)
    stage.once(RELAY, rc=0)
    stage.start(WORKFLOW, **{READ_INTERVAL: 5000})
    stage.start(ACTIVITY, **SLOW)
    _first_step(stage, goal)
    with stage.api() as cast:
        applied(cast.own.send(goal, command_body(command, 2)), status="paused" if command == "pause" else "cancelled", version=3)
        done = stage.ops(goal)
        assert "step:3" not in done, "the steps were over before the command"
        settle(8)
        assert stage.ops(goal) == done and stage.state(goal)[1] == 3
        late = stage.db.sql(f"SELECT o.operation_key FROM goal_operations o JOIN domain_events d ON d.aggregate_id = o.goal_id "
                            f"AND d.aggregate_version = 3 WHERE o.goal_id = '{goal}' AND o.created_at > d.occurred_at + interval '2.5 seconds'")
        assert late == [], "an operation began after the command"
        refused = [answer["outcome"] for name, _, _, answer in stage.temporal.activities(stage.workflow(goal)) if name == "synthetic_step"]
        assert refused == ["applied"] * (len(refused) - 1) + ["stale"], refused
        if command == "cancel":
            assert stage.temporal.status(stage.workflow(goal)) == "COMPLETED"
        else:
            applied(cast.own.send(goal, command_body("resume", 3)), status="planning", version=4)
            stage.wait_planned(goal, timeout=30)
            assert stage.ops(goal) == ["planning:1", *STEPS]
    stage.consistent()


@sec(13)
def test_a_late_attempt_finds_the_key(stage: Stage) -> None:
    """Two activity workers. One attempt sleeps 12 s before its transaction, longer than start-to-close, so the server asks
    for a second one, which is applied first. The answer of the late attempt is lost, so a trigger of the test counts who tried:
    it fires before the key is compared, and its row stays only if that transaction commits."""
    stage.db.sql("CREATE TABLE public.qa_tries (key text); CREATE FUNCTION public.qa_note() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER "
                 "SET search_path = pg_catalog AS $$ BEGIN INSERT INTO public.qa_tries VALUES (NEW.operation_key); RETURN NEW; END $$; "
                 "CREATE TRIGGER qa_note BEFORE INSERT ON goal_operations FOR EACH ROW EXECUTE FUNCTION public.qa_note();")
    [goal] = stage.goals_of(TA)
    stage.fleet(RELAY, WORKFLOW)
    held = stage.start(ACTIVITY, **{FAULT: "synthetic_step_hold_before_transaction"})
    until(lambda: stage.temporal.runs(stage.workflow(goal)) and stage.temporal.running(stage.workflow(goal)) == [("synthetic_step", 1)],
          30, "the held attempt")
    stage.start(ACTIVITY)
    stage.wait_planned(goal)
    tries = "SELECT count(*) FROM public.qa_tries WHERE key = 'step:1'"
    until(lambda: stage.db.one(tries) == "2", 20, "the held attempt has reached its transaction, and committed")
    assert stage.end(held, how="stop").rc == 0
    assert stage.ops(goal) == ["planning:1", *STEPS]
    first = next((seen, answer["outcome"]) for name, _, seen, answer in stage.temporal.activities(stage.workflow(goal)) if name == "synthetic_step")
    assert first == (2, "applied")
    stage.consistent()


# ---------------------------------------------------------------------------
# S03-SEC-27, -28: somebody else resets, cancels or terminates the workflow
# ---------------------------------------------------------------------------
@sec(27)
def test_a_reset_repeats_no_effect(stage: Stage) -> None:
    [goal] = stage.goals_of(TA)
    stage.fleet()
    stage.wait_planned(goal)
    until(stage.delivered)
    settle(2)
    identifier = stage.workflow(goal)
    with stage.no_effect():
        stage.temporal.forged = True
        stage.temporal.cli("workflow", "reset", "--workflow-id", identifier, "--type", "FirstWorkflowTask", "--reason", "sec-s03")
        until(lambda: len(stage.temporal.runs(identifier)) == 2 and
              sum(answer is not None and name == "synthetic_step" for name, _, _, answer in stage.temporal.activities(identifier)) == 3, 60)
        outcomes = Counter(answer["outcome"] for name, _, _, answer in stage.temporal.activities(identifier) if name != "read_goal")
        assert set(outcomes) == {"repeated"} and outcomes["repeated"] >= 3
    stage.match()


@sec(28)
@pytest.mark.parametrize("how", ["cancel", "terminate"])
def test_an_outside_stop_loses_no_goal(stage: Stage, how: str) -> None:
    [goal] = stage.goals_of(TA)
    stage.fleet(RELAY, WORKFLOW)
    stage.start(ACTIVITY, **SLOW)
    _first_step(stage, goal)
    identifier = stage.workflow(goal)
    getattr(stage.temporal, how)(identifier)
    until(lambda: stage.temporal.status(identifier) == ("CANCELED" if how == "cancel" else "TERMINATED"), 30, "the run has ended")
    until(stage.delivered)
    report = stage.once(MONITOR, rc=FINDINGS, **{MONITOR_LIMIT: 10})
    assert ("missing_workflow", goal) in findings(report)
    assert stage.temporal.status(identifier) == "RUNNING" and len(stage.temporal.runs(identifier)) == 2
    stage.wait_planned(goal)
    assert stage.ops(goal) == ["planning:1", *STEPS] and stage.state(goal) == ("planning", 2)
    stage.consistent()


# ---------------------------------------------------------------------------
# W9: an outage longer than eight attempts
# ---------------------------------------------------------------------------
@sec(32)
@pytest.mark.parametrize("what", ["frozen", "killed", "database"])
def test_w9_an_outage_quarantines_nothing(stage: Stage, what: str) -> None:
    """W9 (SR-103). With waits of 1 s, eight counted attempts would take 8 s (killed) or 40 s (frozen, 4 s per call)."""
    waits = {"REVENUEOS_RELAY_BACKOFF_BASE_S": 1, "REVENUEOS_RELAY_BACKOFF_CAP_S": 1}
    stage.fleet(WORKFLOW, ACTIVITY)
    with stage.api() as cast:
        goals = [stage.goal(cast, t) for t in (TA, TB, TA)]
        if what == "database":  # away before a claim: the events become due during the second outage
            stage.db.sql("UPDATE outbox_events SET next_attempt_at = now() + interval '20 seconds';")
            due = time.time() + 20
            stage.db.scratch.ok("pg-kill")
            stage.start(RELAY, REVENUEOS_DB_STARTUP_WAIT_S=60, **waits)
            settle(3)
            stage.db.scratch.ok("pg-start")
            until(lambda: '"startup"' in stage.running[-1][1].read("out"), 30)
            stage.db.scratch.ok("pg-kill")
            assert time.time() < due - 1, "this computer was too slow: the events may have been claimed"
            settle(due + 10 - time.time())
            stage.db.scratch.ok("pg-start")
        else:
            with stage.temporal.stopped(what):
                stage.start(RELAY, **waits)
                settle(5)
                goals += [stage.goal(cast, t) for t in (TB, TA)]  # the API does not need Temporal
                assert cast.own.events(goals[-1]).status_code == 200
                settle(45 if what == "frozen" else 20)
                q = stage.queue().values()
                assert {(e.published, e.attempts, e.quarantine) for e in q if not e.leased} <= {(False, 0, "")} and len(q) == 5, [vars(e) for e in q]
        event = "db_unavailable" if what == "database" else "temporal_unavailable"
        pauses = [r["wait_ms"] for r in stage.records(RELAY) if r["event"] == event]
        assert len(pauses) >= 3 and pauses == sorted(pauses) and all(1000 <= p <= 60_000 for p in pauses), pauses
        stage.wait_planned(*goals, timeout=120)
    until(stage.delivered, 90)
    # a claimed batch that loses the database is in ``test_the_database_lost_during_a_delivery_costs_one_attempt``
    assert {e.attempts for e in stage.queue().values()} == {1}, "an outage used up an attempt"
    stage.inbox_is_exact()
    stage.consistent()
    stage.match()


# The SDK's worker first asks the server for the namespace. This holds each start for 3 s before that question.
HELD_START = """
import time, temporalio.worker as w
make = w.Worker.__init__
def held(self, *args, **options):
    make(self, *args, **options)
    print('{"event":"startup","mode":"held"}', flush=True)
    time.sleep(3)
w.Worker.__init__ = held
"""


@sec(32)
@pytest.mark.parametrize(("worker", "what", "seconds"), [(ACTIVITY, "frozen", 40), (WORKFLOW, "killed", 20)])
def test_w9_an_outage_while_a_worker_starts(stage: Stage, worker: str, what: str, seconds: int) -> None:
    """The server goes away after the worker has connected and before its first question is answered. The SDK gives up after 30 s
    (frozen) or about 10 s (killed) and ends its worker; the process must wait and go on by itself."""
    [goal] = stage.goals_of(TA)
    stage.once(RELAY, rc=0)
    stage.start(WORKFLOW if worker == ACTIVITY else ACTIVITY)
    starting = stage.start(worker, change=HELD_START)
    starting.wait_for('"held"')
    with stage.temporal.stopped(what):
        settle(seconds)
        assert starting.popen.poll() is None, f"the {worker} has ended by itself: {starting.read('out')[-300:]}"
    stage.wait_planned(goal)
    run = stage.end(starting, how="stop")
    said = [r.get("error_code") or r["outcome"] for r in run.of("temporal")]
    assert run.rc == 0 and said == ["temporal_not_connected", "connected"], (run.rc, said)
    stage.consistent()


# ---------------------------------------------------------------------------
# W8, W11: everything, with 50 goals in 3 tenants
# ---------------------------------------------------------------------------
def _steps_ran_once(stage: Stage, lost: dict[str, set[str]]) -> int:
    """Design section 12.1 for the steps of all goals: in one run each step is finished once, it was applied once in all, and
    ``repeated`` is only the answer to a second attempt or to a later run. ``lost``: goal -> its keys when Temporal lost its
    histories. Returns the number of finished steps that were seen."""
    seen = 0
    for goal in {g for (g,) in stage.db.sql("SELECT DISTINCT goal_id FROM goal_operations")}:
        identifier, done = stage.workflow(goal), {k for k in lost.get(goal, set()) if k in STEPS}
        for run in stage.temporal.runs(identifier):
            finished = set()
            for name, argument, attempts, answer in stage.temporal.activities(identifier, run):
                if name != "synthetic_step" or answer is None or answer["outcome"] not in ("applied", "repeated"):
                    continue
                step = f"step:{argument['step']}"
                assert step not in finished, f"{goal}: {step} was asked for again after it had finished"
                assert (answer["outcome"] == "repeated") >= (step in done), f"{goal}: {step} was applied twice"
                assert answer["outcome"] == "applied" or step in done or attempts > 1, f"{goal}: {step} repeated at its first attempt"
                finished.add(step)
                seen += 1
            done |= finished
    return seen


def _command(stage: Stage, cast, rng: random.Random, goals: list[str]) -> None:
    """One command of a person on a random goal, at the version that the database has now. It may lose against the workflow."""
    goal = rng.choice(goals)
    status, version = stage.state(goal)
    command = {"paused": "resume", "accepted": "pause", "planning": rng.choice(["pause", "pause", "cancel"])}.get(status)
    if command:
        own = Commands(cast.url, cast.token("business_owner", tenant=stage.tenant_of(goal)))
        assert own.send(goal, command_body(command, version)).status_code in (200, 409)


@sec(53)
@sec(37)
def test_w8_w11_no_goal_is_lost_and_no_effect_is_repeated(stage: Stage) -> None:
    """The exit line of S03: all kills of this file one after the other, then five times all processes at once at a random point,
    while people pause, resume and cancel. "All processes" are the API (with a command under way), the relay, both workers and the
    monitor. At the end the monitor finds nothing, and no finished step has run again."""
    rng = random.Random(20261226)
    fast = {REFUSAL_WAIT: 1000, PARK: 2000, READ_INTERVAL: 10_000, LEASE: 5000}
    kills = [(ACTIVITY, f"{a}_kill_{m}") for a in EFFECTS for m in ("before_transaction", "before_commit", "after_commit")]
    kills += [(RELAY, "relay_kill_after_signal"), (RELAY, "relay_kill_after_deliver")]
    stage.tenant(TC)
    goals: list[str] = []

    def restart(name: str, **extra) -> None:
        stage.end_all(name)
        stage.start(name, **{k: v for k, v in fast.items() if k != LEASE or name == RELAY}, **extra)

    with stage.api() as cast:
        def new(n: int) -> list[str]:
            made = [stage.goal(cast, (TA, TB, TC)[len(goals) + i] if len(goals) + i < 3 else rng.choice((TA, TB, TC))) for i in range(n)]
            goals.extend(made)
            return made

        for name in (RELAY, WORKFLOW, ACTIVITY):
            restart(name)
        for name, point in kills:
            restart(name, **{FAULT: point})
            doomed = stage.running[-1][1]
            made = new(2)
            if point.startswith("fail_goal"):
                stage.set_goal(made[0], deadline="1 second")
            assert stage.end(doomed).rc == KILLED, point
            restart(name)
            _command(stage, cast, rng, goals)
        new(3)
        restart(WORKFLOW)  # W2: SIGKILL from outside
        new(3)
        with stage.temporal.stopped("killed"):  # W4
            _command(stage, cast, rng, goals)
        new(3)
        with stage.temporal.stopped("frozen"):  # W9
            settle(6)
        new(3)
        stage.end_all(ACTIVITY)  # so that the keys do not change until the histories are gone
        lost = {g: set(stage.ops(g)) for g in goals}
        stage.lose_everything()  # W4b, under a living relay and workflow worker
        restart(ACTIVITY)
        stage.once(MONITOR, **{MONITOR_LIMIT: 1000})
    for _ in range(5):  # W11
        with stage.api() as cast, ThreadPoolExecutor(1) as person:
            for name in (RELAY, WORKFLOW, ACTIVITY):
                restart(name)
            stage.start(MONITOR, **{MONITOR_LIMIT: 1000})
            new(3)
            _command(stage, cast, rng, goals)
            settle(rng.uniform(0.1, 3))
            last = person.submit(_command, stage, cast, rng, goals)
            settle(rng.uniform(0, 0.4))
            os.kill(cast.pid, signal.SIGKILL)
            stage.end_all()
            assert last.exception(60) is None or isinstance(last.exception(), httpx.TransportError), last.exception()
    for name in (RELAY, WORKFLOW, ACTIVITY):
        restart(name)
    with stage.api() as cast:
        new(50 - len(goals))
        assert len(goals) == 50 and {stage.tenant_of(g) for g in goals} == {str(t) for t in (TA, TB, TC)}
        until(lambda: stage.delivered() and all(stage.state(g)[0] != "accepted" for g in goals) and
              stage.once(MONITOR, **{MONITOR_LIMIT: 2000}).rc == CLEAN, 240, "the monitor finds nothing")
    until(lambda: all(stage.planned(g) for g in goals if stage.state(g)[0] == "planning"), 60, "all steps")
    stage.match()
    stage.consistent()
    stage.inbox_is_exact()
    states = Counter(stage.state(g)[0] for g in goals)
    assert set(states) <= {*OPEN, "cancelled", "failed"} and states["planning"] >= 20 and states["failed"] >= 3, states
    # D-60: the version is the cursor. ``consistent`` compares it with the events 1 ... n of each goal.
    assert stage.db.one("SELECT count(*) FROM goals g WHERE row_version = (SELECT max(aggregate_version) FROM domain_events d "
                        "WHERE d.aggregate_id = g.id)") == "50"
    assert sum(run.rc == KILLED for _, run in stage.runs) >= len(kills) + 20
    assert _steps_ran_once(stage, lost) >= 60
    settle(1)
    # List section 7 rule 9: the output itself is evidence, so it is printed (``-rA`` puts it into the log of the gate). ``Run``
    # refuses a text with a password, a connection string, a token or the marker; ``once`` returns one, the operator's is checked here.
    for label, limits in (("default limits", {}), ("limit 1 s", {MONITOR_LIMIT: 1000})):  # 1 s: every goal is old enough to be missed
        run = stage.once(MONITOR, rc=CLEAN, **limits)
        print(f"== monitor --once ({label}): exit code {run.rc}, stdout:\n{run.stdout.rstrip()}")
    held = stage.db.scratch.call("check-events", stage.db.name)
    assert held.returncode == 0  # the operator's own look at held events
    Run(held.returncode, "", held.stdout + held.stderr, stage.secrets)
    print(f"== s02-operator.sh check-events: exit code {held.returncode}, stdout:\n{held.stdout.rstrip()}")


# ---------------------------------------------------------------------------
# W10: PostgreSQL away for longer than ten attempts (about four minutes, on a cluster of its own beside the other tests)
# ---------------------------------------------------------------------------
def _w10() -> None:
    with scratch_cluster("w10") as scratch:
        stage = Stage(scratch, scratch.new().make_empty_head().name, Temporal(scratch))
        try:
            [goal] = stage.goals_of(TA)
            identifier = stage.workflow(goal)
            stage.once(RELAY, rc=0)
            stage.start(WORKFLOW, **{PARK: 30_000})
            stage.start(ACTIVITY, **SLOW)
            _first_step(stage, goal)
            scratch.ok("pg-kill")
            until(lambda: stage.temporal.state(identifier)["parked"], 420, "parked")
            failed = [(name, seen) for name, _, seen, answer in stage.temporal.activities(identifier) if answer is None and seen]
            assert failed == [("synthetic_step", 10)], failed
            scratch.ok("pg-start")
            assert stage.state(goal) == ("planning", 2)
            stage.wait_planned(goal, timeout=120)
            assert stage.ops(goal) == ["planning:1", *STEPS] and stage.events(goal) == ["goal.created", "goal.planning_started"]
            assert len(stage.temporal.runs(identifier)) == 1 and not stage.temporal.state(identifier)["parked"]
            stage.once(RELAY, rc=0)
            stage.consistent()
        finally:
            stage.close()


@pytest.fixture(scope="module", autouse=True)
def w10(request) -> Iterator[Future | None]:
    """Starts with the first test of this module, so that its four minutes of waiting cost no time of their own."""
    if not any(item.function.__name__ == "test_w10_technical_trouble_never_fails_a_goal" for item in request.session.items):
        yield None
        return
    with ThreadPoolExecutor(1, thread_name_prefix="w10") as pool:
        yield pool.submit(_w10)


@sec(25)
def test_w10_technical_trouble_never_fails_a_goal(w10: Future) -> None:
    """W10 (OD-7), with the real times of design section 6: ten attempts, then parked, and on again. The work is in ``_w10``."""
    w10.result(timeout=900)
