"""The findings about the money of model calls (S04 design, section 11.1; S04-ratified, section 2.2). Implementer tests, no gate
evidence (D-41). The S04-SPEND and S04-SEC rows are QA's own."""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import text
from temporalio.api.workflowservice.v1 import DeleteWorkflowExecutionRequest
from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.service import RPCError
from test_monitor_db import CLEAN, COULD_NOT_CHECK, FINDINGS, _EndsAtOnce, begin, end, ends, goal, newest, once, open_ids, quarantine
from test_monitor_db import quiet as quiet  # a fixture
from test_worker_processes_db import running
from workers_testkit import Run, Stack, wait_until

from revenueos_contracts.workflow import goal_workflow_id
from revenueos_persistence import tenant_transaction
from revenueos_workers import monitor
from revenueos_workers.monitor import Limits, Monitor

DAY, HOUR = 86_400, 3_600
PAUSE_LIMIT = 7 * DAY + 2 * HOUR
CLOSED = ("completed", "failed", "cancelled")


# -- helpers --------------------------------------------------------------------------------------------------
def call(
    stack: Stack, tenant: uuid.UUID, gid: uuid.UUID, outcome: str | None, *, ended: int = 0, settled: int = 0, n: int = 1
) -> None:
    """A run that ended ``ended`` seconds ago (of 450), and its settlement ``settled`` seconds ago (None: no settlement)."""
    key = {"t": tenant, "g": gid, "n": n}
    with tenant_transaction(stack.engines["owner"], tenant) as c:
        c.execute(
            text(
                "INSERT INTO agent_runs (tenant_id, goal_id, phase, run_no, agent, agent_version, model_id, prompt_revision,"
                " release_hash, rights, estimate_minor, day_start, month_start, expires_at, created_at)"
                " VALUES (:t, :g, 'plan', :n, 'revenue_director', '1.0.0', 'mock-1', '1.0.0', repeat('a', 64), '{}', 410,"
                " date_trunc('day', now()), date_trunc('month', now()), now() - make_interval(secs => :ended),"
                " now() - make_interval(secs => :ended + 450))"
            ),
            key | {"ended": ended},
        )
        if outcome is None:
            return
        c.execute(
            text("INSERT INTO model_calls (tenant_id, goal_id, phase, run_no, claimed_by) VALUES (:t, :g, 'plan', :n, 'settlement')"), key
        )
        charged = {"overrun": 500, "not_started": 0, "measured": 36}.get(outcome, 410)
        c.execute(
            text(
                "INSERT INTO usage_settlements (tenant_id, goal_id, phase, run_no, outcome, reserved_minor, charged_minor, created_at)"
                " VALUES (:t, :g, 'plan', :n, :o, 410, :c, now() - make_interval(secs => :s))"
            ),
            key | {"o": outcome, "c": charged, "s": settled},
        )


def said(run: Run) -> Counter[tuple[str, str]]:
    """(finding, goal ID). Codes, IDs and one count: no amount and no word that could name one."""
    records = run.of("finding")
    allowed = {"ts", "level", "logger", "msg", "event", "finding", "tenant_id", "goal_id", "event_id", "outcome", "count"}
    assert all(r["level"] == "ERROR" and set(r) <= allowed for r in records), records
    assert not any(word in run.out for word in ("charged", "minor", "reserved", "estimate", "MARKER"))
    return Counter((r["finding"], r.get("goal_id", "")) for r in records)


def of(name: str, *goals: uuid.UUID) -> Counter[tuple[str, str]]:
    return Counter((name, str(g)) for g in goals)


def served(stack: Stack, tenant: uuid.UUID, status: str = "planning", **kw: int) -> uuid.UUID:
    """An open goal with its workflow."""
    gid = goal(stack, tenant, status, **kw)
    begin(stack, goal_workflow_id(tenant, gid))
    return gid


# -- cost_overrun ------------------------------------------------------------------------------------------------
def test_an_overrun_is_a_finding_once_per_goal_while_the_goal_is_open_and_for_seven_days(quiet: Stack) -> None:
    a, b = quiet.tenant(), quiet.tenant("suspended")
    old_and_open, of_b = served(quiet, a), served(quiet, b)
    new, old = (goal(quiet, a, "cancelled", in_status=10 * DAY) for _ in range(2))
    call(quiet, a, old_and_open, "overrun", settled=30 * DAY)
    call(quiet, a, old_and_open, "overrun", settled=29 * DAY, n=2)
    call(quiet, b, of_b, "overrun", settled=60)
    call(quiet, a, new, "overrun", settled=7 * DAY - 60)
    call(quiet, a, old, "overrun", settled=7 * DAY + 60)
    for _ in range(2):  # calculated each time (SR-135)
        run = once(quiet)
        assert (run.code, said(run)) == (FINDINGS, of("cost_overrun", old_and_open, of_b, new))


def test_an_old_overrun_does_not_hide_an_orphan(quiet: Stack) -> None:
    tenant = quiet.tenant()
    gid = goal(quiet, tenant, "cancelled", in_status=DAY)
    call(quiet, tenant, gid, "overrun", settled=DAY)
    begin(quiet, goal_workflow_id(tenant, gid))
    assert said(once(quiet)) == of("cost_overrun", gid) + of("orphan_workflow", gid)


@pytest.mark.parametrize("outcome", ["measured", "not_started", "stopped", "unknown"])
def test_the_other_settlements_are_no_finding(quiet: Stack, outcome: str) -> None:
    tenant = quiet.tenant()
    call(quiet, tenant, served(quiet, tenant), outcome)
    run = once(quiet)
    assert (run.code, said(run)) == (CLEAN, Counter())


# -- model_calls_lost ------------------------------------------------------------------------------------------------
def lost(stack: Stack, tenant: uuid.UUID, gid: uuid.UUID, numbers: range, settled: int = DAY - 60) -> None:
    for n in numbers:
        call(stack, tenant, gid, "unknown", settled=settled, n=n)


def alerts(run: Run) -> list[tuple[str | None, int]]:
    records = run.of("finding")
    assert {r["finding"] for r in records} <= {"model_calls_lost"} and not any("goal_id" in r for r in records)
    return sorted(((r.get("tenant_id"), r["count"]) for r in records), key=str)


def test_many_lost_calls_are_a_finding_per_tenant_and_in_all(quiet: Stack) -> None:
    assert (monitor.LOST_CALLS_OF_A_TENANT, monitor.LOST_CALLS_IN_ALL) == (10, 20)  # accepted by the reviewer; pinned
    tenants = [quiet.tenant() for _ in range(3)]
    a, b, c = tenants
    goals = {t: served(quiet, t) for t in tenants}
    lost(quiet, a, goals[a], range(1, 10))
    lost(quiet, a, goals[a], range(10, 40), settled=DAY + 60)  # too old
    run = once(quiet)
    assert (run.code, alerts(run)) == (CLEAN, [])  # 9
    lost(quiet, a, goals[a], range(40, 41))
    run = once(quiet)
    assert (run.code, alerts(run)) == (FINDINGS, [(str(a), 10)])
    lost(quiet, b, goals[b], range(1, 9))
    lost(quiet, c, goals[c], range(1, 2))
    assert alerts(once(quiet)) == [(str(a), 10)]  # 19 in all
    lost(quiet, c, goals[c], range(2, 3))
    assert alerts(once(quiet)) == sorted([(str(a), 10), (None, 20)], key=str)


# -- settlement_missing ------------------------------------------------------------------------------------------------
def test_a_call_that_is_not_settled_in_time_is_a_finding_once_per_goal(quiet: Stack) -> None:
    tenant = quiet.tenant()
    late, in_time, done = (served(quiet, tenant) for _ in range(3))
    call(quiet, tenant, late, None, ended=930)
    call(quiet, tenant, late, None, ended=930, n=2)
    call(quiet, tenant, in_time, None, ended=870)
    call(quiet, tenant, done, "measured", ended=DAY)
    run = once(quiet)
    assert (run.code, said(run)) == (FINDINGS, of("settlement_missing", late))
    assert len(open_ids(quiet)) == 3  # it only reports: this workflow is open


@pytest.mark.parametrize("status", CLOSED)
def test_a_closed_goal_with_an_unsettled_call_gets_a_workflow(quiet: Stack, status: str) -> None:
    """Also if the goal ended long ago. This workflow is no orphan, before and after the money is recorded."""
    tenant = quiet.tenant()
    gid = goal(quiet, tenant, status, in_status=10 * DAY)
    call(quiet, tenant, gid, None, ended=930)
    wid = goal_workflow_id(tenant, gid)
    begin(quiet, wid)
    end(quiet, wid)
    before = newest(quiet, wid)[1]
    run = once(quiet)
    assert (run.code, said(run)) == (FINDINGS, of("settlement_missing", gid) + of("missing_workflow", gid))
    assert [r["outcome"] for r in run.of("finding") if r["finding"] == "missing_workflow"] == ["started"]
    wait_until(lambda: open_ids(quiet) == [wid])
    started = newest(quiet, wid)[1]
    assert started != before
    assert said(once(quiet)) == of("settlement_missing", gid)
    with tenant_transaction(quiet.engines["owner"], tenant) as c:
        c.execute(text("INSERT INTO model_calls (tenant_id, goal_id, phase, run_no, claimed_by) VALUES (:t, :g, 'plan', 1, 'settlement')"),
                  {"t": tenant, "g": gid})  # fmt: skip
        c.execute(text("INSERT INTO usage_settlements VALUES (:t, :g, 'plan', 1, 'not_started', 410, 0)"), {"t": tenant, "g": gid})
    run = once(quiet)
    assert (run.code, said(run), newest(quiet, wid)[1]) == (CLEAN, Counter(), started)


def money(stack: Stack, gid: uuid.UUID) -> tuple[list[tuple[str, int]], int, int]:
    """The settlements of the goal, and what the day and the month count as used."""
    settled = stack.rows("SELECT outcome, charged_minor FROM usage_settlements WHERE goal_id = :g", g=gid)
    day, month = stack.rows("SELECT (SELECT sum(used_minor) FROM spend_days), (SELECT sum(used_minor) FROM spend_months)")[0]
    return [(s.outcome, s.charged_minor) for s in settled], int(day), int(month)


def test_a_closed_goal_whose_workflow_has_completed_gets_a_new_one_only_after_temporal_forgot_it(quiet: Stack) -> None:
    """SR-148. Our workflow completes only after the money is recorded, so this should never happen, and a new workflow in every
    round would hide it. Until a person has looked, or Temporal has forgotten the workflow, the estimate stays charged."""
    tenant = quiet.tenant()
    gid = goal(quiet, tenant, "cancelled", in_status=DAY)
    call(quiet, tenant, gid, None, ended=930)
    with tenant_transaction(quiet.engines["app"], tenant) as c:  # as ``reserve`` has booked it
        c.execute(text("INSERT INTO spend_days (tenant_id, window_start) VALUES (:t, date_trunc('day', now()))"), {"t": tenant})
        c.execute(text("INSERT INTO spend_months (window_start) VALUES (date_trunc('month', now()))"))
        c.execute(text("UPDATE spend_days SET used_minor = 410"))
        c.execute(text("UPDATE spend_months SET used_minor = 410"))
    wid = goal_workflow_id(tenant, gid)
    ends(quiet, wid, _EndsAtOnce)
    before = newest(quiet, wid)
    assert before[0] is WorkflowExecutionStatus.COMPLETED
    for _ in range(2):
        run = once(quiet)
        assert (run.code, said(run)) == (FINDINGS, of("settlement_missing", gid) + of("workflow_closed_early", gid))
        assert (open_ids(quiet), newest(quiet, wid), money(quiet, gid)) == ([], before, ([], 410, 410))

    async def forget(client: Client) -> None:
        request = DeleteWorkflowExecutionRequest(namespace=client.namespace)
        request.workflow_execution.workflow_id = wid
        await client.workflow_service.delete_workflow_execution(request)

    def forgotten() -> bool:
        try:
            newest(quiet, wid)
        except RPCError:
            return True
        return False

    quiet.temporal(forget)
    wait_until(forgotten, 120)  # Temporal deletes in the background
    run = once(quiet)
    assert (run.code, said(run)) == (FINDINGS, of("settlement_missing", gid) + of("missing_workflow", gid))
    with running(quiet, "workflow_worker", "activity_worker"):
        wait_until(lambda: money(quiet, gid) == ([("not_started", 0)], 0, 0), 40)
        wait_until(lambda: open_ids(quiet) == [])
    run = once(quiet)
    assert (run.code, said(run), newest(quiet, wid)[0]) == (CLEAN, Counter(), WorkflowExecutionStatus.COMPLETED)


def test_a_closed_goal_whose_calls_are_settled_gets_no_workflow(quiet: Stack) -> None:
    tenant = quiet.tenant()
    recent, old = (goal(quiet, tenant, "cancelled", in_status=DAY) for _ in range(2))
    call(quiet, tenant, recent, "not_started", ended=930, settled=60)
    call(quiet, tenant, old, "not_started", ended=930, settled=2 * HOUR + 60)
    run = once(quiet)
    assert (run.code, said(run), open_ids(quiet)) == (CLEAN, Counter(), [])
    for gid in (recent, old):
        begin(quiet, goal_workflow_id(tenant, gid))
    assert said(once(quiet)) == of("orphan_workflow", old)


@pytest.mark.parametrize("state", ["quarantined", "waiting"])
def test_no_workflow_is_started_past_an_event_that_is_held(quiet: Stack, state: str) -> None:
    """D-59: also not for the money."""
    tenant = quiet.tenant()
    gid = goal(quiet, tenant, "cancelled", in_status=DAY)
    call(quiet, tenant, gid, None, ended=930)
    event = quiet.event(tenant, gid)
    if state == "quarantined":
        quarantine(quiet, event)
    for _ in range(2):
        found = said(once(quiet))
        assert found["settlement_missing", str(gid)] == 1 and ("missing_workflow", str(gid)) not in found
    assert open_ids(quiet) == []


# -- budget pauses ------------------------------------------------------------------------------------------------------
def paused(stack: Stack, tenant: uuid.UUID, seconds: int, *, due: int = DAY) -> uuid.UUID:
    gid = served(stack, tenant, age=30 * DAY, due=due)
    with tenant_transaction(stack.engines["owner"], tenant) as c:
        c.execute(
            text(
                "UPDATE goals SET status = 'paused_budget', interrupted_status = 'planning',"
                " status_entered_at = now() - make_interval(secs => :s) WHERE id = :g"
            ),
            {"s": seconds, "g": gid},
        )
    return gid


def test_a_budget_pause_that_nobody_ended_is_a_finding(quiet: Stack) -> None:
    active, suspended = quiet.tenant(), quiet.tenant("suspended")
    late = paused(quiet, active, PAUSE_LIMIT + 60)
    paused(quiet, active, PAUSE_LIMIT - 60)
    paused(quiet, suspended, PAUSE_LIMIT + DAY)
    run = once(quiet)
    assert (run.code, said(run)) == (FINDINGS, of("budget_pause_overdue", late))


def test_a_passed_deadline_in_a_budget_pause_is_no_finding(quiet: Stack) -> None:
    tenant = quiet.tenant()
    paused(quiet, tenant, DAY, due=-DAY)
    late = served(quiet, tenant, "running", due=-DAY)
    assert said(once(quiet)) == of("deadline_overdue", late)


def test_a_budget_pause_without_a_state_to_go_back_to_is_a_finding(stack: Stack) -> None:
    """The constraints of ``goals`` forbid such a row. A temporary copy without them stands in front of the table here."""
    tenant = stack.tenant()
    gid = goal(stack, tenant)
    with stack.engines["owner"].connect() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant)})
        c.execute(text("CREATE TEMP TABLE goals (LIKE public.goals) ON COMMIT DROP"))
        c.execute(text("INSERT INTO pg_temp.goals SELECT * FROM public.goals WHERE id = :g"), {"g": gid})
        looking = Monitor(stack.engines["owner"], None, Limits())  # type: ignore[arg-type]
        seen = {}
        for status in ("paused_budget", "paused"):
            for before in (None, "accepted", "blocked", "paused", "planning", "running"):
                c.execute(text("UPDATE pg_temp.goals SET status = :s, interrupted_status = :b"), {"s": status, "b": before})
                (one,) = looking._goals(c)
                seen[status, before] = one.pause_invalid
        looking.close()
        c.rollback()
    assert {k for k, bad in seen.items() if bad} == {("paused_budget", b) for b in (None, "accepted", "blocked", "paused")}


STATE_RULES = tuple(f"goals_interrupted_status_{name}" for name in ("origin", "presence", "values"))


@contextmanager
def without_the_state_rules(stack: Stack) -> Iterator[None]:
    """The throwaway database without the three constraints. The other tests use it too, so they come back with the same words."""
    read = "SELECT conname, pg_get_constraintdef(oid) AS rule FROM pg_constraint WHERE conrelid = 'goals'::regclass AND conname = ANY(:n)"

    def rules() -> dict[str, str]:
        return {r.conname: r.rule for r in stack.rows(read, n=list(STATE_RULES))}

    before = rules()
    assert set(before) == set(STATE_RULES)
    try:
        with stack.engines["owner"].begin() as c:
            for name in before:
                c.execute(text(f"ALTER TABLE goals DROP CONSTRAINT {name}"))
        yield
    finally:
        stack.empty()
        with stack.engines["owner"].begin() as c:
            for name, rule in before.items():
                c.exec_driver_sql(f"ALTER TABLE goals DROP CONSTRAINT IF EXISTS {name}, ADD CONSTRAINT {name} {rule}")
        assert rules() == before


def test_the_monitor_reports_a_budget_pause_without_a_state_to_go_back_to(quiet: Stack) -> None:
    """The report itself, by the real program and its own role, on stored rows."""
    active, suspended = quiet.tenant(), quiet.tenant("suspended")
    with without_the_state_rules(quiet):
        made: dict[tuple[str, str | None], uuid.UUID] = {}
        for status in ("paused_budget", "paused"):
            for before in (None, "accepted", "blocked", "paused", "planning", "running"):
                tenant = suspended if before == "blocked" else active
                made[status, before] = gid = served(quiet, tenant)
                with tenant_transaction(quiet.engines["owner"], tenant) as c:
                    c.execute(
                        text("UPDATE goals SET status = :s, interrupted_status = :b, status_entered_at = now() WHERE id = :g"),
                        {"s": status, "b": before, "g": gid},
                    )
        run = once(quiet)
        bad = [made["paused_budget", before] for before in (None, "accepted", "blocked", "paused")]
        assert (run.code, said(run)) == (FINDINGS, of("budget_pause_state_invalid", *bad))


# -- the whole round -----------------------------------------------------------------------------------------------------
def test_the_findings_about_money_are_said_without_temporal(quiet: Stack) -> None:
    tenant = quiet.tenant()
    gid = goal(quiet, tenant, "cancelled", in_status=DAY)
    call(quiet, tenant, gid, None, ended=930)
    call(quiet, tenant, gid, "overrun", n=2)
    lost(quiet, tenant, gid, range(3, 13))
    pause = paused(quiet, tenant, PAUSE_LIMIT + 60)
    run = once(quiet, REVENUEOS_TEMPORAL_ADDRESS="127.0.0.1:1")
    assert run.code == COULD_NOT_CHECK
    expected = of("settlement_missing", gid) + of("cost_overrun", gid) + of("budget_pause_overdue", pause)
    assert said(run) == expected + Counter({("model_calls_lost", ""): 1})


def test_the_test_limit_shortens_every_limit_and_its_absence_none() -> None:
    assert Limits.from_env({}) == Limits()
    assert (Limits().unsettled, Limits().budget_pause, Limits().overrun, Limits().lost_calls) == (900, PAUSE_LIMIT, 7 * DAY, DAY)
    short = Limits.from_env({"REVENUEOS_ENV": "test", monitor.TEST_MONITOR_LIMIT_ENV: "2000"})
    assert set(vars(short).values()) == {2.0}
