"""The relay of S03 (S03_SECURITY_TEST_LIST.md rows S03-SEC-23, -30, -31, -32, -33, -34, -36 and -65).

Row 33, 34 and 65 use an endpoint of our own (``security/_fake_temporal.py``) that answers each call as the test wants; the others
use the real Temporal server of the module. Row 35 is W5 of the kill tests. Row 32 is W9 there, except for the part that needs
a call that hangs.
A mutation is a copy of the relay command with one thing changed before it starts.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Iterator

import pytest
from psycopg import sql

from security._fake_temporal import (
    ALREADY_EXISTS, CANCELLED, CUT, DEADLINE_EXCEEDED, FAILED_PRECONDITION, HANG, INVALID_ARGUMENT, NOT_FOUND, PERMISSION_DENIED,
    RESOURCE_EXHAUSTED, UNAVAILABLE, UNKNOWN, FakeTemporal,
)
from security._proc import RUN_ENV
from security._relay import KILLED, history
from security._s02 import applied, command_body
from security._s03 import (
    ACTIVITY, CLEAN, FAULT, FINDINGS, MONITOR, MONITOR_LIMIT, REFUSAL_WAIT, RELAY, SUBJECT, WORKFLOW, findings, work,
)
from security._s04_stage import AGENT, S04_ENV, AgentStage
from security._scratch import TA, TB
from security._temporal import until

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.requires_env(*S04_ENV, *RUN_ENV)]
WAITING, STOPPED_EVENTS, TEMPORAL_AWAY = 4, 5, 8  # exit codes of ``revenueos-relay --once``
WRONG_SORTING = ("import revenueos_workers.consumer as w; from temporalio.service import RPCStatusCode as S\n"
                 "w.UNAVAILABLE_STATUSES = w.UNAVAILABLE_STATUSES | {S.INVALID_ARGUMENT}")


def sec(n: int):
    return getattr(pytest.mark, f"S03_SEC_{n:02d}")


@pytest.fixture
def fake(stage: AgentStage) -> Iterator[FakeTemporal]:
    """The relays of this test talk to the endpoint of the test, not to the server."""
    f = FakeTemporal()
    stage.temporal_address = f.address
    try:
        yield f
    finally:
        f.close()


def _two(stage: AgentStage) -> tuple[str, str, str, str]:
    """(goal and event of A, goal and event of B): both in the first batch, in this order."""
    a, b = stage.goals_of(TA, TB)
    return a, stage.event_of(a), b, stage.event_of(b)


def _wait(stage: AgentStage, event: str) -> float:
    return float(stage.db.one(f"SELECT extract(epoch FROM next_attempt_at - now()) FROM outbox_events WHERE id = '{event}'"))


# ---------------------------------------------------------------------------
# S03-SEC-30, -31: the consumer and its predecessor
# ---------------------------------------------------------------------------
_RENAMED = "Other = type('Other', (c.SUBSCRIBED[0],), {{'name': '{}'}})\n"


@sec(30)
@pytest.mark.parametrize("change", [
    "c.SUBSCRIBED = c.SUBSCRIBED * 2",
    _RENAMED.format("delivery_probe") + "c.SUBSCRIBED = (*c.SUBSCRIBED, Other)",
    _RENAMED.format("delivery_probe") + "c.SUBSCRIBED = (Other,)",
    _RENAMED.format("unknown") + "c.SUBSCRIBED = (Other,)",
], ids=["two", "live-and-retired", "only-the-retired", "unknown"])
def test_exactly_the_live_consumer(stage: AgentStage, change: str) -> None:
    goal, = stage.goals_of(TA)
    before = {k: vars(v) for k, v in stage.queue().items()}
    stage.changed_relay(change).refused("profile_safety_refused:consumers")
    assert {k: vars(v) for k, v in stage.queue().items()} == before and stage.temporal.runs(stage.workflow(goal)) == []
    # mutation: without the check the same program works on
    assert stage.changed_relay(f"{change}\nc.check_consumers = lambda names: None").rc != 3


def _received_in_s02(stage: AgentStage, consumer: str) -> tuple[str, str]:
    """(goal, event of version 2): version 1 has the receipt of ``consumer``, written by the app role, and is published."""
    with stage.api() as cast:
        goal = history(stage, cast, versions=2)
    first, second = stage.event_of(goal, 1), stage.event_of(goal, 2)
    conn = stage.db.connect("app")
    try:
        with conn.transaction():
            conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(TA),))
            conn.execute(sql.SQL("INSERT INTO consumer_inbox (tenant_id, consumer, event_id, outcome) VALUES ({}, {}, {}, 'applied')").format(
                str(TA), consumer, first))
    finally:
        conn.close()
    stage.db.sql(f"UPDATE outbox_events SET published_at = now(), delivered_by = '{consumer}', attempts = 1 WHERE id = '{first}';")
    return goal, second


@sec(31)
def test_only_the_live_and_the_retired_consumer_count_for_the_version_before(stage: AgentStage) -> None:
    s02_goal, s02_second = _received_in_s02(stage, "delivery_probe")
    _, unlisted = _received_in_s02(stage, "qa_unlisted")
    run = stage.once(RELAY, rc=STOPPED_EVENTS)
    assert run.outcomes() == Counter(acknowledged=1, quarantined_rejected=1)
    q = stage.queue()
    assert (q[s02_second].published, q[s02_second].quarantine) == (True, "")
    assert (q[unlisted].published, q[unlisted].quarantine, q[unlisted].error) == (False, "rejected", "predecessor_missing")
    assert len(stage.temporal.runs(stage.workflow(s02_goal))) == 1, "the goal of S02 has its workflow now"
    # mutation: any receipt counts
    _, mutant = _received_in_s02(stage, "qa_unlisted")
    stage.changed_relay("import revenueos_workers.dispatcher as d; from sqlalchemy import text\n"
                        "old = str(d._PREDECESSOR_SQL.text); new = old.replace('i.consumer = ANY(:accepted)', 'CAST(:accepted AS text[]) IS NOT NULL')\n"
                        "assert new != old; d._PREDECESSOR_SQL = text(new)")
    assert stage.queue()[mutant].published, "the check above does not see the mutation"


# ---------------------------------------------------------------------------
# S03-SEC-33, -34: the errors of the network call
# ---------------------------------------------------------------------------
@sec(33)
@pytest.mark.parametrize("answer", [
    pytest.param(UNAVAILABLE, id="UNAVAILABLE"), pytest.param(DEADLINE_EXCEEDED, id="DEADLINE_EXCEEDED"),
    pytest.param(CANCELLED, id="CANCELLED"), pytest.param(RESOURCE_EXHAUSTED, id="RESOURCE_EXHAUSTED"),
    pytest.param(HANG, id="hang"), pytest.param(CUT, id="cut-during-the-call"), pytest.param(None, id="no-connection"),
])
def test_an_outage_gives_the_batch_back(stage: AgentStage, fake: FakeTemporal, answer) -> None:
    """Nothing counts, nobody after the first one is tried, and the relay pauses 1, 2, 4 s before it claims again."""
    goal, event, other_goal, other = _two(stage)
    if answer is None:
        fake.close()
    fake.answers[goal] = answer
    run = stage.once(RELAY, rc=TEMPORAL_AWAY)
    assert run.outcomes() == Counter(released=2), run.outcomes()
    alert, = run.of("temporal_unavailable")
    assert alert["level"] == "ERROR" and alert["error_code"].startswith("temporal_"), alert
    q = stage.queue()
    assert [(q[e].attempts, q[e].claimed, q[e].published, q[e].quarantine) for e in (event, other)] == [(0, False, False, "")] * 2
    assert fake.count(other_goal) == 0 and stage.inbox() == Counter()

    relay = stage.start(RELAY)
    until(lambda: sum(r["event"] == "temporal_unavailable" for r in stage.records(RELAY)) >= 4, 40, "three pauses")  # one is from --once
    run = stage.end(relay, how="stop")
    assert [r["wait_ms"] for r in run.of("temporal_unavailable")][:3] == [1000, 2000, 4000]
    if answer is None:
        assert fake.calls == [], "the endpoint was still there"
    else:
        first, second, third = [t for t, g in fake.calls if g == goal][1:4]  # the first call was from --once
        assert second - first >= 1 and third - second >= 2, "the relay claimed again before the pause was over"
        fake.answers[goal] = 0
        stage.once(RELAY, rc=CLEAN)
        assert stage.delivered() and all(e.attempts == 1 for e in stage.queue().values())


@sec(33)
@pytest.mark.parametrize(("answer", "code"), [
    pytest.param(INVALID_ARGUMENT, "temporal_invalid_argument", id="INVALID_ARGUMENT"),
    pytest.param(FAILED_PRECONDITION, "temporal_failed_precondition", id="FAILED_PRECONDITION"),
    pytest.param(NOT_FOUND, "temporal_not_found", id="NOT_FOUND"),
    pytest.param(PERMISSION_DENIED, "temporal_permission_denied", id="PERMISSION_DENIED"),
    pytest.param(UNKNOWN, "temporal_unknown", id="UNKNOWN-from-the-server"),
    pytest.param(None, "call_error", id="exception-before-the-call"),
])
def test_a_refusal_delays_one_event(stage: AgentStage, fake: FakeTemporal, answer, code: str) -> None:
    """The attempt counts, up to 4. The waits are 1, 2, 4 s and then 300 s. The other tenant is served at once."""
    goal, event, _, other = _two(stage)
    fault = {FAULT: "relay_error_before_signal", SUBJECT: event} if answer is None else {}
    fake.answers[goal] = answer or 0
    for n, seconds in enumerate((1, 2, 4, 300, 300), start=1):
        run = stage.once(RELAY, rc=WAITING, **fault)
        wait = _wait(stage, event)
        q = stage.queue()
        assert seconds - 3 < wait <= seconds, (n, wait)
        assert (q[event].attempts, q[event].error, q[event].quarantine, q[event].claimed) == (min(n, 4), code, "", False)
        refused, = (r for r in run.of("delivery") if r["event_id"] == event)
        assert (refused["outcome"], refused["error_code"], refused["wait_ms"]) == ("refused", code, seconds * 1000)
        assert q[other].published, "the other tenant waited for a refusal that is not its own"
        stage.ready_now()
    fake.answers[goal] = 0
    stage.once(RELAY, rc=CLEAN)
    assert stage.delivered() and stage.inbox_is_exact() is None


@sec(33)
def test_already_started_is_success(stage: AgentStage, fake: FakeTemporal) -> None:
    goal, *_ = _two(stage)
    fake.answers[goal] = ALREADY_EXISTS
    run = stage.once(RELAY, rc=CLEAN)
    assert run.outcomes() == Counter(acknowledged=2) and stage.delivered()


@sec(33)
def test_the_sorting_is_what_serves_the_others(stage: AgentStage, fake: FakeTemporal) -> None:
    """The mutation of rows 23 and 33: INVALID_ARGUMENT counts as "not available". Then the other tenant is not served."""
    goal, _, _, other = _two(stage)
    fake.answers[goal] = INVALID_ARGUMENT
    for _ in range(3):
        assert stage.changed_relay(WRONG_SORTING).rc == TEMPORAL_AWAY
        assert not stage.queue()[other].published
    assert stage.changed_relay("").rc == WAITING and stage.queue()[other].published  # control: the relay as it is


@sec(32)
def test_the_database_lost_during_a_delivery_costs_one_attempt(stage: AgentStage, fake: FakeTemporal) -> None:
    """Row 32, database part (ii): PostgreSQL is killed while the first call of a claimed batch hangs. The claims cannot be given
    back; they end with their lease. Each claimed event has lost at most one attempt, and nothing is quarantined."""
    goals = stage.goals_of(TA, TA, TA, TA, TB, TB)  # the batch takes 3 of A and 2 of B
    fake.answers[goals[0]] = HANG
    relay = stage.start(RELAY, REVENUEOS_RELAY_TEST_LEASE_MS=12_000)
    until(lambda: fake.calls, 30, "the call")
    claimed = {e.id for e in stage.queue().values() if e.claimed}
    assert len(claimed) == 5, claimed
    stage.db.scratch.ok("pg-kill")
    try:
        fake.answers[goals[0]] = 0
        relay.wait_for('"db_unavailable"')
        until(lambda: sum(r["event"] == "db_unavailable" for r in stage.records(RELAY)) >= 3, 30, "three pauses")
    finally:
        stage.db.scratch.ok("pg-start")
    until(stage.delivered, 90, "every event delivered")
    run = stage.end(relay, how="stop")
    assert [r["wait_ms"] for r in run.of("db_unavailable")][:3] == [1000, 2000, 4000]
    q = stage.queue()
    assert {e.attempts for i, e in q.items() if i in claimed} <= {1, 2} and {e.attempts for i, e in q.items() if i not in claimed} == {1}
    assert not any(e.quarantine for e in q.values()) and not run.outcomes().keys() - {"acknowledged", "released", "lease_lost"}, run.outcomes()
    stage.inbox_is_exact()


@sec(32)
def test_the_pause_grows_to_60_s_and_no_further(stage: AgentStage, fake: FakeTemporal) -> None:
    """Row 32 (SR-103). Two and a half minutes of pauses in a few seconds: a copy of the relay sleeps a fiftieth of what it logs."""
    goal, = stage.goals_of(TA)
    fake.answers[goal] = UNAVAILABLE
    relay = stage.start(RELAY, change="from revenueos_workers.process import StopFlag as S\nsleep = S.sleep\n"
                                      "S.sleep = lambda self, s: sleep(self, s / 50)")
    until(lambda: sum(r.get("event") == "temporal_unavailable" for r in stage.records(RELAY)) >= 9, 60, "nine pauses")
    assert [r["wait_ms"] for r in stage.records(RELAY) if r.get("event") == "temporal_unavailable"][:9] == [
        1000, 2000, 4000, 8000, 16_000, 32_000, 60_000, 60_000, 60_000]
    assert not any(e.quarantine or e.published for e in stage.queue().values())
    fake.answers[goal] = 0
    until(stage.delivered, 30, "delivered after the outage")
    assert {e.attempts for e in stage.queue().values()} == {1} and stage.end(relay, how="stop").rc == CLEAN


@sec(34)
def test_no_transaction_is_open_during_the_call(stage: AgentStage, fake: FakeTemporal) -> None:
    goal, = stage.goals_of(TA)
    fake.answers[goal] = 3.0
    relay = stage.start(RELAY, "--once")
    until(lambda: fake.calls, 30, "the call")
    seen = []
    while time.time() < fake.calls[0][0] + 2.5:
        seen += stage.db.sql("SELECT usename, state, xact_start IS NOT NULL FROM pg_stat_activity WHERE datname = current_database() "
                             "AND usename IN ('revenueos_app', 'revenueos_relay')")
    assert {r[0] for r in seen} == {"revenueos_app", "revenueos_relay"}, "the relay's connections were not seen"
    assert {(r[1], r[2]) for r in seen} == {("idle", "f")}, Counter(map(tuple, seen))
    assert stage.end(relay).rc == CLEAN and stage.delivered()


@sec(34)
def test_the_hard_limit_ends_the_call_after_4_s(stage: AgentStage, fake: FakeTemporal) -> None:
    goal, = stage.goals_of(TA)
    fake.answers[goal] = HANG
    relay = stage.start(RELAY)
    relay.wait_for('"temporal_unavailable"')
    took = time.time() - fake.calls[0][0]
    run = stage.end(relay, how="stop")
    assert 3.5 <= took <= 4.5, took
    assert run.of("temporal_unavailable")[0]["error_code"] == "temporal_timeout"


# ---------------------------------------------------------------------------
# S03-SEC-65: refusals never quarantine, and the crash protection stays
# ---------------------------------------------------------------------------
@sec(65)
def test_twenty_refusals_do_not_quarantine_and_four_crashes_do(stage: AgentStage, fake: FakeTemporal) -> None:
    goal, event, _, other = _two(stage)
    fake.answers[goal] = INVALID_ARGUMENT
    relay = stage.start(RELAY, **{REFUSAL_WAIT: 50})
    until(lambda: fake.count(goal) >= 20, 60, "20 refusals")
    run = stage.end(relay, how="stop")
    refused = [r["attempts"] for r in run.of("delivery") if r["event_id"] == event]
    assert len(refused) >= 20 and refused[:5] == [1, 2, 3, 4, 5] and set(refused[4:]) == {5}, refused
    q = stage.queue()
    assert (q[event].quarantine, q[event].attempts, q[other].published) == ("", 4, True)

    for n in range(1, 5):  # (b) four claims in a row that never end
        stage.end_leases()
        stage.ready_now()
        assert stage.once(RELAY, **{FAULT: "relay_poison_kill", SUBJECT: event}).rc == KILLED
        assert stage.queue()[event].attempts == 4 + n
    stage.end_leases()
    swept = stage.once(RELAY, rc=STOPPED_EVENTS).of("delivery")
    assert [(r["outcome"], r["event_id"]) for r in swept] == [("sweep_quarantined", event)]
    assert stage.queue()[event].quarantine == "attempts_exhausted"


@sec(65)
def test_refusals_and_crashes_in_turn(stage: AgentStage, fake: FakeTemporal) -> None:
    """(c), the residual SR-124: such an event is never quarantined. It kills the relay at most once per refusal wait (300 s),
    everybody else is served, and the monitor reports it once it is older than the limit."""
    goal, event, *_ = _two(stage)
    fake.answers[goal] = INVALID_ARGUMENT
    for _ in range(3):
        stage.once(RELAY, rc=WAITING)
        stage.ready_now()
    for _ in range(6):
        assert stage.once(RELAY, rc=WAITING).outcomes()["refused"] == 1
        assert _wait(stage, event) > 290
        with stage.api() as cast:
            served = stage.event_of(cast.goal("b"))
        poison = {FAULT: "relay_poison_kill", SUBJECT: event}
        assert stage.once(RELAY, rc=WAITING, **poison).outcomes() == Counter(acknowledged=1), "it was claimed before its wait was over"
        assert stage.queue()[served].published
        stage.ready_now()
        assert stage.once(RELAY, **poison).rc == KILLED
        stage.end_leases()
        assert (stage.queue()[event].attempts, stage.queue()[event].quarantine) == (5, "")
    stage.temporal_address = stage.temporal.address  # the monitor asks the real server
    found = findings(stage.once(MONITOR, rc=FINDINGS, **{MONITOR_LIMIT: 1000}))
    assert found[("waiting_too_long", event)] == 1, found


@sec(65)
def test_plain_fail_would_quarantine_a_refused_event(stage: AgentStage, fake: FakeTemporal) -> None:
    """The mutation of row 65, and the smallest accepted number of attempts."""
    goal, event, *_ = _two(stage)
    stage.once(RELAY, REVENUEOS_RELAY_MAX_ATTEMPTS=7).refused("startup_refused:config:REVENUEOS_RELAY_MAX_ATTEMPTS", 2)
    fake.answers[goal] = INVALID_ARGUMENT
    for _ in range(9):
        stage.changed_relay("import revenueos_workers.queue as q; q.OutboxQueue.refuse = q.OutboxQueue.fail")
        stage.ready_now()
    assert stage.queue()[event].quarantine == "attempts_exhausted", "the checks above do not see the mutation"


# ---------------------------------------------------------------------------
# S03-SEC-23, -36: one flooded workflow, one ended workflow
# ---------------------------------------------------------------------------
SIGNAL_LIMIT = 10_000  # Temporal's own, per run (review section 1.5)


@sec(23)
def test_a_flooded_workflow_harms_only_itself(stage: AgentStage) -> None:
    """(b): 10 000 signals while no workflow worker runs. The next event of this goal is refused, the other tenant is served in the
    same run. With a worker, the workflow continues as new and the refused event is delivered after its wait."""
    with stage.api() as cast:
        goal = stage.goal(cast)
        stage.once(RELAY, rc=CLEAN)
        stage.temporal.signal(stage.workflow(goal), *[1] * (SIGNAL_LIMIT - 1))  # the relay has sent the first
        applied(cast.own.send(goal, command_body("pause", 1)), status="paused", version=2)
        other = stage.goal(cast, TB)
    event, others = stage.event_of(goal, 2), stage.event_of(other)
    run = stage.once(RELAY, rc=WAITING)
    q = stage.queue()
    assert run.outcomes() == Counter(refused=1, acknowledged=1) and q[others].published
    assert (q[event].quarantine, q[event].attempts, q[event].error) == ("", 1, "temporal_invalid_argument")
    stage.fleet(RELAY, WORKFLOW, ACTIVITY, AGENT, **{REFUSAL_WAIT: 1000})
    until(lambda: stage.queue()[event].published, 60, "the refused event")
    assert len(stage.temporal.runs(stage.workflow(goal))) >= 2, "the workflow did not continue as new"
    stage.consistent()


@sec(23)
def test_a_thousand_signals_lose_no_state(stage: AgentStage) -> None:
    """(a): after 1000 signals the same run goes on (about 1100 events). The server asks for a new one at 4096 events, so 4000
    signals more, and the workflow has continued as new. Nothing is lost, and the new run, which knows nothing of the work, asks the
    database and does none of it again."""
    goal, = stage.goals_of(TA)
    stage.fleet()
    stage.wait_planned(goal)
    stage.temporal.signal(stage.workflow(goal), *[1] * 1000)
    until(lambda: stage.temporal.state(stage.workflow(goal))["status"] == "running", 60, "an answer from the workflow")
    assert len(stage.temporal.runs(stage.workflow(goal))) == 1
    stage.temporal.signal(stage.workflow(goal), *[1] * 4000)
    until(lambda: len(stage.temporal.runs(stage.workflow(goal))) >= 2, 60, "the workflow continues as new")
    until(lambda: any(answer is not None and answer["outcome"] == "nothing_due" for _, _, _, answer in
                      stage.temporal.activities(stage.workflow(goal))), 60, "the new run has asked what is due")
    assert (stage.state(goal), stage.ops(goal)) == (("running", 3), work())
    assert len(stage.calls(goal)) == len(stage.asked()) == 5, "a call was made again"
    stage.consistent()
    stage.match()


@sec(36)
def test_an_event_after_the_end_of_its_workflow(stage: AgentStage) -> None:
    with stage.api() as cast:
        goal = stage.goal(cast)
        stage.once(RELAY, rc=CLEAN)
        stage.temporal.terminate(stage.workflow(goal))
        runs = stage.temporal.runs(stage.workflow(goal))
        applied(cast.own.send(goal, command_body("pause", 1)), status="paused", version=2)
    assert stage.once(RELAY, rc=CLEAN).outcomes() == Counter(acknowledged=1)
    assert stage.temporal.runs(stage.workflow(goal)) == runs and len(runs) == 1, "the late event started another run"
