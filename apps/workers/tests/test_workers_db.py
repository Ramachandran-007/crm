"""The real commands against a throwaway PostgreSQL. Case numbers: design sections 4, 6 and 10.7."""

from __future__ import annotations

import json
import signal
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest
import sqlalchemy.exc as sa_exc
from sqlalchemy import text
from workers_testkit import KILLED, LOCAL, OTHER_DB, Silent, Stack, wait_until

from revenueos_persistence import tenant_transaction
from revenueos_persistence.held_events import held_events
from revenueos_workers.config import RelaySettings
from revenueos_workers.dispatcher import Dispatcher
from revenueos_workers.queue import Claim, OutboxQueue

FAST = {"REVENUEOS_RELAY_BACKOFF_CAP_S": "1"}


def published(stack: Stack, event: uuid.UUID) -> bool:
    row = stack.row(event)
    done = row.published_at is not None
    assert (row.delivered_by == "workflow_starter") is done
    if done:
        assert (row.claim_token, row.claimed_until, row.last_error_code) == (None, None, None)
    return done


def queue(stack: Stack, **settings: int) -> OutboxQueue:
    return OutboxQueue(stack.engines["relay"], RelaySettings(**settings))


def dispatcher(stack: Stack, consumer: Silent | None = None, timeout: int = 10) -> Dispatcher:
    return Dispatcher(stack.engines["app"], consumer or Silent(), timeout_seconds=timeout)


# -- normal work ---------------------------------------------------------------------------------
def test_delivers_everything_once_and_again_finds_nothing(stack: Stack) -> None:
    tenants = [stack.tenant() for _ in range(3)]
    events = [stack.new_event(t) for t in tenants for _ in range(4)]
    run = stack.relay()
    assert (run.code, run.err) == (0, "")
    assert run.outcomes() == ["acknowledged"] * 12  # N-45: one record per state change
    assert sorted(stack.inbox()) == sorted(events)
    assert all(published(stack, e) and stack.row(e).attempts == 1 for e in events)
    again = stack.relay()
    assert (again.code, again.outcomes()) == (0, [])
    assert len(stack.inbox()) == 12


def test_n31_versions_in_order_and_n33_share_per_tenant(stack: Stack) -> None:
    busy, quiet = stack.tenant(), stack.tenant()
    goal = stack.goal(busy)
    versions = [stack.event(busy, goal, v) for v in range(1, 6)]
    others = [stack.new_event(busy) for _ in range(8)]
    last = stack.new_event(quiet)
    q = queue(stack)
    first = q.claim()
    assert [c.tenant_id for c in first].count(busy) == 3
    assert last in [c.event_id for c in first]
    assert [c.event_id for c in first if c.aggregate_id == goal] == versions[:1]
    assert all(q.give_back(c) for c in first)
    assert stack.relay().code == 0
    order = stack.inbox()
    assert [e for e in order if e in versions] == versions
    assert len(order) == len(versions) + len(others) + 1


def test_d50_suspended_tenant_is_delivered(stack: Stack) -> None:
    event = stack.new_event(stack.tenant(status="suspended"))
    assert stack.relay().code == 0
    assert published(stack, event)


def test_loop_mode_delivers_new_events_and_stops_on_sigterm(stack: Stack) -> None:
    process = stack.start("relay", REVENUEOS_RELAY_POLL_INTERVAL_MS="50")
    try:
        for _ in range(2):
            event = stack.new_event()
            wait_until(lambda e=event: published(stack, e))
    finally:
        process.send_signal(signal.SIGTERM)
    run = stack.finish(process)
    assert (run.code, run.err, len(run.of("stop"))) == (0, "", 1)


def test_loop_mode_goes_on_after_its_connections_are_cut(stack: Stack) -> None:
    process = stack.start("relay", REVENUEOS_RELAY_POLL_INTERVAL_MS="50")
    try:
        first = stack.new_event()
        wait_until(lambda: published(stack, first))
        for role in ("relay", "app"):
            with stack.engines[role].connect() as c:
                cut = text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
                           " WHERE usename = current_user AND application_name LIKE 'revenueos-relay%'")  # fmt: skip
                assert c.execute(cut).scalars().all() == [True]
        second = stack.new_event()
        wait_until(lambda: published(stack, second))
    finally:
        process.send_signal(signal.SIGTERM)
    run = stack.finish(process)
    assert run.code == 0
    assert run.outcomes() == ["acknowledged"] * 2


# -- crashes (design section 4) ------------------------------------------------------------------
@pytest.mark.parametrize(
    ("point", "claimed", "inbox", "done"),
    [
        ("relay_kill_before_claim", False, 0, False),  # K1
        ("relay_kill_before_claim_commit", False, 0, False),  # K2
        ("relay_kill_after_claim", True, 0, False),  # K3
        ("relay_kill_after_signal", True, 0, False),  # W5: Temporal knows, no receipt
        ("consumer_kill_before_commit", True, 0, False),  # K4
        ("relay_kill_after_deliver", True, 1, False),  # K5
        ("relay_kill_before_ack_commit", True, 1, False),  # K6
        ("relay_kill_after_ack", False, 1, True),  # K7
    ],
)
def test_n56_killed_at_each_point_then_recovered(stack: Stack, point: str, claimed: bool, inbox: int, done: bool) -> None:
    event = stack.new_event()
    assert stack.relay(REVENUEOS_FAULT_INJECT=point).code == KILLED
    row = stack.row(event)
    assert (row.claim_token is not None, len(stack.inbox()), published(stack, event)) == (claimed, inbox, done)
    if claimed:
        waiting = stack.relay()
        assert (waiting.code, waiting.outcomes()) == (4, [])  # the dead relay's lease still holds
        stack.end_leases()
    run = stack.relay()
    assert (run.code, run.outcomes()) == (0, [] if done else ["acknowledged"])
    assert stack.inbox() == [event]
    assert published(stack, event)
    assert stack.row(event).attempts == (2 if claimed else 1)


def test_k9_an_event_that_kills_the_relay_is_stopped_by_the_sweep(stack: Stack) -> None:
    bad, good = stack.new_event(), stack.new_event()
    fault = {"REVENUEOS_FAULT_INJECT": "relay_poison_kill", "REVENUEOS_FAULT_EVENT_ID": str(bad)}
    for _ in range(8):
        assert stack.relay(**fault).code == KILLED
        stack.end_leases()
    run = stack.relay(**fault)
    assert run.code == 5
    assert "sweep_quarantined" in run.outcomes()
    assert run.of("delivery")[0]["alert"] == "event_quarantined"
    row = stack.row(bad)
    assert (row.quarantine_reason, row.attempts, row.claim_token) == ("attempts_exhausted", 8, None)
    # The good event shared only its first batch with the bad one, so it lost one attempt, not all.
    assert published(stack, good)
    assert stack.row(good).attempts == 2
    assert stack.inbox() == [good]


def test_k9_a_retry_is_claimed_alone(stack: Stack) -> None:
    events = [stack.new_event() for _ in range(3)]
    q = queue(stack)
    assert len(q.claim()) == 3
    stack.end_leases()
    fresh = stack.new_event()
    assert [c.event_id for c in q.claim(retry=True)] == events[:1]
    assert [c.event_id for c in q.claim()] == [fresh]
    assert [c.event_id for c in queue(stack).claim(retry=True)] == events[1:2]


# -- leases --------------------------------------------------------------------------------------
def test_n58_a_lease_that_ends_during_the_work_cannot_acknowledge(stack: Stack) -> None:
    event = stack.new_event()
    run = stack.relay(REVENUEOS_FAULT_INJECT="relay_slow_past_lease", REVENUEOS_RELAY_TEST_LEASE_MS="300")
    # The late acknowledgement changed nothing; the next pass delivered it again as a duplicate.
    assert (run.code, run.outcomes()) == (0, ["lease_lost", "acknowledged"])
    assert stack.inbox() == [event]
    assert stack.row(event).attempts == 2


def test_n58_a_second_relay_takes_over_and_the_first_loses(stack: Stack) -> None:
    event = stack.new_event()
    slow = stack.start(
        "relay", "--once", REVENUEOS_FAULT_INJECT="relay_slow_past_lease", REVENUEOS_RELAY_TEST_LEASE_MS="4000"
    )
    wait_until(lambda: stack.inbox() == [event])  # delivered, not acknowledged
    other = stack.start("relay", REVENUEOS_RELAY_POLL_INTERVAL_MS="20")
    first = stack.finish(slow)
    other.send_signal(signal.SIGTERM)
    second = stack.finish(other)
    assert (first.code, first.outcomes()) == (0, ["lease_lost"])
    assert (second.code, second.outcomes()) == (0, ["acknowledged"])
    assert stack.inbox() == [event]
    assert stack.row(event).attempts == 2


def test_n29_n30_only_the_live_token_changes_the_row(stack: Stack) -> None:
    event = stack.new_event()
    tenant = stack.row(event).tenant_id
    q = queue(stack, lease_ms=300)
    (old,) = q.claim()
    dispatcher(stack).deliver(tenant, event)

    def nothing_works(claim: Claim) -> bool:
        before = stack.row(event)
        tries = [q.acknowledge(claim, "workflow_starter"), q.fail(claim, "db_error"), q.refuse(claim, "call_error"),
                 q.quarantine(claim, "rejected", "event_invalid"), q.give_back(claim)]  # fmt: skip
        return not any(tries) and stack.row(event) == before

    assert nothing_works(old._replace(token=uuid.uuid4()))
    time.sleep(0.4)
    assert nothing_works(old)  # over, and nobody else has claimed it
    (new,) = queue(stack).claim(retry=True)
    assert new.token != old.token
    assert nothing_works(old)
    assert queue(stack).acknowledge(new, "workflow_starter")
    assert nothing_works(new)  # published is the end


def test_duplicates_are_success_without_a_second_row(stack: Stack) -> None:
    tenant = stack.tenant()
    event = stack.new_event(tenant)
    d = dispatcher(stack)
    assert [d.deliver(tenant, event) for _ in range(3)] == [True, False, False]
    results: list[bool] = []
    other = stack.new_event(tenant)
    threads = [threading.Thread(target=lambda: results.append(dispatcher(stack).deliver(tenant, other))) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [False] * 5 + [True]
    assert stack.inbox() == [event, other]


# -- competition ---------------------------------------------------------------------------------
def test_n28_four_claimers_never_share_an_event(stack: Stack) -> None:
    """100 rounds; every second one with retries, where all four want the same single event."""
    tenants = [stack.tenant() for _ in range(4)]
    events = {stack.new_event(t) for t in tenants for _ in range(2)}
    queues = [queue(stack) for _ in range(4)]
    reset = text("UPDATE outbox_events SET claim_token = NULL, claimed_until = NULL, attempts = :n")
    for i in range(100):
        retry = i % 2 == 1
        with stack.engines["relay"].begin() as c:
            c.execute(reset, {"n": int(retry)})
        barrier, taken = threading.Barrier(4), []

        def claim(q: OutboxQueue, barrier: threading.Barrier = barrier, taken: list[uuid.UUID] = taken,
                  retry: bool = retry) -> None:  # fmt: skip
            barrier.wait()
            taken.extend(c.event_id for c in q.claim(retry=retry))

        threads = [threading.Thread(target=claim, args=(q,)) for q in queues]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert taken
        assert len(taken) == len(set(taken))
        assert set(taken) <= events


def test_n57_four_relays_with_a_short_lease_while_events_arrive(stack: Stack) -> None:
    tenants = [stack.tenant() for _ in range(3)]
    # 20 ms is about one delivery, so many leases are lost; the default 8 attempts would not always do.
    env = {"REVENUEOS_RELAY_TEST_LEASE_MS": "20", "REVENUEOS_RELAY_POLL_INTERVAL_MS": "10",
           "REVENUEOS_RELAY_MAX_ATTEMPTS": "50", **FAST}  # fmt: skip
    relays = [stack.start("relay", **env) for _ in range(4)]
    goals: list[list[uuid.UUID]] = []
    try:
        for i in range(24):
            tenant = tenants[i % 3]
            goal = stack.goal(tenant)
            goals.append([stack.event(tenant, goal, v) for v in (1, 2, 3)])
        # 180 s is only the longest wait: 60 s were once too short in a run of the whole suite on a very busy machine (load 17).
        wait_until(lambda: not stack.rows("SELECT 1 FROM outbox_events WHERE published_at IS NULL"), 180)
    finally:
        for p in relays:
            p.send_signal(signal.SIGTERM)
        runs = [stack.finish(p) for p in relays]
    assert [r.code for r in runs] == [0] * 4
    order = stack.inbox()
    assert len(order) == len(set(order)) == 72
    for versions in goals:
        assert [e for e in order if e in versions] == versions
    records = [r for run in runs for r in run.of("delivery")]
    assert sum(r["outcome"] == "acknowledged" for r in records) == 72
    attempts = stack.rows("SELECT sum(attempts) AS n FROM outbox_events")[0].n
    assert 72 <= len(records) <= attempts


# -- failures and quarantine ---------------------------------------------------------------------
def test_n34_always_failing_event_stops_after_all_attempts(stack: Stack) -> None:
    tenant = stack.tenant()
    goal = stack.goal(tenant)
    bad, held = stack.event(tenant, goal), stack.event(tenant, goal, 2)
    good = stack.new_event(tenant)
    fault = {"REVENUEOS_FAULT_INJECT": "consumer_error", "REVENUEOS_FAULT_EVENT_ID": str(bad)}
    outcomes = []
    for attempt in range(1, 9):
        run = stack.relay(**fault)
        assert run.code == (4 if attempt < 8 else 5)
        outcomes += [r for r in run.of("delivery") if r["event_id"] == str(bad)]
        row = stack.row(bad)
        assert (row.attempts, row.claim_token, row.last_error_code) == (attempt, None, "consumer_error")
        if attempt < 8:
            (wait,) = stack.rows(
                "SELECT extract(epoch FROM next_attempt_at - now()) AS s FROM outbox_events WHERE id = :e", e=bad
            )
            assert 2 ** (attempt - 1) - 1.5 < wait.s <= 2 ** (attempt - 1)
            stack.skip_waits()
    assert [r["outcome"] for r in outcomes] == ["failed"] * 7 + ["quarantined_attempts_exhausted"]
    assert outcomes[-1]["alert"] == "event_quarantined"
    assert outcomes[0]["exc_type"] == "InjectedConsumerError"
    assert (row.quarantine_reason, row.quarantined_at is not None) == ("attempts_exhausted", True)
    assert stack.inbox() == [good]  # the later version of the same goal is held, all others go on
    assert stack.row(held).attempts == 0
    with stack.engines["inspector"].connect() as conn:
        assert [(h.event_id, h.finding) for h in held_events(conn)] == [(bad, "quarantined")]
    assert stack.script(LOCAL / "s02-operator.sh", "check-events").returncode == 3


def test_n35_n62_rejected_at_once(stack: Stack) -> None:
    tenant, other = stack.tenant(), stack.tenant()
    bad = {
        stack.event(tenant, stack.goal(other)): "aggregate_not_found",
        stack.event(tenant, uuid.uuid4()): "aggregate_not_found",
        stack.new_event(tenant, event_type="goal.unknown"): "event_invalid",
        stack.new_event(tenant, event_version=2): "event_invalid",
        stack.new_event(tenant, extra={"outbound_enabled": True}): "event_invalid",
        stack.new_event(tenant, extra={"ratio": 0.5}): "event_invalid",
        stack.event(tenant, stack.goal(tenant), 2): "predecessor_missing",
    }
    good = stack.new_event(other)
    run = stack.relay()
    assert run.code == 5
    assert sorted(run.outcomes()) == ["acknowledged"] + ["quarantined_rejected"] * 7
    for event, code in bad.items():
        row = stack.row(event)
        assert (row.quarantine_reason, row.last_error_code, row.attempts) == ("rejected", code, 1)
    assert stack.inbox() == [good]


def test_an_event_id_of_another_tenant_is_not_found(stack: Stack) -> None:
    from revenueos_workers.dispatcher import Rejected

    event = stack.new_event()
    with pytest.raises(Rejected, match="event_not_found"):
        dispatcher(stack).deliver(stack.tenant(), event)
    assert stack.inbox() == []


def test_a_receipt_is_written_only_after_the_consumer_was_told(stack: Stack) -> None:
    from revenueos_workers.consumer import Refused, ServiceUnavailable
    from revenueos_workers.dispatcher import DeliveryFailed

    class Told(Silent):
        answer: Exception | None = None
        times = 0

        def tell(self, event, timeout_seconds) -> None:  # type: ignore[no-untyped-def]
            assert stack.inbox() == []
            self.times += 1
            if self.answer:
                raise self.answer

    tenant = stack.tenant()
    event = stack.new_event(tenant)
    told = Told()
    d = dispatcher(stack, told)
    for answer, kind, text_ in (
        (ServiceUnavailable("temporal_timeout"), ServiceUnavailable, "temporal_timeout"),
        (Refused("temporal_internal"), Refused, "temporal_internal"),
        (ValueError("MARKER"), Refused, "call_error"),  # an error of our own call is a refusal, without its text
    ):
        told.answer = answer
        with pytest.raises(kind) as caught:
            d.deliver(tenant, event)
        assert str(caught.value) == text_
        assert stack.inbox() == []
    told.answer = None
    with ddl(stack, "REVOKE INSERT ON consumer_inbox FROM revenueos_app", "GRANT INSERT ON consumer_inbox TO revenueos_app"):
        with pytest.raises(DeliveryFailed, match="^db_error$"):
            d.deliver(tenant, event)
    assert (told.times, stack.inbox()) == (4, [])
    assert d.deliver(tenant, event) is True
    assert (told.times, stack.inbox()) == (5, [event])
    assert d.deliver(tenant, event) is False
    assert told.times == 5  # with a receipt, nobody is told again


def test_receipt_missing_is_an_alert_and_never_published(stack: Stack) -> None:
    event = stack.new_event()
    run = stack.relay(REVENUEOS_FAULT_INJECT="consumer_no_receipt")
    assert (run.code, run.outcomes()) == (6, ["receipt_missing"])
    (record,) = run.of("delivery")
    assert (record["alert"], record["sqlstate"], record["level"]) == ("receipt_missing", "23503", "ERROR")
    assert not published(stack, event)
    stack.end_leases()
    assert stack.relay().code == 0
    assert stack.inbox() == [event]


# -- payload and logs ----------------------------------------------------------------------------
def test_n40_n61_payload_reaches_the_consumer_unchanged_and_no_log(stack: Stack) -> None:
    mark = "MARKER" + "".join(chr(ord("a") + int(c, 16)) for c in uuid.uuid4().hex[:20])  # letters only
    tenant = stack.tenant()
    goal = stack.goal(tenant, intent=mark)
    event = stack.event(tenant, goal, extra={mark: mark, "zz": [1, {"a": None}], "aa": "é"})
    failing = stack.event(tenant, stack.goal(tenant), extra={mark: mark})
    invalid = stack.event(tenant, stack.goal(tenant), event_type="goal." + mark.lower(), actor_id=mark)
    fault = {"REVENUEOS_FAULT_INJECT": "consumer_error", "REVENUEOS_FAULT_EVENT_ID": str(failing)}
    run = stack.relay(**fault)
    assert run.code == 4
    assert sorted(run.outcomes()) == ["acknowledged", "failed", "quarantined_rejected"]
    assert mark not in run.out + run.err
    assert mark.lower() not in run.out
    assert [(m["count"], m["total"]) for m in run.of("metric.event_payload_fields_dropped")] == [(3, 3)]
    assert stack.row(invalid).quarantine_reason == "rejected"

    seen = []

    class Keep(Silent):
        def validate(self, event, on_dropped_fields):  # type: ignore[no-untyped-def]
            seen.append(event.payload_text)
            return super().validate(event, on_dropped_fields)

    assert dispatcher(stack, Keep()).deliver(tenant, event) is False
    ledger = stack.rows("SELECT payload::text AS p FROM domain_events WHERE id = :e", e=event)
    assert seen == [ledger[0].p]
    assert json.loads(seen[0])[mark] == mark


# -- stop and outage -----------------------------------------------------------------------------
def test_n59_sigterm_finishes_one_event_and_gives_the_others_back(stack: Stack) -> None:
    tenants = [stack.tenant() for _ in range(2)]
    events = [stack.new_event(t) for t in tenants for _ in range(2)]
    process = stack.start(
        "relay", REVENUEOS_FAULT_INJECT="relay_slow_past_lease", REVENUEOS_RELAY_TEST_LEASE_MS="3000"
    )
    try:
        wait_until(lambda: len(stack.inbox()) == 1)
    finally:
        process.send_signal(signal.SIGTERM)
    run = stack.finish(process)
    assert run.code == 0
    # This fault outlasts the lease, so nothing may be changed any more, not even to give back.
    assert run.outcomes() == ["lease_lost"] * 4
    assert stack.relay().code == 0
    assert sorted(stack.inbox()) == sorted(events)


def test_n59_sigterm_within_the_lease(stack: Stack) -> None:
    tenants = [stack.tenant() for _ in range(2)]
    events = [stack.new_event(t) for t in tenants for _ in range(2)]
    first = events[0]
    with stack.engines["app"].connect() as conn, tenant_transaction(conn, tenants[0]) as c:
        # An uncommitted inbox row of the same event makes the delivery wait at its own insert.
        c.execute(
            text("INSERT INTO consumer_inbox (tenant_id, consumer, event_id, outcome)"
                 " VALUES (:t, 'workflow_starter', :e, 'applied')"), {"t": tenants[0], "e": first}
        )  # fmt: skip
        process = stack.start("relay")
        wait_until(lambda: stack.row(first).claim_token is not None)
        time.sleep(0.5)
        process.send_signal(signal.SIGTERM)
        time.sleep(0.3)
        assert process.poll() is None  # it finishes the event in hand
        c.execute(text("SELECT 1"))
    run = stack.finish(process)
    assert (run.code, run.outcomes()) == (0, ["acknowledged"] + ["released"] * 3)
    assert published(stack, first)
    for event in events[1:]:
        row = stack.row(event)
        assert (row.attempts, row.claim_token, row.claimed_until, row.published_at) == (0, None, None, None)
    assert stack.relay().code == 0
    assert sorted(stack.inbox()) == sorted(events)


@contextmanager
def ddl(stack: Stack, do: str, undo: str) -> Iterator[None]:
    with stack.engines["owner"].begin() as c:
        c.execute(text(do))
    try:
        yield
    finally:
        with stack.engines["owner"].begin() as c:
            c.execute(text(undo))


def test_n60_dispatcher_outage_costs_no_attempt(stack: Stack) -> None:
    from revenueos_workers.relay import Relay

    events = [stack.new_event() for _ in range(3)]
    from sqlalchemy import create_engine

    from revenueos_persistence.dsn import to_sqlalchemy_url

    class NoConnection(Dispatcher):
        def published_without_inbox_row(self, tenants):  # type: ignore[no-untyped-def]
            return []

    dead = create_engine(to_sqlalchemy_url(stack.dsn("app").replace(f":{stack.port}/", ":1/")))
    d = NoConnection(dead, Silent(), timeout_seconds=1)
    assert Relay(queue(stack), d, RelaySettings()).run_once() == 7
    for event in events:
        row = stack.row(event)
        assert (row.attempts, row.claim_token, row.quarantined_at) == (0, None, None)
    assert stack.relay().code == 0


# -- startup refusals with a database ------------------------------------------------------------
@pytest.mark.parametrize(
    ("command", "do", "undo"),
    [
        ("relay", "GRANT SELECT (payload) ON outbox_events TO revenueos_relay",
         "REVOKE SELECT (payload) ON outbox_events FROM revenueos_relay"),
        ("relay", "GRANT DELETE ON goals TO revenueos_app", "REVOKE DELETE ON goals FROM revenueos_app"),
        ("purge", "GRANT SELECT (expires_at) ON goal_requests TO revenueos_purge",
         "REVOKE SELECT (expires_at) ON goal_requests FROM revenueos_purge"),
    ],
)  # fmt: skip
def test_n53_one_extra_grant_refuses(stack: Stack, command: str, do: str, undo: str) -> None:
    tenant = stack.tenant()
    goal = stack.goal(tenant)
    event = stack.event(tenant, goal)
    stack.key(tenant, goal, "-1 second")
    start: Callable[[], object] = stack.relay if command == "relay" else stack.purge
    with ddl(stack, do, undo):
        run = start()
        assert (run.code, run.err) == (3, "profile_safety_refused:db_role\n")  # type: ignore[attr-defined]
    assert stack.row(event).attempts == 0
    assert len(stack.rows("SELECT id FROM goal_requests")) == 1
    assert start().code == 0  # type: ignore[attr-defined]


@pytest.mark.parametrize("name", ["receipt_fk", "receipt_check", "purge_policy"])
def test_n49_n53_dropped_guards_refuse(stack: Stack, name: str) -> None:
    from revenueos_persistence.role_catalog import RECEIPT_CONSTRAINTS

    owner = stack.engines["owner"]
    if name == "purge_policy":
        with owner.connect() as c:
            (policy, qual) = c.execute(
                text("SELECT policyname, qual FROM pg_policies WHERE tablename = 'goal_requests'"
                     " AND policyname = 'goal_requests_purge_limit'")
            ).one()  # fmt: skip
        with ddl(
            stack,
            f"ALTER POLICY {policy} ON goal_requests USING (true)",
            f"ALTER POLICY {policy} ON goal_requests USING ({qual})",
        ):
            assert stack.purge().code == 3
        assert stack.purge().code == 0
        return
    with owner.connect() as c:
        rows = c.execute(
            text("SELECT conname, contype::text, pg_get_constraintdef(oid) FROM pg_constraint"
                 " WHERE conrelid = 'outbox_events'::regclass AND conname = ANY(:n)"),
            {"n": list(RECEIPT_CONSTRAINTS)},
        ).all()  # fmt: skip
    ((conname, _, definition),) = [r for r in rows if r[1] == ("f" if name == "receipt_fk" else "c")]
    with ddl(
        stack,
        f"ALTER TABLE outbox_events DROP CONSTRAINT {conname}",
        f"ALTER TABLE outbox_events ADD CONSTRAINT {conname} {definition}",
    ):
        assert stack.relay().code == 3
    assert stack.relay().code == 0


def test_n55_two_databases_refuse(stack: Stack) -> None:
    event = stack.new_event()
    run = stack.relay(REVENUEOS_APP_DATABASE_URL=stack.dsn("app", OTHER_DB))
    assert (run.code, run.err) == (3, "profile_safety_refused:different_database\n")
    assert stack.row(event).attempts == 0


# -- purge ---------------------------------------------------------------------------------------
def test_n64_purge_deletes_only_expired_keys(stack: Stack) -> None:
    keys: dict[str, list[uuid.UUID]] = {"-1 second": [], "-2 days": [], "1 hour": []}
    for _ in range(2):
        tenant = stack.tenant()
        goal = stack.goal(tenant)
        for when, ids in keys.items():
            ids.append(stack.key(tenant, goal, when))
    assert stack.purge(REVENUEOS_FAULT_INJECT="purge_kill").code == KILLED
    assert len(stack.rows("SELECT id FROM goal_requests")) == 6
    run = stack.purge()
    assert (run.code, run.err, [r["count"] for r in run.records]) == (0, "", [4])
    assert sorted(r.id for r in stack.rows("SELECT id FROM goal_requests")) == sorted(keys["1 hour"])
    assert [r["count"] for r in stack.purge().records] == [0]
    assert len(stack.rows("SELECT id FROM goals")) == 2


def test_n64_a_second_purge_at_the_same_time_is_refused(stack: Stack) -> None:
    tenant = stack.tenant()
    goal = stack.goal(tenant)
    key = stack.key(tenant, goal, "-1 second")
    with stack.engines["purge"].begin() as conn:
        assert conn.execute(text("DELETE FROM goal_requests")).rowcount == 1
        second = stack.purge()
        assert (second.code, second.err) == (7, "startup_refused:db_unavailable\n")
        conn.rollback()
    assert [r.id for r in stack.rows("SELECT id FROM goal_requests")] == [key]


def test_the_relay_string_cannot_do_the_dispatchers_work(stack: Stack) -> None:
    """The role is the limit, not the code: the same reads fail with the relay's own string."""
    tenant = stack.tenant()
    event = stack.new_event(tenant)
    for sql in ("SELECT payload FROM outbox_events", "SELECT event_type FROM outbox_events",
                "SELECT actor_id FROM outbox_events", "SELECT 1 FROM goals", "SELECT 1 FROM consumer_inbox"):  # fmt: skip
        with pytest.raises(sa_exc.ProgrammingError), stack.engines["relay"].connect() as conn:
            conn.execute(text(sql))
    assert stack.row(event).attempts == 0
