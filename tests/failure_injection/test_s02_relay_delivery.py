"""S02-SEC-17, -35, -38, -39, -44, -45, -46, -47, -48, -50, -52, -54: what the relay delivers, and what it leaves alone.

The real commands run as processes on a database of their own (``security/_relay.py``). Where a row looks inside the
process (consumer boundary, claim statement), the product's class is used directly with the reviewed roles.
"""

from __future__ import annotations

import random
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pytest

from revenueos_testlib import new_key, report_blocked
from security._relay import CONSUMER, LOG_KEYS, MARKER, RELAY_ENV, Bench, history
from security._proc import RUN_ENV
from security._s02 import ENVELOPE, command_body
from security._scratch import TA, TB

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.requires_env(*RELAY_ENV, *RUN_ENV)]


def sec(n: int):
    return getattr(pytest.mark, f"S02_SEC_{n:02d}")


def _product():
    try:
        from revenueos_workers import config, consumer, db, dispatcher, jsonlog, queue
    except ImportError:
        report_blocked("revenueos_workers is not installed in the test environment")
    return config, consumer, db, dispatcher, jsonlog, queue


# ---------------------------------------------------------------------------
# What a delivery changes
# ---------------------------------------------------------------------------
@sec(35)
def test_delivery_changes_no_goal(bench: Bench) -> None:
    """S02-SEC-35 (D-33): goals in accepted, paused, cancelled and running; only inbox rows and delivery columns change."""
    with bench.api() as cast:
        cast.goal("a")
        history(bench, cast, versions=2)
        history(bench, cast, tenant="b", versions=3)
        cancelled = cast.goal("b")
        assert cast.own_b.send(cancelled, command_body("cancel", 1)).status_code == 200
    assert bench.db.sql("SELECT DISTINCT status FROM goals ORDER BY 1") == [["accepted"], ["cancelled"], ["paused"], ["running"]]
    before = bench.goals()
    run = bench.relay()
    assert (run.rc, run.outcomes()) == (0, Counter(acknowledged=8))
    bench.delivered_exactly_once()
    assert bench.goals() == before
    again = bench.relay()
    assert (again.rc, again.outcomes()) == (0, Counter())


@sec(52)
def test_events_of_a_suspended_tenant_are_delivered(bench: Bench) -> None:
    """S02-SEC-52 (D-50, S02 only)."""
    with bench.api() as cast:
        history(bench, cast, versions=2)
        cast.goal("b")
    bench.db.sql(f"UPDATE tenants SET status = 'suspended' WHERE id = '{TA}';")
    before = bench.goals()
    run = bench.relay()
    assert (run.rc, run.outcomes()) == (0, Counter(acknowledged=3))
    bench.delivered_exactly_once()
    assert bench.goals() == before


@sec(39)
def test_events_are_readable_while_no_relay_runs(bench: Bench) -> None:
    """S02-SEC-39 (NEG-49): the read uses the ledger, so an undelivered event is there."""
    with bench.api() as cast:
        goal = history(bench, cast, versions=2)
        assert not any(e.published for e in bench.queue().values())
        waiting = cast.own.events(goal)
        assert waiting.status_code == 200 and [i["aggregate_version"] for i in waiting.json()["events"]] == [1, 2]
        assert bench.relay().rc == 0
        assert cast.own.events(goal).json()["events"] == waiting.json()["events"]


@sec(38)
def test_interleaved_tenants_with_the_relay_running(bench: Bench) -> None:
    """S02-SEC-38 (S01-SEC-08 widened): one API with pool size 1, commands and event reads of both tenants at once,
    the relay in loop mode. Every answer holds only the caller's own goal and events."""
    with bench.api() as cast:
        goals = {t: cast.goal(t) for t in "ab"}
        bench.db.sql("UPDATE goals SET status = 'running';")
        relay = bench.start_relay(REVENUEOS_RELAY_POLL_INTERVAL_MS=10)
        try:
            relay.wait_for('"startup"')
            start = threading.Barrier(2)

            def work(t: str) -> list[str]:
                me, wrong = (cast.own if t == "a" else cast.own_b), []
                other = goals["b" if t == "a" else "a"]
                start.wait()
                for version in range(2, 22):
                    r = me.send(goals[t], command_body("pause" if version % 2 == 0 else "resume", version - 1))
                    if r.status_code != 200 or r.json()["goal_id"] != goals[t] or r.json()["row_version"] != version:
                        wrong.append(f"{t}: {r.status_code} {r.text[:200]}")
                    page = me.events(goals[t], {"limit": "100"})
                    if [i["aggregate_version"] for i in page.json()["events"]] != list(range(1, version + 1)) or other in page.text:
                        wrong.append(f"{t}: page at version {version}")
                    if me.events(other).status_code != 404:
                        wrong.append(f"{t}: read the other tenant's events")
                return wrong

            with ThreadPoolExecutor(2) as pool:
                assert [w for part in pool.map(work, "ab") for w in part] == []
            _wait_until(lambda: all(e.published for e in bench.queue().values()))
        finally:
            stopped = relay.stop()
    assert stopped.rc == 0
    assert len(bench.queue()) == 42
    bench.delivered_exactly_once()


def _wait_until(done, timeout: float = 60) -> None:
    end = time.monotonic() + timeout
    while not done():
        assert time.monotonic() < end, "the relay did not finish in time"
        time.sleep(0.1)


# ---------------------------------------------------------------------------
# S02-SEC-17: every state change has its event
# ---------------------------------------------------------------------------
SEED = 20261225
CLIENTS, STEPS = 8, 40


def _history_problems(bench: Bench) -> dict[str, str]:
    """Goal id -> what is wrong: ``row_version`` against the highest event version, versions 1 ... n without a gap, each
    outbox row against its ledger row in every envelope column, tenant, and status against the last event."""
    columns = ", ".join(ENVELOPE)
    differ = "(SELECT count(*) FROM (SELECT {c} FROM {a} WHERE aggregate_id = g.id EXCEPT ALL SELECT {c} FROM {b} WHERE aggregate_id = g.id) d)"
    out = {}
    for goal, version, status, versions, last, foreign, *sides in bench.db.sql(
        "SELECT g.id, g.row_version, g.status, "
        "(SELECT string_agg(e.aggregate_version::text, ',' ORDER BY e.aggregate_version) FROM domain_events e WHERE e.aggregate_id = g.id), "
        "(SELECT e.payload->>'to_status' FROM domain_events e WHERE e.aggregate_id = g.id AND e.aggregate_version > 1 "
        " ORDER BY e.aggregate_version DESC LIMIT 1), "
        "(SELECT count(*) FROM domain_events e WHERE e.aggregate_id = g.id AND e.tenant_id <> g.tenant_id), "
        + differ.format(c=columns, a="domain_events", b="outbox_events") + ", "
        + differ.format(c=columns, a="outbox_events", b="domain_events") + " FROM goals g"
    ):
        got = [int(v) for v in versions.split(",") if v]
        found = [text for wrong, text in (
            (int(version) != max(got, default=0), f"row_version {version}, highest event version {max(got, default=0)}"),
            (got != list(range(1, len(got) + 1)), f"versions {got}"),
            (sides != ["0", "0"], f"outbox and ledger differ: {sides}"),
            (last and last != status, f"status {status}, last event says {last}"),
            (foreign != "0", "an event of another tenant"),
        ) if wrong]
        if found:
            out[goal] = "; ".join(found)
    return out


def _plan(seed: int, goals: dict[str, list[str]]) -> list[list[tuple]]:
    """What each client sends, in order. Only the seed decides it; how the clients interleave is up to the machine."""
    rng = random.Random(seed)
    plan = []
    for client in range(CLIENTS):
        mine, other = ("a", "b") if client % 2 == 0 else ("b", "a")
        steps = []
        for i in range(STEPS):
            tenant = other if rng.random() < 0.04 else mine
            command = rng.choice(["pause"] * 5 + ["resume"] * 5 + ["cancel"] * (i > STEPS * 3 // 4))
            steps.append((rng.choice(goals[tenant]), tenant == mine, command,
                          rng.choice([0] * 8 + [-1, 1]), rng.choice(["new"] * 7 + ["repeat"] * 2 + ["other-body"])))
        plan.append(steps)
    return plan


@sec(17)
@pytest.mark.parametrize("seed", [pytest.param(SEED, id=f"seed-{SEED}")])
def test_random_command_mix_leaves_a_complete_history(bench: Bench, seed: int) -> None:
    """S02-SEC-17 (review 3.6 point 7; N-24, N-25; NEG-42): 8 clients of two tenants send 320 commands to 12 goals at once,
    with stale versions, repeated keys, keys with another body and goals of the other tenant, while a relay runs."""
    print(f"S02-SEC-17: seed={seed}")
    seen: list[Counter] = [Counter() for _ in range(CLIENTS)]
    events: list[list[tuple]] = [[] for _ in range(CLIENTS)]
    with bench.api(REVENUEOS_DB_POOL_SIZE=5) as cast:
        goals = {t: [cast.goal(t) for _ in range(6)] for t in "ab"}
        # Resume works only for a goal that was paused while running, and no S02 path starts a goal (D-45): fixture state.
        running = [g for t in "ab" for g in goals[t][:4]]
        bench.db.sql(f"UPDATE goals SET status = 'running' WHERE id IN ({', '.join(repr(g) for g in running)});")
        plan, known = _plan(seed, goals), dict.fromkeys(goals["a"] + goals["b"], 1)
        relay = bench.start_relay(REVENUEOS_RELAY_POLL_INTERVAL_MS=10)
        start = threading.Barrier(CLIENTS)

        def client(n: int) -> None:
            who = cast.as_roles("business_owner", sub=f"sec-s02-mix-{n}", tenant=str(TA if n % 2 == 0 else TB))
            sent: list[tuple] = []  # (goal, body, key, answer), own goals and new keys only
            start.wait(30)
            for turn, (goal, own, command, offset, how) in enumerate(plan[n]):
                if how != "new" and sent:
                    stored = [i for i, x in enumerate(sent) if x[3].status_code == 200] if how == "other-body" else []
                    at = stored[-1] if stored else turn % len(sent)
                    goal, body, key, first = sent[at]
                    if how == "other-body":
                        body = {**body, "expected_row_version": body["expected_row_version"] + 100}
                    r = who.send(goal, body, key)
                    if first.status_code != 200:
                        kind = "refused key used again"  # a refusal reserves nothing (D-09): judged like a new one
                        sent[at] = (goal, body, key, r)
                    elif how == "repeat":
                        assert (r.status_code, r.json()) == (200, first.json()), f"not the stored answer: {r.text[:200]}"
                        seen[n]["replayed"] += 1
                        continue
                    else:
                        assert (r.status_code, r.json()["code"]) == (409, "idempotency_key_conflict"), r.text[:200]
                        seen[n]["key conflict"] += 1
                        continue
                else:
                    body, key, kind = command_body(command, max(known[goal] + offset, 1)), new_key(), None
                    r = who.send(goal, body, key)
                    if own:
                        sent.append((goal, body, key, r))
                data = r.json()
                if r.status_code == 200:
                    known[goal] = max(known[goal], data["row_version"])
                    if data["event_id"]:
                        events[n].append((data["event_id"], goal, str(data["row_version"]), data["status"]))
                    kind = "applied" if data["event_id"] else "no change"
                else:
                    allowed = {(409, "version_conflict"), (409, "invalid_transition")} if own or kind else {(404, "not_found")}
                    assert (r.status_code, data["code"]) in allowed, f"client {n}: {r.status_code} {r.text[:200]}"
                    kind = data["code"]
                seen[n][kind] += 1

        try:
            relay.wait_for('"startup"')
            with ThreadPoolExecutor(CLIENTS) as pool:
                list(pool.map(client, range(CLIENTS)))
            _wait_until(lambda: all(e.published or e.quarantine for e in bench.queue().values()))
        finally:
            stopped = relay.stop()
    total = sum(seen, Counter())
    print(f"S02-SEC-17: {dict(total)}")
    assert stopped.rc == 0 and total.total() == CLIENTS * STEPS
    assert _history_problems(bench) == {}, f"seed {seed}"
    # The API said "applied" exactly as often as there is an event, with the same goal, version and status.
    ledger = {tuple(r) for r in bench.db.sql(
        "SELECT id, aggregate_id, aggregate_version, payload->>'to_status' FROM domain_events WHERE aggregate_version > 1")}
    told = [e for part in events for e in part]
    assert len(told) == len(set(told)) and set(told) == ledger, f"seed {seed}"
    assert bench.db.one("SELECT count(*) FROM pg_class WHERE relkind = 'S' AND relnamespace = 'public'::regnamespace") == "0"
    bench.delivered_exactly_once()
    # Not vacuous: every kind of request happened, in both tenants, and some history is long.
    for part in (sum(seen[0::2], Counter()), sum(seen[1::2], Counter())):
        assert part["applied"] >= 10 and part["replayed"] >= 3 and part["key conflict"] >= 1, f"seed {seed}: {part}"
        assert part["version_conflict"] >= 5 and part["not_found"] >= 1, f"seed {seed}: {part}"
    by_goal = Counter(e[1] for e in told)
    assert max(by_goal.values()) >= 5 and set(by_goal) >= set(running), f"seed {seed}: {by_goal}"

    # The comparison sees each kind of damage, and names the goal (foreign keys off for one operator session).
    first, second, third, *_ = (g for g, count in by_goal.most_common() if count >= 2)
    middle = f"aggregate_id = '{third}' AND aggregate_version = 2"
    bench.db.sql(f"SET session_replication_role = replica; UPDATE goals SET row_version = row_version + 1 WHERE id = '{first}'; "
                 f"UPDATE outbox_events SET correlation_id = gen_random_uuid() WHERE aggregate_id = '{second}' AND aggregate_version = 1; "
                 f"DELETE FROM outbox_events WHERE {middle}; DELETE FROM domain_events WHERE {middle};")
    found = _history_problems(bench)
    assert set(found) == {first, second, third}, found
    assert "row_version" in found[first] and "differ" in found[second] and "versions [1, 3" in found[third], found


# ---------------------------------------------------------------------------
# Dedupe under concurrency (S02 exit line of the blueprint)
# ---------------------------------------------------------------------------
class _Copies:
    """One event given to the product's dispatcher by ``n`` threads, each with its own connection, as the app role. The
    consumer is the product's one plus an effect that can be counted: a row in a table without any key, written in the
    transaction of the inbox row. The first copy stays in its transaction until every other copy waits for a lock, so the
    copies really overlap (``overlapped``); it then commits, or fails if ``first_fails``."""

    def __init__(self, bench: Bench, event: str, n: int, *, first_fails: bool = False, hold: float = 20) -> None:
        _, consumer, db, dispatcher, _, _ = _product()
        outer, self.bench, self.first, self.overlapped = self, bench, threading.Lock(), False
        waiting = ("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND "
                   "application_name = 'qa-copy' AND wait_event_type = 'Lock'")

        class Counted(consumer.DeliveryProbe):
            def apply(self, conn, envelope) -> None:
                from sqlalchemy import text

                super().apply(conn, envelope)
                conn.execute(text("INSERT INTO qa_effects VALUES (:e)"), {"e": envelope.event_id})
                if outer.first.acquire(blocking=False):
                    end = time.monotonic() + hold
                    while not outer.overlapped and time.monotonic() < end:
                        outer.overlapped = bench.db.one(waiting) == str(n - 1)
                    if first_fails:
                        raise RuntimeError("the first copy fails after its effect")

        start = threading.Barrier(n)

        def copy(_: int) -> object:
            engine = db.one_connection_engine(bench.dsn["app"], "qa-copy")
            try:
                d = dispatcher.Dispatcher(engine, Counted(), timeout_seconds=30)
                start.wait(30)
                return d.deliver(TA, uuid.UUID(event))
            except dispatcher.DeliveryFailed as exc:
                return exc.code
            finally:
                engine.dispose()

        with ThreadPoolExecutor(n) as pool:
            self.answers = Counter(pool.map(copy, range(n)))
        self.effects = int(bench.db.one(f"SELECT count(*) FROM qa_effects WHERE event_id = '{event}'"))
        self.inbox = bench.inbox()[(str(TA), CONSUMER, event)]


@sec(49)
def test_copies_of_one_event_at_the_same_moment_have_one_effect(bench: Bench) -> None:
    """Blueprint exit line "dedupe under concurrency", S02-SEC-49 (one effect per event): 8 copies of one event at the same
    moment give one inbox row and one effect; the other 7 are told that it was already processed. If the copy that came
    first fails, exactly one other copy does the work. Without the key of the inbox the same count sees 8 effects."""
    n = 8
    with bench.api() as cast:
        once, first_fails, unprotected = (bench.event_of(cast.goal("a")) for _ in range(3))
    bench.db.sql("CREATE TABLE qa_effects (event_id uuid); GRANT INSERT ON qa_effects TO revenueos_app;")
    before = bench.goals()
    c = _Copies(bench, once, n)
    assert (c.overlapped, c.answers, c.inbox, c.effects) == (True, Counter({False: n - 1, True: 1}), 1, 1)
    c = _Copies(bench, first_fails, n, first_fails=True)
    assert (c.overlapped, c.answers, c.inbox, c.effects) == (
        True, Counter({False: n - 2, True: 1, "consumer_error": 1}), 1, 1)
    assert bench.goals() == before and set(bench.inbox()) == {(str(TA), CONSUMER, e) for e in (once, first_fails)}
    bench.db.sql("ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_receipt_fk; "  # this test's own database
                 "ALTER TABLE consumer_inbox DROP CONSTRAINT consumer_inbox_pkey;")
    c = _Copies(bench, unprotected, n, hold=0.5)
    assert (c.answers, c.inbox, c.effects) == (Counter({True: n}), n, n)


# ---------------------------------------------------------------------------
# Consumer boundary
# ---------------------------------------------------------------------------
@sec(45)
def test_event_reaches_the_consumer_unchanged(bench: Bench) -> None:
    """S02-SEC-45 (SR-71, M3; NEG-59, N-40): at the boundary the payload text is ``payload::text`` of the committed row,
    unknown field included. The process counts the dropped field once, also when the event is delivered twice."""
    config, consumer, db, dispatcher, _, _ = _product()
    with bench.api() as cast:
        event = bench.event_of(cast.goal("a"))
    extra = '{"note_code": "x", "zz": {"big": 9007199254740991, "amount": "0.10"}}'
    bench.edit_event(event, payload=f"payload || '{extra}'::jsonb")
    committed = bench.db.one(f"SELECT payload::text FROM outbox_events WHERE id = '{event}'")
    assert "9007199254740991" in committed and '"0.10"' in committed

    seen: list = []

    class Recording(consumer.DeliveryProbe):
        def validate(self, delivered, on_dropped_fields):
            seen.append((delivered.payload_text, set(delivered.envelope)))
            model = super().validate(delivered, on_dropped_fields)
            seen.append(model.model_dump_json())
            raise consumer.InvalidEvent  # leave the event for the process below

    engine = db.one_connection_engine(bench.dsn["app"], "qa-dispatcher")
    try:
        with pytest.raises(dispatcher.Rejected):
            dispatcher.Dispatcher(engine, Recording(), timeout_seconds=10).deliver(TA, uuid.UUID(event))
    finally:
        engine.dispose()
    (text, envelope), handled = seen
    assert text == committed
    assert len(envelope) == 13 and "payload" not in envelope, envelope
    assert "note_code" not in handled and "9007199254740991" not in handled, "the unknown fields reached the handler"

    first = bench.relay(REVENUEOS_FAULT_INJECT="relay_kill_after_deliver")
    bench.end_leases()
    second = bench.relay()
    assert second.rc == 0
    bench.delivered_exactly_once()
    dropped = [r for run in (first, second) for r in run.of("metric.event_payload_fields_dropped")]
    assert [r["count"] for r in dropped] == [2], dropped
    assert not any(name in first.stdout + second.stdout for name in ("note_code", "zz", "0.10"))


@sec(46)
@sec(47)
def test_unknown_fields_and_invalid_events(bench: Bench) -> None:
    """S02-SEC-46 (D-29; contract section 8, T1 to T8) and S02-SEC-47 (D-26, N-35, N-62): accepted events have one inbox row
    in the envelope's tenant. Every other is quarantined at the first attempt, with an alert and no inbox row, and holds
    up nobody else. T4 is below: a database row cannot carry an unknown envelope field."""
    accept = {
        "T1": {"payload": """payload || '{"note_code": "x"}'"""},
        "T2": {"payload": f"""payload || '{{"tenant_id": "{TB}"}}'"""},
    }
    reject = {
        "T3": {"payload": """payload || '{"extra": {"a": 1.5}}'"""},
        "T5": {"payload": "payload - 'to_status'"},
        "T6": {"payload": """payload || '{"reason_code": "because"}'"""},
        "T7": {"event_version": 2},
        "T8": {"event_type": "goal.archived"},
    }
    with bench.api() as cast:
        events = {case: bench.event_of(history(bench, cast, versions=2), 2) for case in (*accept, *reject)}
        foreign_goal = cast.goal("a")
        stray = bench.event_of(cast.goal("b"))
        good = bench.event_of(cast.goal("b"))
    for case, change in {**accept, **reject}.items():
        bench.edit_event(events[case], **change)
    bench.edit_event(stray, aggregate_id=foreign_goal,  # an event of B for a goal of A
                     payload=f"""payload || '{{"goal_id": "{foreign_goal}"}}'""")
    before = bench.goals()
    run = bench.relay()
    assert run.rc == 5, run.outcomes()
    queue, inbox = bench.queue(), bench.inbox()
    for case in accept:
        assert queue[events[case]].published and inbox[(str(TA), CONSUMER, events[case])] == 1, case
        assert not any(k[0] == str(TB) and k[2] == events[case] for k in inbox), case
    assert queue[good].published
    bad = {**{events[case]: "event_invalid" for case in reject}, stray: "aggregate_not_found"}
    for event, code in bad.items():
        e = queue[event]
        assert (e.published, e.quarantine, e.error, e.attempts, e.claimed) == (False, "rejected", code, 1, False), (code, vars(e))
        assert not any(k[2] == event for k in inbox), code
    alerts = {r["event_id"]: (r["outcome"], r["alert"]) for r in run.of("delivery") if "alert" in r}
    assert alerts == dict.fromkeys(bad, ("quarantined_rejected", "event_quarantined"))
    assert bench.goals() == before


@sec(46)
def test_unknown_envelope_field_is_refused(bench: Bench) -> None:
    """S02-SEC-46, T4: the consumer refuses the envelope with one more field; without it, it accepts."""
    _, consumer, db, dispatcher, _, _ = _product()
    with bench.api() as cast:
        event = uuid.UUID(bench.event_of(cast.goal("a")))
    results: list[str] = []

    class Widened(consumer.DeliveryProbe):
        def validate(self, delivered, on_dropped_fields):
            super().validate(delivered, on_dropped_fields)
            results.append("accepted")
            wide = consumer.DeliveredEvent({**delivered.envelope, "on_behalf_of": "x"}, delivered.payload_text)
            return super().validate(wide, on_dropped_fields)

    engine = db.one_connection_engine(bench.dsn["app"], "qa-dispatcher")
    try:
        with pytest.raises(dispatcher.Rejected, match="event_invalid"):
            dispatcher.Dispatcher(engine, Widened(), timeout_seconds=10).deliver(TA, event)
    finally:
        engine.dispose()
    assert results == ["accepted"] and bench.inbox() == Counter()


@sec(47)
def test_a_pair_that_does_not_belong_together_is_refused(bench: Bench) -> None:
    """S02-SEC-47 (D-26): the dispatcher reads the event again under the tenant it was given."""
    _, consumer, db, dispatcher, _, _ = _product()
    with bench.api() as cast:
        event = uuid.UUID(bench.event_of(cast.goal("a")))
    before = bench.goals()
    engine = db.one_connection_engine(bench.dsn["app"], "qa-dispatcher")
    try:
        d = dispatcher.Dispatcher(engine, consumer.DeliveryProbe(), timeout_seconds=10)
        for tenant in (TB, uuid.uuid4()):
            with pytest.raises(dispatcher.Rejected, match="event_not_found"):
                d.deliver(tenant, event)
        assert (bench.inbox(), bench.goals()) == (Counter(), before)
        assert d.deliver(TA, event) is True  # control: the right pair
    finally:
        engine.dispose()
    assert bench.inbox() == Counter({(str(TA), CONSUMER, str(event)): 1})


_WRONG_TENANT = """
from uuid import UUID
claim = c.OutboxQueue.claim
def wrong(self, **kw):
    return [x._replace(tenant_id=UUID('{tenant}')) if x.event_id == UUID('{event}') else x for x in claim(self, **kw)]
c.OutboxQueue.claim = wrong
"""


@sec(47)
def test_a_relay_with_a_wrong_pair_quarantines_it(bench: Bench) -> None:
    """S02-SEC-47 (N-35), end to end. The table cannot hold a wrong pair (foreign key), so a copy of the relay changes the tenant
    of one claimed event. Quarantined at the first attempt, with an alert; its neighbours of both tenants are delivered."""
    with bench.api() as cast:
        bad, *good = (bench.event_of(cast.goal(t)) for t in "aab")
    before = bench.goals()
    run = bench.changed_relay(_WRONG_TENANT.format(tenant=TB, event=bad))
    assert (run.rc, run.outcomes()) == (5, Counter(acknowledged=2, quarantined_rejected=1))
    (record,) = (r for r in run.of("delivery") if r["event_id"] == bad)
    assert (record["alert"], record["error_code"]) == ("event_quarantined", "event_not_found")
    e = bench.queue()[bad]
    assert (e.published, e.quarantine, e.error, e.attempts, e.claimed) == (False, "rejected", "event_not_found", 1, False)
    assert bench.goals() == before
    assert bench.inbox() == Counter({(str(t), CONSUMER, g): 1 for t, g in zip((TA, TB), good, strict=True)})


# ---------------------------------------------------------------------------
# S02-SEC-48: claim, lease, acknowledgement
# ---------------------------------------------------------------------------
class Claimers:
    """``n`` relays' queues, each with one connection as the relay role (connection limit 5)."""

    def __init__(self, bench: Bench, n: int, **settings) -> None:
        config, _, db, _, _, queue = _product()
        self.engines = [db.one_connection_engine(bench.dsn["relay"], f"qa-claimer-{i}") for i in range(n)]
        self.queues = [queue.OutboxQueue(e, config.RelaySettings(**settings)) for e in self.engines]

    def __enter__(self) -> list:
        return self.queues

    def __exit__(self, *_exc) -> None:
        for e in self.engines:
            e.dispose()


def _winners(bench: Bench, rounds: int, *, stop_at_double: bool = False) -> Counter:
    """How many of four claimers got the one waiting event, per round."""
    from sqlalchemy import text

    wins: Counter = Counter()
    with Claimers(bench, 4) as queues, ThreadPoolExecutor(4) as pool:
        for _ in range(rounds):
            with queues[0]._engine.begin() as conn:
                conn.execute(text("UPDATE outbox_events SET claim_token = NULL, claimed_until = NULL, attempts = 0"))
            start = threading.Barrier(4)

            def claim(q, start=start):
                start.wait()
                return len(q.claim())

            wins[sum(pool.map(claim, queues))] += 1
            if stop_at_double and max(wins) > 1:
                break
    return wins


@sec(48)
def test_one_claimer_wins_every_round(bench: Bench, monkeypatch) -> None:
    """S02-SEC-48 (N-27, N-28), with its mutation: without the conditions repeated in ``locked`` some round has more
    than one winner, and this same check sees it."""
    from sqlalchemy import text

    *_, queue = _product()
    with bench.api() as cast:
        cast.goal("a")
    assert _winners(bench, 200) == Counter({1: 200})
    parts = str(queue.CLAIM_SQL.text).split("WHERE e.rn <= :per_tenant")
    head, tail = parts  # exactly one place
    repeated, rest = tail.split("ORDER BY o.occurred_at, o.id LIMIT", 1)
    assert "published_at IS NULL" in repeated and "claimed_until" in repeated
    monkeypatch.setattr(queue, "CLAIM_SQL", text(f"{head}WHERE e.rn <= :per_tenant ORDER BY o.occurred_at, o.id LIMIT{rest}"))
    wins = _winners(bench, 600, stop_at_double=True)
    assert max(wins) > 1, f"the mutated claim was never caught: {wins}"


@sec(48)
def test_only_the_live_token_can_end_a_claim(bench: Bench) -> None:
    """S02-SEC-48 (N-29, N-30): wrong, expired, superseded, and used twice: no row changes each time."""
    with bench.api() as cast:
        event = bench.event_of(cast.goal("a"))
    bench.db.sql(f"INSERT INTO consumer_inbox (tenant_id, consumer, event_id, outcome) VALUES ('{TA}', '{CONSUMER}', '{event}', 'applied');")
    with Claimers(bench, 1) as (q,):
        def refused(claim) -> None:
            before = vars(bench.queue()[event])
            assert q.acknowledge(claim, CONSUMER) is False
            assert q.fail(claim, "db_error") is False
            assert q.quarantine(claim, "rejected", "event_invalid") is False
            assert q.give_back(claim) is False
            assert vars(bench.queue()[event]) == before

        (old,) = q.claim()
        refused(old._replace(token=uuid.uuid4()))
        bench.end_leases()
        refused(old)  # expired, and nobody has claimed it since
        (new,) = q.claim(retry=True)
        assert (new.event_id, new.attempts) == (old.event_id, 2) and new.token != old.token
        refused(old)  # superseded
        assert q.acknowledge(new, CONSUMER) is True  # control
        refused(new)  # twice
    bench.delivered_exactly_once()


@sec(48)
def test_batch_order_and_share(bench: Bench) -> None:
    """S02-SEC-48 (N-31, N-33): 12 events of A and then 2 of B give one batch with 3 of A and 2 of B. Version 2 is not
    claimed before version 1 is published."""
    with bench.api() as cast:
        two = history(bench, cast, versions=2)
        for _ in range(10):
            cast.goal("a")
        for _ in range(2):
            cast.goal("b")
    with Claimers(bench, 2) as (first, second):
        batch = first.claim()
        assert Counter(str(c.tenant_id) for c in batch) == Counter({str(TA): 3, str(TB): 2})
        assert [c.aggregate_version for c in batch if str(c.aggregate_id) == two] == [1]
        rest = [c for _ in range(4) for c in second.claim()]
        assert len(rest) == 8 and not {c.event_id for c in rest} & {c.event_id for c in batch}
        assert two not in {str(c.aggregate_id) for c in rest}, "version 2 was claimed before version 1 was published"
        one = next(c for c in batch if str(c.aggregate_id) == two)
        bench.db.sql(f"INSERT INTO consumer_inbox (tenant_id, consumer, event_id, outcome) VALUES ('{TA}', '{CONSUMER}', '{one.event_id}', 'applied');")
        assert first.acknowledge(one, CONSUMER) is True
        assert [(str(c.aggregate_id), c.aggregate_version) for c in second.claim()] == [(two, 2)]


@sec(48)
@sec(50)
def test_always_failing_event_is_quarantined_at_the_limit(bench: Bench) -> None:
    """S02-SEC-48 (N-34): the event that always fails uses its attempts and no more; its later version is held; the other
    tenant is served. S02-SEC-50: one record per state change."""
    with bench.api() as cast:
        goal = history(bench, cast, versions=2)
        other = bench.event_of(cast.goal("b"))
    bad, held = bench.event_of(goal, 1), bench.event_of(goal, 2)
    fault = {"REVENUEOS_FAULT_INJECT": "consumer_error", "REVENUEOS_FAULT_EVENT_ID": bad, "REVENUEOS_RELAY_MAX_ATTEMPTS": 3}
    runs = [bench.relay(**fault)]
    for _ in range(2):
        assert runs[-1].rc == 4 and not bench.queue()[bad].claimed
        bench.ready_now()
        runs.append(bench.relay(**fault))
    q = bench.queue()
    assert runs[-1].rc == 5
    assert (q[bad].quarantine, q[bad].attempts, q[bad].error) == ("attempts_exhausted", 3, "consumer_error")
    assert (q[held].published, q[held].attempts) == (False, 0)
    assert q[other].published and bench.inbox() == Counter({(str(TB), CONSUMER, other): 1})
    log = [(r["event_id"], r["outcome"]) for run in runs for r in run.of("delivery")]
    assert Counter(log) == Counter({(bad, "failed"): 2, (bad, "quarantined_attempts_exhausted"): 1, (other, "acknowledged"): 1})
    after = bench.relay()  # without the fault: nobody releases it (D-49)
    assert (after.rc, after.outcomes()) == (5, Counter())


@sec(48)
@sec(50)
def test_false_success_is_a_missing_receipt(bench: Bench) -> None:
    """S02-SEC-48, -50 (SR-84, N-50; K14): not published, one ``receipt_missing`` alert, exit 6, delivered again after the lease."""
    with bench.api() as cast:
        event = bench.event_of(cast.goal("a"))
    run = bench.relay(REVENUEOS_FAULT_INJECT="consumer_no_receipt")
    assert run.rc == 6
    assert [(r["event_id"], r["tenant_id"], r["outcome"], r["alert"]) for r in run.of("delivery")] == [
        (event, str(TA), "receipt_missing", "receipt_missing")]
    e = bench.queue()[event]
    assert (e.published, e.leased, e.attempts, bench.inbox()) == (False, True, 1, Counter())
    assert bench.relay().rc == 4
    bench.end_leases()
    assert bench.relay().rc == 0
    bench.delivered_exactly_once()


# ---------------------------------------------------------------------------
# S02-SEC-50, -54, -44: records
# ---------------------------------------------------------------------------
@sec(44)
@sec(50)
@sec(54)
def test_every_state_change_is_logged_and_nothing_else_is(bench: Bench) -> None:
    """S02-SEC-50 (SR-78 b, N-45) and S02-SEC-54, relay part of S02-SEC-44 (N-39, N-61): success, failure, rejection and sweep
    give one record each, with event id, tenant id and outcome. The marker is in the intent, the idempotency key, a
    payload field name and a payload value; ``Run`` refuses it, any secret and any unlisted key in every output."""
    *_, jsonlog, _ = _product()
    assert jsonlog.LOG_KEYS == LOG_KEYS, "the allowlist is not design section 10.6"
    with bench.api() as cast:
        ok, fails, rejected, swept = (bench.event_of(cast.goal(t, MARKER)) for t in "aabb")
        assert cast.own.send(uuid.uuid4(), command_body(), key=f"{MARKER}-{uuid.uuid4().hex}").status_code == 404
        api_log = cast.log()
    assert MARKER in bench.db.one("SELECT string_agg(g::text, ' ') FROM goals g"), "marker not planted"
    assert api_log and MARKER not in api_log and not any(s in api_log for s in bench.secrets)
    for event in (ok, fails, swept):
        bench.edit_event(event, payload=f"""payload || '{{"{MARKER}": "{MARKER}"}}'""")
    bench.edit_event(rejected, payload=f"""payload || '{{"{MARKER}": 1.5}}'""")
    bench.db.sql(f"UPDATE outbox_events SET attempts = 8 WHERE id = '{swept}';")
    run = bench.relay(REVENUEOS_FAULT_INJECT="consumer_error", REVENUEOS_FAULT_EVENT_ID=fails)
    assert run.rc == 4
    want = {(ok, str(TA)): "acknowledged", (fails, str(TA)): "failed", (rejected, str(TB)): "quarantined_rejected",
            (swept, str(TB)): "sweep_quarantined"}
    assert Counter((r["event_id"], r["tenant_id"], r["outcome"]) for r in run.of("delivery")) == Counter(
        {(*ids, outcome): 1 for ids, outcome in want.items()})
    q = bench.queue()
    assert [q[e].quarantine for e in (ok, fails, rejected, swept)] == ["", "", "rejected", "attempts_exhausted"]
    bench.db.sql("UPDATE goal_requests SET created_at = now() - interval '8 days', expires_at = now() - interval '1 day';")
    assert bench.purge().rc == 0  # its output passes the same checks


@sec(50)
def test_reconciliation_at_start_and_end_finds_a_lost_inbox_row(bench: Bench) -> None:
    """S02-SEC-50 (SR-78 c): two summaries in a clean run. With the inbox row of a published event gone (removed with
    foreign keys switched off for one operator session; the constraints stay), exit 6 and one alert per finding."""
    with bench.api() as cast:
        event = bench.event_of(cast.goal("a"))
        clean = bench.relay()
        assert clean.rc == 0 and [r["count"] for r in clean.of("reconciliation")] == [0, 0]
        bench.db.sql(f"SET session_replication_role = replica; DELETE FROM consumer_inbox WHERE event_id = '{event}';")
        cast.goal("a")  # the relay knows a tenant only by its waiting events (design 3.8)
    run = bench.relay()
    assert run.rc == 6 and run.outcomes() == Counter(acknowledged=1)
    found = {(r["event_id"], r["tenant_id"], r["alert"]) for r in run.of("reconciliation") if "alert" in r}
    assert found == {(event, str(TA), "published_without_inbox_row")}
