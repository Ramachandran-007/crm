"""The relay with a real Temporal dev server (S03 design, section 2). Implementer tests, no gate evidence (D-41)."""

from __future__ import annotations

import asyncio
import signal
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import text
from temporalio.api.enums.v1 import EventType
from temporalio.client import Client, WorkflowHandle
from temporalio.service import RPCError, RPCStatusCode
from workers_testkit import KILLED, FakeTemporal, Silent, Stack, wait_until

from revenueos_contracts import GOAL_WORKFLOW_ACTOR_ID
from revenueos_persistence import new_id, tenant_transaction
from revenueos_workers.config import RelaySettings
from revenueos_workers.consumer import Refused
from revenueos_workers.dispatcher import Dispatcher
from revenueos_workers.queue import OutboxQueue
from revenueos_workers.relay import Relay

SIGNALED = EventType.EVENT_TYPE_WORKFLOW_EXECUTION_SIGNALED
STARTED = EventType.EVENT_TYPE_WORKFLOW_EXECUTION_STARTED


def signals(stack: Stack, tenant: uuid.UUID, goal: uuid.UUID) -> list[bytes]:
    """The content of each signal of the goal's one run."""
    events = stack.history(tenant, goal)
    assert sum(e.event_type == STARTED for e in events) == 1
    assert events[0].workflow_execution_started_event_attributes.first_execution_run_id == run_id(stack, tenant, goal)
    found = [e.workflow_execution_signaled_event_attributes for e in events if e.event_type == SIGNALED]
    assert {(s.signal_name, s.identity) for s in found} <= {("goal_changed", "revenueos-relay")}
    return [p.data for s in found for p in s.input.payloads]


def run_id(stack: Stack, tenant: uuid.UUID, goal: uuid.UUID) -> str:
    return str(stack.of_goal(tenant, goal, lambda h: h.describe()).run_id)


def receipt(stack: Stack, tenant: uuid.UUID, event: uuid.UUID, consumer: str) -> None:
    with tenant_transaction(stack.engines["app"], tenant) as c:
        c.execute(
            text("INSERT INTO consumer_inbox (tenant_id, consumer, event_id, outcome) VALUES (:t, :c, :e, 'applied')"),
            {"t": tenant, "c": consumer, "e": event},
        )


@contextmanager
def outage(stack: Stack, down: str, up: str) -> Iterator[None]:
    stack.compose(down, "temporal")
    try:
        yield
    finally:
        stack.compose(up, "temporal")
        wait_until(lambda: answers(stack), 60)


def answers(stack: Stack) -> bool:
    async def health(c: Client) -> bool:
        return bool(await c.service_client.check_health(timeout=timedelta(seconds=2)))

    try:
        return stack.temporal(health)
    except (RPCError, RuntimeError):
        return False


# -- refusals to start -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    "subscribed",
    ["c.SUBSCRIBED * 2", "()", "(type('P', (c.SUBSCRIBED[0],), {'name': 'delivery_probe'}),)",
     "(type('P', (c.SUBSCRIBED[0],), {'name': 'other'}),)",
     "(*c.SUBSCRIBED, type('P', (c.SUBSCRIBED[0],), {'name': 'delivery_probe'}))"],
)  # fmt: skip
def test_n3_16_a_second_a_retired_or_an_unknown_consumer_refuses(stack: Stack, subscribed: str) -> None:
    event = stack.new_event()
    code = f"import revenueos_workers.cli as c; c.SUBSCRIBED = {subscribed}; raise SystemExit(c.relay_main(['--once']))"
    run = stack.run_code(code)
    assert (run.code, run.err, run.records) == (3, "profile_safety_refused:consumers\n", [])
    assert stack.row(event).attempts == 0


# -- one workflow per goal ---------------------------------------------------------------------------
def test_one_run_per_goal_with_ids_and_the_version_only(stack: Stack) -> None:
    tenant, other = stack.tenant(), stack.tenant()
    mark = "MARKER" + uuid.uuid4().hex
    goal, second = stack.goal(tenant, intent=mark), stack.goal(other)
    events = [stack.event(tenant, goal, 1, {mark: mark}), stack.event(tenant, goal, 2), stack.event(other, second)]
    assert (run := stack.relay()).code == 0
    assert mark not in run.out + run.err
    assert sorted(stack.inbox()) == sorted(events)
    assert {r.consumer for r in stack.rows("SELECT consumer FROM consumer_inbox")} == {"workflow_starter"}
    assert signals(stack, tenant, goal) == [b"1", b"2"]
    assert signals(stack, other, second) == [b"1"]
    history = stack.history(tenant, goal)
    start = history[0].workflow_execution_started_event_attributes
    assert (start.workflow_type.name, start.task_queue.name, start.identity) == ("GoalWorkflow", "goal_control", "revenueos-relay")
    assert [p.data.decode() for p in start.input.payloads] == [f'{{"tenant_id":"{tenant}","goal_id":"{goal}"}}']
    assert not start.memo.fields and not start.search_attributes.indexed_fields and not start.header.fields
    assert not start.HasField("workflow_execution_timeout") or start.workflow_execution_timeout.ToSeconds() == 0
    assert mark not in str(history)


# From each event to the next: type, state before, state after, reason. Two goals reach every event type of S04.
SYSTEM_EVENTS = {
    "goal.planning_started", "goal.plan_accepted", "goal.blocked", "goal.budget_paused", "goal.budget_expired", "goal.failed",
}  # fmt: skip
LIVES = [
    [
        ("goal.planning_started", "accepted", "planning", "workflow_started"),
        ("goal.plan_accepted", "planning", "running", "plan_accepted"),
        ("goal.budget_paused", "running", "paused_budget", "cost_overrun"),
        ("goal.resumed", "paused_budget", "running", "operator_request"),
        ("goal.blocked", "running", "blocked", "task_not_done"),
        ("goal.failed", "blocked", "failed", "deadline_passed"),
    ],
    [
        ("goal.planning_started", "accepted", "planning", "workflow_started"),
        ("goal.budget_paused", "planning", "paused_budget", "budget_not_available"),
        ("goal.budget_expired", "paused_budget", "cancelled", "budget_pause_expired"),
    ],
]


def system_event(stack: Stack, tenant: uuid.UUID, goal: uuid.UUID, version: int, change: tuple[str, ...], **columns: Any) -> uuid.UUID:
    kind, before, after, reason = change
    actor = {"actor_type": "system", "actor_id": GOAL_WORKFLOW_ACTOR_ID} if kind in SYSTEM_EVENTS else {}
    payload = {"from_status": before, "to_status": after, "reason_code": reason}
    return stack.event(tenant, goal, version, payload, **({"event_type": kind, "causation_id": new_id()} | actor | columns))


@pytest.mark.parametrize("life", LIVES, ids=["to failed", "to cancelled"])
def test_every_event_of_s04_reaches_the_workflow_in_order(stack: Stack, life: list[tuple[str, ...]]) -> None:
    tenant = stack.tenant()
    goal = stack.goal(tenant)
    events = [stack.event(tenant, goal)]
    events += [system_event(stack, tenant, goal, n, change) for n, change in enumerate(life, 2)]
    assert (run := stack.relay()).code == 0 and run.outcomes() == ["acknowledged"] * len(events)
    assert stack.inbox() == events
    assert signals(stack, tenant, goal) == [str(n).encode() for n in range(1, len(events) + 1)]
    assert not any(word in run.out for word in ("cost_overrun", "budget_not_available", "task_not_done"))


@pytest.mark.parametrize(
    ("change", "columns"),
    [
        (("goal.plan_accepted", "planning", "running", "operator_request"), {}),
        (("goal.plan_accepted", "running", "running", "plan_accepted"), {}),
        (("goal.failed", "paused_budget", "failed", "deadline_passed"), {}),
        (("goal.budget_expired", "paused_budget", "failed", "budget_pause_expired"), {}),
        (("goal.plan_accepted", "planning", "running", "plan_accepted"), {"actor_type": "human", "actor_id": "synthetic-1"}),
        (("goal.plan_changed", "planning", "running", "plan_accepted"), {}),
    ],
    ids=["reason", "from", "failed from a budget pause", "to", "a person", "type"],
)  # fmt: skip
def test_an_s04_event_that_the_contract_does_not_know_is_quarantined(
    stack: Stack, change: tuple[str, ...], columns: dict[str, Any]
) -> None:
    tenant = stack.tenant()
    goal = stack.goal(tenant)
    stack.event(tenant, goal)
    bad = system_event(stack, tenant, goal, 2, change, **({"actor_type": "system", "actor_id": GOAL_WORKFLOW_ACTOR_ID} | columns))
    stack.relay()
    row = stack.row(bad)
    assert (row.quarantine_reason, row.last_error_code, row.attempts) == ("rejected", "event_invalid", 1)
    assert signals(stack, tenant, goal) == [b"1"]


def test_sec36_a_late_event_after_the_workflow_has_ended_is_success_without_a_new_run(stack: Stack) -> None:
    tenant = stack.tenant()
    goal = stack.goal(tenant)
    stack.event(tenant, goal)
    assert stack.relay().code == 0
    first = run_id(stack, tenant, goal)
    stack.of_goal(tenant, goal, lambda h: h.terminate(reason="test"))
    late = stack.event(tenant, goal, 2)
    assert (run := stack.relay()).code == 0 and run.outcomes() == ["acknowledged"]
    assert stack.row(late).attempts == 1
    assert run_id(stack, tenant, goal) == first


# -- crashes between the parts (W5, S03-SEC-35) ----------------------------------------------------------
@pytest.mark.parametrize(
    ("point", "receipts", "told"),
    [("relay_kill_after_signal", 0, 2), ("consumer_kill_before_commit", 0, 2), ("relay_kill_after_deliver", 1, 1),
     ("relay_kill_before_ack_commit", 1, 1), ("relay_kill_after_ack", 1, 1)],
)  # fmt: skip
def test_w5_a_kill_between_the_parts_loses_and_repeats_nothing(stack: Stack, point: str, receipts: int, told: int) -> None:
    tenant = stack.tenant()
    goal = stack.goal(tenant)
    event = stack.event(tenant, goal)
    assert stack.relay(REVENUEOS_FAULT_INJECT=point).code == KILLED
    assert len(stack.inbox()) == receipts
    first = run_id(stack, tenant, goal)
    stack.end_leases()
    assert stack.relay().code == 0
    row = stack.row(event)
    assert row.published_at is not None and row.delivered_by == "workflow_starter"
    assert stack.inbox() == [event]
    assert run_id(stack, tenant, goal) == first
    assert signals(stack, tenant, goal) == [b"1"] * told  # a repeated signal is only one more read


# -- outage (W9, SR-103, S03-SEC-32) -----------------------------------------------------------------------
@pytest.mark.parametrize(("down", "up"), [("pause", "unpause"), ("kill", "start")])
def test_w9_an_outage_costs_no_attempt_and_the_relay_pauses(stack: Stack, down: str, up: str) -> None:
    tenants = [stack.tenant() for _ in range(3)]
    before = [stack.event(t, stack.goal(t)) for t in tenants]
    relay = stack.start("relay", REVENUEOS_RELAY_POLL_INTERVAL_MS="50")
    try:
        wait_until(lambda: len(stack.inbox()) == 3)
        with outage(stack, down, up):
            events = [stack.event(t, stack.goal(t)) for t in tenants for _ in range(2)]
            time.sleep(20)
            for event in events:
                row = stack.row(event)
                assert (row.published_at, row.quarantined_at, row.last_error_code) == (None, None, None)
                assert row.attempts == (row.claim_token is not None)  # 1 only while the claim is in hand
        wait_until(lambda: len(stack.inbox()) == 9, 90)
    finally:
        relay.send_signal(signal.SIGTERM)
        run = stack.finish(relay)
    assert run.code == 0
    pauses = [r["wait_ms"] for r in run.of("temporal_unavailable")]
    assert len(pauses) >= 3 and pauses == [min(1000 * 2**n, 60_000) for n in range(len(pauses))]
    assert set(run.outcomes()) == {"acknowledged", "released"}
    assert sorted(stack.inbox()) == sorted(before + events)
    assert {stack.row(e).attempts for e in before + events} == {1}


def test_once_says_that_temporal_is_away(stack: Stack) -> None:
    event = stack.new_event()
    run = stack.relay(REVENUEOS_TEMPORAL_ADDRESS="127.0.0.1:1")
    assert (run.code, run.err, run.outcomes()) == (8, "", ["released"])
    assert (stack.row(event).attempts, stack.inbox()) == (0, [])


def test_sec34_no_transaction_is_open_during_the_call_and_it_ends_after_4_seconds(stack: Stack) -> None:
    warm = stack.new_event()
    relay = stack.start("relay", REVENUEOS_RELAY_POLL_INTERVAL_MS="50")
    sql = text("SELECT application_name, state, extract(epoch FROM clock_timestamp() - state_change) FROM pg_stat_activity WHERE usename = current_user"
               " AND application_name LIKE 'revenueos-relay%'")  # fmt: skip
    try:
        wait_until(lambda: warm in stack.inbox())
        with outage(stack, "pause", "unpause"):
            event = stack.new_event()
            wait_until(lambda: stack.row(event).claim_token is not None)
            started, seen = time.monotonic(), []
            while stack.row(event).claim_token is not None:
                for role in ("relay", "app"):
                    with stack.engines[role].connect() as c:
                        seen += [tuple(r) for r in c.execute(sql)]
                time.sleep(0.05)
            held = time.monotonic() - started
    finally:
        relay.send_signal(signal.SIGTERM)
        assert stack.finish(relay).code == 0
    assert 3.3 <= held <= 4.7
    # Between two statements of the check or the give-back the state can be seen for a moment. A transaction
    # that stayed open during the call would be seen with up to 4 s.
    assert len(seen) > 20 and max([age for _, state, age in seen if state != "idle"], default=0) < 0.3
    assert {name for name, _, _ in seen} == {"revenueos-relay", "revenueos-relay-dispatcher"}


# -- each answer on the wire (S03-SEC-33, N3-25); the server is fake, the relay process is real -------------
def marked_events(stack: Stack) -> tuple[list[uuid.UUID], str]:
    """Two events of two tenants, with a marker in the goal and in the payload that no log may show (S03-SEC-49)."""
    mark, events = "MARKER" + uuid.uuid4().hex, []
    for _ in range(2):
        tenant = stack.tenant()
        events.append(stack.event(tenant, stack.goal(tenant, intent=mark), 1, {mark: mark}))
    return events, mark


@pytest.mark.parametrize("answer", [14, 4, 1, 8, "hang", "drop"])
def test_sec33_an_outage_gives_the_whole_batch_back(stack: Stack, answer: int | str) -> None:
    events, mark = marked_events(stack)
    with FakeTemporal(answer) as fake:
        run = stack.relay(REVENUEOS_TEMPORAL_ADDRESS=fake.address)
    assert (run.code, run.outcomes(), fake.calls) == (8, ["released", "released"], 1), run.records
    assert mark not in run.out + run.err
    for event in events:
        row = stack.row(event)
        assert (row.attempts, row.last_error_code, row.claim_token, row.quarantined_at) == (0, None, None, None)
    assert stack.inbox() == []


@pytest.mark.parametrize("status", [s for s in RPCStatusCode if s.value not in (0, 1, 4, 6, 8, 14)], ids=lambda s: s.name)
def test_sec33_a_refusal_lets_the_other_event_go_on(stack: Stack, status: RPCStatusCode) -> None:
    _, mark = marked_events(stack)
    with FakeTemporal(status.value) as fake:
        run = stack.relay(REVENUEOS_TEMPORAL_ADDRESS=fake.address)
    assert (run.code, sorted(run.outcomes()), fake.calls) == (4, ["acknowledged", "refused"], 2), run.records
    assert mark not in run.out + run.err
    ((attempts, code, quarantined),) = stack.rows(
        "SELECT attempts, last_error_code, quarantined_at FROM outbox_events WHERE published_at IS NULL"
    )
    assert (attempts, code, quarantined) == (1, f"temporal_{status.name.lower()}", None)


def test_sec33_already_exists_is_success(stack: Stack) -> None:
    event = stack.new_event()
    with FakeTemporal(6) as fake:
        run = stack.relay(REVENUEOS_TEMPORAL_ADDRESS=fake.address)
    assert (run.code, run.outcomes(), stack.inbox()) == (0, ["acknowledged"], [event])


# -- refusals of one workflow (SR-116, N3-24, N3-26, S03-SEC-65) ----------------------------------------------
def test_n3_24_a_workflow_at_its_signal_limit_delays_only_its_own_events(stack: Stack) -> None:
    """10 000 signals and no worker: the real server refuses with INVALID_ARGUMENT."""
    tenant, other = stack.tenant(), stack.tenant()
    goal = stack.goal(tenant)
    stack.event(tenant, goal)
    assert stack.relay().code == 0

    async def flood(handle: WorkflowHandle[Any, Any]) -> None:
        room = asyncio.Semaphore(50)

        async def one() -> None:
            async with room:
                await handle.signal("goal_changed", 1)

        await asyncio.gather(*(one() for _ in range(9_999)))

    stack.of_goal(tenant, goal, flood)
    held, fine = stack.event(tenant, goal, 2), stack.new_event(other)
    run = stack.relay(REVENUEOS_RELAY_TEST_REFUSAL_WAIT_MS="100")
    assert run.code == 4
    (refused,) = [r for r in run.of("delivery") if r["event_id"] == str(held)]
    assert (refused["outcome"], refused["error_code"], refused["wait_ms"]) == ("refused", "temporal_invalid_argument", 1000)
    row = stack.row(held)
    assert (row.attempts, row.quarantined_at, row.claim_token) == (1, None, None)
    assert row.last_error_code == "temporal_invalid_argument"
    assert stack.row(fine).published_at is not None
    stack.of_goal(tenant, goal, lambda h: h.terminate(reason="test"))  # it takes signals no more; the event is not lost
    stack.skip_waits()
    assert stack.relay().code == 0
    assert stack.row(held).published_at is not None


def test_n3_26_twenty_refusals_do_not_quarantine_and_four_kills_do(stack: Stack) -> None:
    class No(Silent):
        def tell(self, event: Any, timeout_seconds: float) -> None:
            raise Refused("temporal_internal")

    tenant = stack.tenant()
    bad, waits = stack.new_event(tenant), []
    settings = RelaySettings()
    relay = Relay(
        OutboxQueue(stack.engines["relay"], settings), Dispatcher(stack.engines["app"], No(), timeout_seconds=10), settings
    )
    for n in range(1, 21):
        assert relay.run_once() == 4
        row = stack.row(bad)
        assert (row.attempts, row.quarantined_at, row.last_error_code) == (min(n, 4), None, "temporal_internal")
        ((left,),) = stack.rows("SELECT extract(epoch FROM next_attempt_at - now()) FROM outbox_events WHERE id = :e", e=bad)
        waits.append(float(left))
        stack.skip_waits()
    for left, want in zip(waits, [1, 2, 4] + [300] * 17, strict=True):
        assert want - 1 < left <= want
    fault = {"REVENUEOS_FAULT_INJECT": "relay_poison_kill", "REVENUEOS_FAULT_EVENT_ID": str(bad)}
    good = stack.new_event()
    for n in range(4):
        assert stack.row(bad).attempts == 4 + n
        assert stack.relay(**fault).code == KILLED
        stack.end_leases()
    run = stack.relay(**fault)
    assert run.code == 5 and "sweep_quarantined" in run.outcomes()
    assert stack.row(bad).quarantine_reason == "attempts_exhausted"
    assert stack.row(good).published_at is not None


def test_sec65c_kills_and_refusals_in_turn_never_quarantine(stack: Stack) -> None:
    """The limit that SR-124 accepts: at most one kill for each wait after a refusal; others are delivered."""
    bad = stack.new_event()
    only = {"REVENUEOS_FAULT_EVENT_ID": str(bad)}
    for _ in range(6):
        assert stack.relay(REVENUEOS_FAULT_INJECT="relay_poison_kill", **only).code == KILLED
        stack.end_leases()
        good = stack.new_event()
        run = stack.relay(REVENUEOS_FAULT_INJECT="relay_error_before_signal", **only)
        assert run.code == 4 and sorted(run.outcomes()) == ["acknowledged", "refused"]
        assert [r["error_code"] for r in run.of("delivery") if r["outcome"] == "refused"] == ["call_error"]
        assert stack.row(good).published_at is not None
        assert (stack.row(bad).attempts <= 4, stack.row(bad).quarantined_at) == (True, None)
        stack.skip_waits()
    assert stack.relay().code == 0


# -- the event before (SR-121, N3-17, S03-SEC-31) ----------------------------------------------------------------
@pytest.mark.parametrize(("consumer", "delivered"), [("delivery_probe", True), ("workflow_starter", True), ("other_probe", False)])
def test_n3_17_only_the_live_and_the_retired_consumer_count(stack: Stack, consumer: str, delivered: bool) -> None:
    tenant = stack.tenant()
    goal = stack.goal(tenant)
    first = stack.event(tenant, goal)
    receipt(stack, tenant, first, consumer)
    with stack.engines["relay"].begin() as c:  # as the relay of that time left it
        c.execute(text("UPDATE outbox_events SET published_at = now(), delivered_by = :c, attempts = 1 WHERE id = :e"),
                  {"c": consumer, "e": first})  # fmt: skip
    paused = stack.event(tenant, goal, 2)
    run = stack.relay()
    row = stack.row(paused)
    if delivered:
        assert (run.code, run.outcomes(), row.delivered_by) == (0, ["acknowledged"], "workflow_starter")
        assert signals(stack, tenant, goal) == [b"2"]  # signal-with-start: the workflow reads the goal anyway
    else:
        assert (run.code, run.outcomes()) == (5, ["quarantined_rejected"])
        assert row.last_error_code == "predecessor_missing"
    assert len(stack.rows("SELECT 1 FROM consumer_inbox WHERE consumer = :c AND event_id = :e", c=consumer, e=first)) == 1


def test_an_s02_event_with_a_receipt_but_no_acknowledgement_is_delivered_again(stack: Stack) -> None:
    """The S02 relay died between receipt and acknowledgement; the live consumer has not seen the event."""
    tenant = stack.tenant()
    goal = stack.goal(tenant)
    event = stack.event(tenant, goal)
    receipt(stack, tenant, event, "delivery_probe")
    assert stack.relay().code == 0
    assert stack.row(event).delivered_by == "workflow_starter"
    assert signals(stack, tenant, goal) == [b"1"]
