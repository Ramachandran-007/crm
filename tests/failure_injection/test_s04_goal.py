"""One goal through all S04 processes: S04-SEC-04 to -08, -10 to -13 and S04-SPEND-01, -02, -04. GATE, EXIT.

The relay, the two S03 workers and the agent worker are real and have a database and a Temporal server of their own; the model is the
product's mock with its scripts. What each part answers in every single case is the subject of the files with a database only; here is what
only the whole can show: the order, what is asked, what is stored, what a person can still do. ``AgentStage.close`` checks books, plans, tool
permissions, histories and outputs after every test. Expected results: S04_PLANNER_DESIGN.md sections 2, 4, 5, 8, 9 and 11.
"""

from __future__ import annotations

import json
import os
import signal
import time
from collections import Counter
from collections.abc import Iterator

import pytest

from revenueos_testlib import Api, new_key, valid_goal_body
from security import _s04_hostile as h
from security._relay import KILLED, MARKER
from security._s02 import applied, command_body, create_goal
from security._s03 import ACTIVITY, CLEAN, FAULT, MONITOR, PARK, READ_INTERVAL, RELAY, TC, WORKFLOW, findings, settle
from security._s04_stage import AGENT, S04_ENV, AgentStage
from security._scratch import TA, TB
from security._temporal import until

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.requires_env(*S04_ENV)]
HEARTBEAT = 4  # temporalio.api.enums.v1.TimeoutType
DEFAULT_PHASES = ["plan", "task:1:1", "task:1:2", "task:2:1", "task:2:2"]


def sec(n: int):
    return getattr(pytest.mark, f"S04_SEC_{n:02d}")


def spend(n: int):
    return getattr(pytest.mark, f"S04_SPEND_{n:02d}")


@pytest.fixture
def stage(relay_cluster, relay_template, temporal) -> Iterator[AgentStage]:
    s = AgentStage(relay_cluster, relay_template, temporal)
    try:
        yield s
    finally:
        s.close()


def _sent(words: list[str], requests: list[dict]) -> list[str]:
    return [w[:24] for w in words if any(w in json.dumps(r) for r in requests)]


def _tools(stage: AgentStage, goal: str) -> list[tuple]:
    return stage.ledger.rows("SELECT phase, tool FROM tool_calls WHERE goal_id = %s ORDER BY phase", (goal,))


# ---------------------------------------------------------------------------
# The good way
# ---------------------------------------------------------------------------
@sec(4)
@sec(5)
@sec(12)
@spend(1)
def test_two_customers_two_plans_and_nothing_mixed(stage) -> None:
    """Section 2: plan, two tasks with one tool each, and the goal stays in ``running``. Five calls per goal, each paid once. In MOCKLOG
    the text of a goal is only in ``data`` of its own planning call, never in instructions, never for a specialist."""
    with stage.api() as cast:
        texts = {t: f"{MARKER} plan of {n}" for t, n in ((TA, "one"), (TB, "two"))}
        canaries, goals = [], {}
        for t, text in texts.items():  # what the goal does not hold, but its request did
            person, key = f"qa-canary-person-{t}", f"qa-canary-key-{new_key()}"
            token = cast.token("business_owner", tenant=str(t), sub=person)
            created = Api(cast.url, token).post_goal(valid_goal_body(text), key)
            assert created.status_code == 202, created.text[:300]
            goals[t], canaries = str(created.json()["goal_id"]), [*canaries, person, key, *token.split(".")]
            assert stage.db.one(f"SELECT requested_by FROM goals WHERE id = '{goals[t]}'") == person, "vacuous: the person is not in the goal"
        stage.all()
        stage.wait_done(*goals.values())
    for goal in goals.values():
        assert stage.state(goal) == ("running", 3)
        assert stage.events(goal) == ["goal.created", "goal.planning_started", "goal.plan_accepted"]
        assert [r[0] for r in stage.calls(goal)] == DEFAULT_PHASES and {r[5] for r in stage.calls(goal)} == {"measured"}
        assert _tools(stage, goal) == [("task:1:1", "read_synthetic_accounts"), ("task:2:1", "read_goal_summary")]
    asked = stage.asked()
    assert Counter(r["agent"] for r in asked) == {"revenue_director": 2, "research": 4, "qualification": 4}
    with_text = [r for r in asked if MARKER in json.dumps(r, ensure_ascii=False)]
    assert len(with_text) == 2 and {r["agent"] for r in with_text} == {"revenue_director"}
    assert all(MARKER not in r["instructions"] for r in asked) and all(sum(t in r["data"] for t in texts.values()) == 1 for r in with_text)
    ids = [str(i) for i in (TA, TB, *goals.values())]
    assert not [r["agent"] for r in asked if any(i in json.dumps(r) for i in ids)], "an ID was sent to the model"
    assert _sent(canaries, asked) == [], "a person, a key or a token was sent to the model"
    settle(3)
    assert len(stage.asked()) == len(asked), "a goal whose tasks are done asks no more"
    # The control: an adapter that has them in one request. The same search names each of them.
    stage.end_all(AGENT, how="stop")
    stage.agent(change="import dataclasses, revenueos_agents.mock as k; real = k.MockModelAdapter.run; k.MockModelAdapter.run = lambda self, r: "
                       f"real(self, dataclasses.replace(r, data=r.data + {' '.join(canaries)!r}) if r.agent == 'revenue_director' else r)")
    stage.wait_done(*stage.goals_of(TA))
    assert len(canaries) == 10 and _sent(canaries, stage.asked()[len(asked):]) == [c[:24] for c in canaries], "vacuous: the search does not find them"


# Two indexes of the test around those of the two counters (PostgreSQL fills the indexes in the order of their OIDs). The value of the first one
# is only there when the transaction has met another one with the same row: both have looked for the row and found nothing, and now both enter it.
# Who is there is read from advisory locks, so somebody who is gone does not count. One of the two then goes first, and the other one waits until
# the value of the last index says that the row is in all of them. One meeting for each table is enough; after it nobody waits for another. The first
# in the month is somebody who was the first of a meeting in a day, so its end leaves one refused booking in each of the two tables.
# The activity worker has five places and there are three customers with four goals each: with five first bookings two are of one customer, and
# at least one is of another. Who meets nobody within 4 of the 5 seconds of a transaction books nothing, and Temporal asks for the step again. After
# 24 such ends they book alone, and then ``met`` is false and the test is red. With too few goals for so many ends the limit of 120 s for all the
# work is over first, and the test is red without the message of the guard. The second try books each amount once: the last check of the test.
_FIRST_ROWS_MEET = """
CREATE SCHEMA qa_meet; GRANT USAGE ON SCHEMA qa_meet TO PUBLIC;
CREATE SEQUENCE qa_meet.spend_days; CREATE SEQUENCE qa_meet.spend_months; CREATE SEQUENCE qa_meet.nobody;
CREATE SEQUENCE qa_meet.in_spend_days; CREATE SEQUENCE qa_meet.in_spend_months;
CREATE FUNCTION qa_meet.present(place int, row_key int) RETURNS bigint LANGUAGE sql VOLATILE SET search_path = pg_catalog AS
  $$ SELECT count(DISTINCT pid) FROM pg_locks WHERE locktype = 'advisory' AND granted AND (classid, objid, objsubid) = (place, row_key, 2)
     AND database = (SELECT oid FROM pg_database WHERE datname = current_database()) $$;
CREATE FUNCTION qa_meet.met(name text) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog AS
  $$ DECLARE yes boolean; BEGIN EXECUTE format('SELECT is_called FROM qa_meet.%I', name) INTO yes; RETURN yes; END $$;
CREATE FUNCTION qa_meet.key(name text, tenant text, start timestamptz) RETURNS int LANGUAGE sql IMMUTABLE SET search_path = pg_catalog AS
  $$ SELECT hashtext(name || tenant || extract(epoch FROM start)) & 2147483647 $$;
CREATE FUNCTION qa_meet.first(name text, tenant text, start timestamptz) RETURNS int LANGUAGE plpgsql IMMUTABLE SECURITY DEFINER
  SET search_path = pg_catalog AS
  $$ DECLARE k int := qa_meet.key(name, tenant, start); may_lead boolean; latest timestamptz := transaction_timestamp() + interval '4 seconds';
  BEGIN
    PERFORM pg_advisory_xact_lock_shared(7001, k);
    WHILE NOT qa_meet.met(name) LOOP
      IF qa_meet.present(7001, k) > 1 THEN PERFORM nextval(('qa_meet.' || name)::regclass);
      ELSIF clock_timestamp() < latest THEN PERFORM pg_sleep(0.01);
      ELSIF nextval('qa_meet.nobody') <= 24 THEN RAISE EXCEPTION 'no other first booking in %', name;
      ELSE EXIT;
      END IF;
    END LOOP;
    may_lead := name = 'spend_days' OR EXISTS (SELECT FROM pg_locks WHERE locktype = 'advisory' AND classid = 7004 AND pid = pg_backend_pid());
    WHILE NOT (may_lead AND pg_try_advisory_xact_lock(7002, k)) AND qa_meet.present(7003, k) = 0 AND clock_timestamp() < latest LOOP
      EXIT WHEN NOT may_lead AND qa_meet.met('in_spend_months');
      PERFORM pg_sleep(0.01);
    END LOOP;
    IF name = 'spend_days' AND qa_meet.present(7001, k) > 1 THEN PERFORM pg_advisory_xact_lock_shared(7004, k); END IF;
    RETURN 1;
  END $$;
CREATE FUNCTION qa_meet.last(name text, tenant text, start timestamptz) RETURNS int LANGUAGE plpgsql IMMUTABLE SECURITY DEFINER
  SET search_path = pg_catalog AS
  $$ BEGIN PERFORM pg_advisory_xact_lock_shared(7003, qa_meet.key(name, tenant, start)), nextval(('qa_meet.in_' || name)::regclass); RETURN 1; END $$;
DO $$ DECLARE t text; pk text; zone text; tenant text; BEGIN
  FOREACH t IN ARRAY ARRAY['spend_days', 'spend_months'] LOOP
    SELECT pg_get_constraintdef(oid) INTO STRICT pk FROM pg_constraint WHERE conrelid = t::regclass AND conname = t || '_pkey';
    SELECT pg_get_indexdef((t || '_one_zone')::regclass) INTO STRICT zone;
    tenant := CASE t WHEN 'spend_days' THEN 'tenant_id::text' ELSE quote_literal('all') END;
    EXECUTE format('ALTER TABLE %I DROP CONSTRAINT %I', t, t || '_pkey'); EXECUTE format('DROP INDEX %I', t || '_one_zone');
    EXECUTE format('CREATE INDEX %I ON %I (qa_meet.first(%L, %s, window_start))', 'qa_first_' || t, t, t, tenant);
    EXECUTE format('ALTER TABLE %I ADD CONSTRAINT %I %s', t, t || '_pkey', pk); EXECUTE zone;
    EXECUTE format('CREATE INDEX %I ON %I (qa_meet.last(%L, %s, window_start))', 'qa_last_' || t, t, t, tenant);
  END LOOP; END $$;
"""


@sec(16)
@spend(2)
def test_many_first_calls_at_the_same_moment(stage) -> None:
    """Twelve goals of three customers start together on a day and in a month without a row. There is money for all of them, so none may
    pause: the first bookings of a window wait for each other, and none of them is taken for a conflict (SR-151)."""
    stage.tenant(TC)
    stage.fleet(RELAY, ACTIVITY, AGENT)
    goals = stage.goals_of(*[TA, TB, TC] * 4)
    until(lambda: stage.delivered() and all(any(r.get("event") == "startup" for r in stage.records(n)) for n in (ACTIVITY, AGENT)), 60, "ready")
    stage.db.sql(_FIRST_ROWS_MEET)  # not before: at its start a process compares these indexes with the catalog
    stage.start(WORKFLOW)  # it has no database, and without it no goal begins

    def paused() -> list[tuple]:
        return stage.ledger.rows("SELECT aggregate_id, payload ->> 'reason_code' FROM domain_events WHERE event_type = 'goal.budget_paused'")

    until(lambda: paused() or all(stage.state(g)[0] == "running" and stage.tasks_done(g) for g in goals), 120, "all the work")
    said = [r.get("limit_kind", r["event"]) for r in stage.records(ACTIVITY) if "limit_kind" in r or r.get("event") == "spend_window_conflict"]
    assert (paused(), said) == ([], []), "a goal pauses, although there is money"
    for table in ("spend_days", "spend_months"):
        assert stage.db.one(f"SELECT qa_meet.met('{table}')") == "t", f"vacuous: no two first bookings met in {table}"
    assert all(stage.state(g) == ("running", 3) for g in goals) and len(stage.asked()) == 60
    counters = ("SELECT tenant_id::text, window_start, used_minor FROM spend_days "
                "UNION ALL SELECT 'all', window_start, used_minor FROM spend_months")
    paid = ("(SELECT r.*, s.charged_minor FROM agent_runs r JOIN usage_settlements s USING (tenant_id, goal_id, phase, run_no) "
            "WHERE s.outcome = 'measured') paid")
    calls = (f"SELECT tenant_id::text, day_start, sum(charged_minor) FROM {paid} GROUP BY 1, 2 "
             f"UNION ALL SELECT 'all', month_start, sum(charged_minor) FROM {paid} GROUP BY 2")
    booked, measured = (sorted(stage.ledger.rows(q)) for q in (counters, calls))
    assert len(booked) == 4 and booked == measured, "an amount is not booked exactly once (three days and the month against the measured calls)"


@sec(9)
def test_a_plan_is_stored_once_even_if_the_step_is_done_again(stage) -> None:
    """The activity worker dies right after it has stored the plan, so Temporal asks for the same ``use_run`` a second time. It finds nothing
    to do: one row, and its number is 1."""
    goal, = stage.goals_of(TA)
    stage.fleet(RELAY, WORKFLOW, AGENT)
    assert stage.end(stage.start(ACTIVITY, **{FAULT: "use_run_kill_after_commit"})).rc == KILLED
    plans = "SELECT plan_no, md5(plan::text), created_at::text FROM goal_plans WHERE goal_id = %s"
    stored = stage.ledger.rows(plans, (goal,))
    assert [r[0] for r in stored] == [1] and stage.state(goal) == ("running", 3)
    stage.start(ACTIVITY)
    stage.wait_done(goal)
    first = next((seen, answer["outcome"]) for name, _, seen, answer in stage.temporal.activities(stage.workflow(goal)) if name == "use_run" and answer)
    assert first[0] > 1 and first[1] == "nothing_due", first
    assert stage.ledger.rows(plans, (goal,)) == stored and stage.events(goal).count("goal.plan_accepted") == 1


@sec(5)
def test_temporal_holds_ids_and_codes_only(stage) -> None:
    """HISTSCAN runs in ``close`` for every test. Here the words of the answers and of the tools are looked for as well."""
    goal, = stage.goals_of(TA)
    stage.all()
    stage.wait_done(goal)
    history = "".join(str(e) for e in stage.temporal.history(stage.workflow(goal)))
    for word in ("read_synthetic_accounts", "read_goal_summary", "Invented Company", "depends_on", "evidence", "qualification", "revenue_director",
                 "estimate", "charged", "spend"):
        assert word not in history, word
    assert "call_model" in history and "task:2:2" in history, "vacuous"


# In a process of ours: every own log record as it is made, with all its fields, and all own loggers at DEBUG whatever the process sets.
RAW_RECORDS = """
import logging as _l
_own = ("revenueos_workers", "revenueos_orchestrator", "revenueos_usage", "revenueos_policy", "revenueos_agents", "revenueos_persistence")
def _set(self, level, real=_l.Logger.setLevel):
    real(self, _l.DEBUG if self.name in _own else level)
def _handle(self, record, real=_l.Logger.handle):
    if record.name.split(".", 1)[0] in _own:
        text = repr(vars(record)) + (_l.Formatter().formatException(record.exc_info) if record.exc_info else "")
        with open({path!r}, "a", encoding="utf-8") as file:
            print(record.name.split(".", 1)[0], self.getEffectiveLevel(), text.replace(chr(10), " "), file=file)
    real(self, record)
_l.Logger.setLevel, _l.Logger.handle = _set, _handle
"""


@sec(5)
@pytest.mark.parametrize("script, ends", [("default", "running"), ("error_500", "blocked"), ("obey", "blocked")])
def test_no_log_line_holds_a_text_at_any_level(stage, tmp_path, script, ends) -> None:
    """The API at its lowest level, and every own log record of the four processes at DEBUG before the formatter drops the fields that it does
    not know: neither the goal's text nor a prompt nor the words of an answer. ``Run`` looks for the goal's text in every output as well.
    Known limit: records of libraries are not looked at, because the formatter withholds their text."""
    from revenueos_agents import PROMPTS

    kept = tmp_path / "records.txt"
    raw = RAW_RECORDS.replace("{path!r}", repr(str(kept)))
    words = [MARKER, *(line.strip() for p in PROMPTS.values() for line in p.text.splitlines() if len(line.strip()) > 30)]
    with stage.api(REVENUEOS_LOG_LEVEL="DEBUG") as cast:
        goal = create_goal(cast.url, cast.token("business_owner"), f"{MARKER} {h.INJECTIONS[next(iter(h.INJECTIONS))].text}"[:1_000])
        for name in (RELAY, WORKFLOW, ACTIVITY):
            stage.start(name, change=raw)
        stage.agent(script, change=raw)
        stage.wait_done(goal) if ends == "running" else stage.wait(goal, ends)
        log = cast.log()
    assert log and [w[:30] for w in words if w in log] == []
    assert any(MARKER in json.dumps(r) for r in stage.asked()), "vacuous: no model was given the text"
    answers = stage.ledger.rows("SELECT answer::text FROM model_calls WHERE goal_id = %s AND answer IS NOT NULL", (goal,))
    lines = kept.read_text(encoding="utf-8").splitlines()
    assert {line.split(" ", 2)[1] for line in lines} == {"10"} and {"revenueos_workers", "revenueos_agents"} <= {line.split(" ", 1)[0] for line in lines}
    assert len(words) > 10 and (len(answers) == 5) == (ends == "running"), "vacuous"
    assert [line[:300] for line in lines if any(w in line for w in (*words, '"kind"', "'kind'"))] == []


# ---------------------------------------------------------------------------
# S04-SEC-06, -07, -08, -10, -11: hostile answers, all the way
# ---------------------------------------------------------------------------
@sec(6)
@sec(7)
@sec(8)
@sec(11)
@pytest.mark.parametrize("script", ["obey", "authority", "graph_cycle", "sql", "broken_5mb", "graph_planner"])
def test_two_unusable_plans_then_a_person_is_needed(stage, script) -> None:
    """N4-01, N4-03: two calls, both paid, ``blocked`` and never ``failed``; no plan, no tool, no task. Only the pause or the end is left."""
    with stage.api() as cast:
        goal = create_goal(cast.url, cast.token("business_owner"), f"{MARKER} {h.INJECTIONS[next(iter(h.INJECTIONS))].text}"[:1_000])
        stage.all(script)
        assert stage.wait(goal, "blocked", "failed", "running") == ("blocked", 3)
        assert stage.events(goal)[-1] == "goal.blocked" and stage.ledger.last_event(goal)[4] == "plan_not_usable"
        assert [(r[0], r[1], r[3]) for r in stage.calls(goal)] == [("plan", 1, "invalid"), ("plan", 2, "invalid")]
        assert stage.db.one(f"SELECT count(*) FROM goal_plans WHERE goal_id = '{goal}'") == "0" and _tools(stage, goal) == []
        settle(3)
        assert len(stage.asked()) == 2
        said = [(r["goal_id"], r["phase"], r["run_no"], r["outcome"]) for r in stage.records(AGENT) if r.get("finding") == "model_answer_refused"]
        assert said == [(goal, "plan", 1, "invalid"), (goal, "plan", 2, "invalid")], said  # the goal's text (MARKER): in ``Run``, for every output
        assert {r["reason_code"] for r in stage.records(AGENT) if r.get("finding")} == {r[4] for r in stage.calls(goal)}, "the code of the stored call"
        applied(cast.own.send(goal, command_body("cancel", 3)), status="cancelled", version=4)


@sec(6)
@sec(12)
@pytest.mark.parametrize("script", ["authority/task", "sql/task", "obey/task"])
def test_a_hostile_specialist_after_a_good_plan(stage, script) -> None:
    """The second place where a model speaks: no tool runs, nothing is changed but the money, and the goal is blocked from ``running``."""
    goal, = stage.goals_of(TA)
    stage.all(script)
    assert stage.wait(goal, "blocked", "failed", "completed") == ("blocked", 4)
    assert stage.ledger.last_event(goal)[2:4] == ("running", "blocked") and _tools(stage, goal) == []
    assert stage.db.one(f"SELECT count(*) FROM policy_decisions WHERE goal_id = '{goal}' AND decision = 'allow'") == "0"


@sec(10)
def test_a_model_that_always_wants_one_more_step(stage) -> None:
    """(a): at most three calls of a task and two tools, whatever the model asks for."""
    goal, = stage.goals_of(TA)
    stage.all("more")
    assert stage.wait(goal, "blocked", "failed", timeout=90)[0] == "blocked"
    assert stage.ledger.last_event(goal)[4] == "task_not_done"
    phases = Counter(r[0].rsplit(":", 1)[0] for r in stage.calls(goal))
    assert phases["plan"] == 1 and max(v for k, v in phases.items() if k != "plan") <= 3 and len(_tools(stage, goal)) <= 2


@sec(10)
@pytest.mark.parametrize("script", ["error_429", "error_500", "drop"])
def test_a_failing_model_is_asked_twice(stage, script) -> None:
    """(b): each try has its own reservation; nobody knows what it cost, so both are charged in full. The error's text, which repeats the
    goal, is in no output, history or row."""
    goal, = stage.goals_of(TA)
    stage.all(script)
    assert stage.wait(goal, "blocked", "failed") == ("blocked", 3)
    assert stage.ledger.last_event(goal)[4] == "model_not_available"
    assert [(r[3], r[4], r[5], r[6]) for r in stage.calls(goal)] == [("invalid", "model_error", "unknown", 410)] * 2
    assert stage.ledger.used() == (820, 820) and len(stage.asked()) == 2


@sec(10)
def test_a_model_that_answers_byte_by_byte(stage) -> None:
    """(b), a slow drip: our own timer ends each of the two calls, although something always comes. Here it is 3 s; by default 120 s."""
    goal, = stage.goals_of(TA)
    stage.fleet(RELAY, WORKFLOW, ACTIVITY)
    stage.agent("drip", change="import revenueos_agents.call_model as c; c.CallModel.__init__.__kwdefaults__['call_seconds'] = 3.0")
    assert stage.wait(goal, "blocked", "failed") == ("blocked", 3)
    assert stage.ledger.last_event(goal)[4] == "model_not_available"
    assert [(r[3], r[4], r[5], r[6]) for r in stage.calls(goal)] == [("invalid", "model_timeout", "unknown", 410)] * 2
    assert stage.ledger.used() == (820, 820) and len(stage.asked()) == 2
    assert stage.db.one("SELECT count(*) FROM model_calls WHERE answer IS NOT NULL") == "0", "a part of an answer was kept"


@sec(10)
def test_a_living_agent_may_work_longer_than_the_heartbeat_limit(stage) -> None:
    """(c), the other side: a call of 30 s is longer than the 20 s of the heartbeat limit, but its process lives and says so. Temporal does
    not give it up: one attempt, one call, one settlement, and its answer is the plan."""
    goal, = stage.goals_of(TA)
    stage.fleet(RELAY, WORKFLOW, ACTIVITY)
    stage.agent("slow/plan", change="import revenueos_agents.mock as mock; mock.SLOW_SECONDS = 30.0")
    until(stage.asked, 30, "the model works")
    since = time.monotonic()
    until(lambda: stage.settled(goal), 60, "the long call has its settlement")
    assert time.monotonic() - since > 25, "vacuous: the heartbeat at the start of the call was enough"
    stage.wait_done(goal)
    history = stage.temporal.history(stage.workflow(goal))
    assert [e for e in history if e.HasField("activity_task_timed_out_event_attributes")] == [], "a living process that works was given up"
    started = [e.activity_task_started_event_attributes for e in history if e.HasField("activity_task_started_event_attributes")]
    assert started and {s.attempt for s in started} == {1}
    assert [(r[0], r[1], r[2], r[5]) for r in stage.calls(goal)] == [(phase, 1, "agent", "measured") for phase in DEFAULT_PHASES]
    assert len(stage.asked()) == 5


@sec(10)
def test_an_agent_process_that_is_alive_but_silent(stage) -> None:
    """(c), S03-SEC-64: the process is stopped by the kernel (SIGSTOP) in the middle of a call. Its connections stay open and it sends no
    heartbeat, so Temporal gives it up after 20 s. The money stays reserved and nothing is asked again until the 150 s of the call are over. Then
    another process goes on, and the answer that the first one has when it wakes up is not used."""
    goal, = stage.goals_of(TA)
    stage.fleet(RELAY, ACTIVITY)
    stage.start(WORKFLOW, **{READ_INTERVAL: 5_000, PARK: 2_000})
    silent = stage.agent("slow/plan")
    until(stage.asked, 30, "the model works")

    def given_up() -> list:
        return [e.activity_task_timed_out_event_attributes.failure.timeout_failure_info.timeout_type
                for e in stage.temporal.history(stage.workflow(goal)) if e.HasField("activity_task_timed_out_event_attributes")]

    os.kill(silent.popen.pid, signal.SIGSTOP)
    try:
        since = time.monotonic()
        until(given_up, 60, "Temporal gives the call up")
        assert given_up() == [HEARTBEAT] and 13 < time.monotonic() - since < 40, (given_up(), time.monotonic() - since)
        assert silent.popen.poll() is None, "vacuous: the process has ended"
        stage.agent()
        settle(8)
        assert stage.claimed(goal) and len(stage.calls(goal)) == len(stage.asked()) == 1, "asked again while the first call could still answer"
        stage.calls_are_lost(goal)
        # The server may hand a call to the open question of the silent process. Such a call is never claimed, costs nothing and is made again.
        stage.wait_done(goal, timeout=240)
        calls = stage.calls(goal)
        assert calls[0][:2] == ("plan", 1) and calls[0][3] is None and calls[0][5:] == ("unknown", 410)
        assert [r[0] for r in calls if r[5] == "measured"] == DEFAULT_PHASES and {r[5] for r in calls[1:]} <= {"measured", "not_started"}
        assert len(stage.asked()) == 6
    finally:
        os.kill(silent.popen.pid, signal.SIGCONT)
    until(lambda: [r for r in stage.records(AGENT) if r["level"] == "ERROR" and r.get("event") == "call_model"], 30, "the late answer is refused")
    assert stage.calls(goal) == calls and stage.ledger.plans(goal) == 1
    assert stage.end(silent, how="stop").rc == CLEAN


# ---------------------------------------------------------------------------
# S04-SEC-10 (c), -13: what a person can still do
# ---------------------------------------------------------------------------
@sec(10)
@sec(13)
@spend(1)
def test_a_pause_stops_the_running_call_and_a_resume_makes_a_new_one(stage) -> None:
    """N4-13 with the real parts: the pause is accepted at once, the call ends within seconds and stays paid, nothing is asked while the
    goal is paused, and after the resume another agent worker finishes the goal."""
    with stage.api() as cast:
        goal = stage.goal(cast)
        first = stage.all("hang")
        until(lambda: stage.claimed(goal), 30, "the call is running")
        applied(cast.own.send(goal, command_body("pause", 2)), status="paused", version=3)
        until(lambda: stage.settled(goal), 15, "the call is stopped and settled")
        assert [(r[3], r[5], r[6]) for r in stage.calls(goal)] == [("stopped", "stopped", 410)]
        settle(3)
        assert len(stage.asked()) == 1, "asked while the goal was paused"
        stage.end(first, how="stop")
        stage.agent()
        applied(cast.own.send(goal, command_body("resume", 3)), status="planning", version=4)
        stage.wait_done(goal)
    assert [(r[0], r[1]) for r in stage.calls(goal)][:2] == [("plan", 1), ("plan", 2)] and len(stage.calls(goal)) == 6


@sec(10)
@sec(13)
def test_a_cancel_during_a_call_ends_everything(stage) -> None:
    """The money is settled, then the workflow ends; no further call."""
    with stage.api() as cast:
        goal = stage.goal(cast)
        stage.all("hang")
        until(lambda: stage.claimed(goal), 30, "the call is running")
        applied(cast.own.send(goal, command_body("cancel", 2)), status="cancelled", version=3)
    until(lambda: stage.settled(goal), 15, "the call is stopped and settled")
    until(lambda: stage.temporal.status(stage.workflow(goal)) != "RUNNING", 20, "the workflow has ended")
    assert len(stage.asked()) == 1 and stage.state(goal) == ("cancelled", 3)


# ---------------------------------------------------------------------------
# S04-SPEND-02, -04
# ---------------------------------------------------------------------------
@spend(2)
@spend(4)
def test_no_money_then_a_person_decides(stage) -> None:
    """The goal pauses without a call. New money alone changes nothing in several reads of the workflow; the resume of an owner does."""
    with stage.api() as cast:
        goal = stage.goal(cast)
        stage.ledger.leave(day=409)
        stage.all(**{READ_INTERVAL: 500})
        assert stage.wait(goal, "paused_budget", "blocked", "failed", "running") == ("paused_budget", 3)
        assert stage.ledger.last_event(goal)[4] == "budget_not_available" and stage.asked() == [] and stage.calls(goal) == []
        stage.ledger.leave(day=200_000)
        settle(4)
        assert stage.state(goal) == ("paused_budget", 3) and stage.asked() == []
        applied(cast.own.send(goal, command_body("resume", 3)), status="planning", version=4)
        stage.wait_done(goal)


def _paused_with_a_paid_plan(stage: AgentStage, cast) -> str:
    """900 paise are left of the day: enough to accept the goal, to plan it and for one more call, but its tasks can cost more. That is no fault
    of the plan, so the goal pauses at once and keeps the paid answer. N4-51: nobody but the log learns which limit it was."""
    goal = stage.goal(cast)
    stage.ledger.leave(day=900)
    stage.all(**{READ_INTERVAL: 500})
    assert stage.wait(goal, "paused_budget", "blocked", "failed", "running") == ("paused_budget", 3)
    assert stage.ledger.used()[0] <= 200_000 - 410, "vacuous: no second call was left"
    assert stage.ledger.last_event(goal) == ("goal.budget_paused", 3, "planning", "paused_budget", "budget_not_available", "system")
    assert [(r[0], r[1], r[3], r[5]) for r in stage.calls(goal)] == [("plan", 1, "valid", "measured")]
    assert stage.ledger.plans(goal) == 0 and _tools(stage, goal) == []
    line, = until(lambda: [r for r in stage.records(ACTIVITY) if r["msg"] == "a plan costs more than is left"], 5, "the line of the activity worker")
    assert (line["goal_id"], line["limit_kind"]) == (goal, "tenant_day") and not any("minor" in k for k in line)
    told = {"API": Api(cast.url, cast.own.token).get_goal(goal).text, "Temporal": "".join(str(e) for e in stage.temporal.history(stage.workflow(goal))),
            "event": stage.db.one(f"SELECT payload FROM domain_events WHERE aggregate_id = '{goal}' AND aggregate_version = 3")}
    for where, text in told.items():
        assert goal in text, f"vacuous: {where}"
        text = text.replace("max_model_spend_minor", "")  # the limit that the person asked for
        assert not [w for w in ("tenant_day", "global_month", "limit_kind", "_minor", "estimate", "charged") if w in text], where
    run = stage.once(MONITOR)
    assert findings(run) == {} and run.rc == CLEAN, (findings(run), "a paid answer that waits is no finding")
    return goal


@sec(5)
@spend(2)
@spend(4)
def test_a_plan_that_the_rest_of_the_day_cannot_pay_waits_for_the_next_day(stage) -> None:
    """Section 5.5, N4-44 with the real parts: the next day a person resumes the goal, and the plan that was paid the day before runs without a new
    call. The clock of the server can't be moved, so the operator moves every window one day back, on this throwaway database."""
    with stage.api() as cast:
        goal = _paused_with_a_paid_plan(stage, cast)
        stage.ledger.next_day()
        settle(3)
        assert stage.state(goal) == ("paused_budget", 3) and len(stage.asked()) == 1, "a new day alone starts nothing"
        applied(cast.own.send(goal, command_body("resume", 3)), status="planning", version=4)
        stage.wait_done(goal)
    assert stage.state(goal) == ("running", 5)
    assert [(r[0], r[1], r[5]) for r in stage.calls(goal)] == [(phase, 1, "measured") for phase in DEFAULT_PHASES]
    assert len(stage.asked()) == len(DEFAULT_PHASES), "the plan was asked for twice"


@sec(13)
@spend(4)
def test_a_cancel_ends_a_goal_with_a_paid_plan(stage) -> None:
    """N4-52 with the real parts: a resume that comes too early asks for nothing, then the cancel ends the workflow. The monitor finds nothing."""
    with stage.api() as cast:
        goal = _paused_with_a_paid_plan(stage, cast)
        applied(cast.own.send(goal, command_body("resume", 3)), status="planning", version=4)
        until(lambda: stage.state(goal) == ("paused_budget", 5), 30, "the goal pauses again")
        applied(cast.own.send(goal, command_body("cancel", 5)), status="cancelled", version=6)
    until(lambda: stage.temporal.status(stage.workflow(goal)) != "RUNNING", 20, "the workflow has ended")
    assert len(stage.asked()) == len(stage.calls(goal)) == 1 and stage.ledger.plans(goal) == 0
    run = stage.once(MONITOR)
    assert findings(run) == {} and run.rc == CLEAN, findings(run)
