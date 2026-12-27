"""S02-SEC-49 (GATE): crash points K1 to K12 and K14 of S02_DB_RELAY_DESIGN section 4, and four relays at once.

K13 (a migration that fails half way) is ``test_s02_scratch_cluster.py::test_upgrade_without_the_copy_policies_fails``;
K14 is ``test_s02_relay_delivery.py::test_false_success_is_a_missing_receipt``.
"""

from __future__ import annotations

import os
import signal
import subprocess
import shlex
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pytest

from revenueos_testlib import new_key
from security._proc import RUN_ENV
from security._relay import CONSUMER, KILLED, RELAY_ENV, Bench, history
from security._s02 import command_body
from security._scratch import TA

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.S02_SEC_49,
              pytest.mark.requires_env(*RELAY_ENV, *RUN_ENV)]


def _two_events(bench: Bench) -> tuple[str, str]:
    """(first event, of tenant A; a later event of tenant B): both are in the first batch, in this order."""
    with bench.api() as cast:
        return bench.event_of(cast.goal("a")), bench.event_of(cast.goal("b"))


# point: (attempts of the first event, leased, its inbox rows, published) right after the kill; attempts at the end
KILLS = {
    "relay_kill_before_claim": ((0, False, 0, False), 1),
    "relay_kill_before_claim_commit": ((0, False, 0, False), 1),
    "relay_kill_after_claim": ((1, True, 0, False), 2),
    "relay_kill_after_signal": ((1, True, 0, False), 2),  # S03: Temporal knows, nothing is in the database
    "consumer_kill_before_commit": ((1, True, 0, False), 2),
    "relay_kill_after_deliver": ((1, True, 1, False), 2),
    "relay_kill_before_ack_commit": ((1, True, 1, False), 2),
    "relay_kill_after_ack": ((1, False, 1, True), 1),
}


@pytest.mark.parametrize("point", KILLS)
def test_kill_points(bench: Bench, point: str) -> None:
    """K1 to K7: the state of the table, then recovery with one effect per event. While a lease is live, a run-once
    relay exits 4 and changes nothing."""
    first, second = _two_events(bench)
    before = bench.goals()
    state, attempts = KILLS[point]
    killed = bench.relay(REVENUEOS_FAULT_INJECT=point)
    assert (killed.rc, killed.stderr) == (KILLED, "")
    q = bench.queue()
    e = q[first]
    assert (e.attempts, e.leased, bench.inbox()[(str(TA), CONSUMER, first)], e.published) == state, vars(e)
    assert (e.receipt == CONSUMER) is e.published
    if q[second].leased:
        waiting = bench.relay()
        assert (waiting.rc, waiting.outcomes()) == (4, Counter())
        assert {k: vars(v) for k, v in bench.queue().items()} == {k: vars(v) for k, v in q.items()}
        bench.end_leases()
    else:
        assert point in ("relay_kill_before_claim", "relay_kill_before_claim_commit")
    assert bench.relay().rc == 0
    bench.delivered_exactly_once()
    assert bench.queue()[first].attempts == attempts
    assert bench.goals() == before


def test_a_real_lease_ends_by_itself(bench: Bench) -> None:
    """Design 3.6: at least one test waits for a real, short lease."""
    _two_events(bench)
    lease = {"REVENUEOS_RELAY_TEST_LEASE_MS": 4000}
    assert bench.relay(REVENUEOS_FAULT_INJECT="relay_kill_after_claim", **lease).rc == KILLED
    end = time.monotonic() + 4.2
    assert bench.relay(**lease).rc == 4
    time.sleep(max(0, end - time.monotonic()))
    assert bench.relay(**lease).rc == 0
    bench.delivered_exactly_once()
    assert {e.attempts for e in bench.queue().values()} == {2}


def test_postgresql_killed_during_relay_work(bench: Bench) -> None:
    """K8: SIGKILL to PostgreSQL between the consumer's commit and the acknowledgement. Runs fail with exit 7 until the
    database is back; the committed inbox row and the lease survive the recovery; then as K5: two deliveries, one effect."""
    first, second = _two_events(bench)
    relay = bench.start_relay("--once", REVENUEOS_FAULT_INJECT="relay_slow_past_lease", REVENUEOS_RELAY_TEST_LEASE_MS=60_000)
    scratch = bench.db.scratch
    try:
        end = time.monotonic() + 30
        while not bench.inbox():
            assert time.monotonic() < end and relay.popen.poll() is None, "the consumer never committed"
            time.sleep(0.1)
        scratch.ok("pg-kill")
        try:
            assert bench.relay().rc == 7
        finally:
            scratch.ok("pg-start")
        relay.popen.kill()  # it still sleeps; its connections are gone, and what it held is in the database
    finally:
        relay.kill()
    q = bench.queue()
    assert [(q[e].attempts, q[e].leased, q[e].published) for e in (first, second)] == [(1, True, False)] * 2
    assert bench.inbox() == Counter({(str(TA), CONSUMER, first): 1})
    assert bench.relay().rc == 4
    bench.end_leases()
    assert bench.relay().rc == 0
    bench.delivered_exactly_once()
    assert bench.queue()[first].attempts == 2


def test_poison_event_costs_the_others_one_attempt(bench: Bench) -> None:
    """K9 (N-65): the relay dies on this event every time. The sweep quarantines it at the limit, with an alert; its later
    version is held; the good event of its first batch is delivered with 2 attempts."""
    with bench.api() as cast:
        goal = history(bench, cast, versions=2)
        good = bench.event_of(cast.goal("b"))
    bad, held = bench.event_of(goal, 1), bench.event_of(goal, 2)
    fault = {"REVENUEOS_FAULT_INJECT": "relay_poison_kill", "REVENUEOS_FAULT_EVENT_ID": bad}
    for n in range(1, 9):
        assert bench.relay(**fault).rc == KILLED
        assert bench.queue()[bad].attempts == n
        bench.end_leases()
    last = bench.relay(**fault)
    assert last.rc == 5
    swept = [(r["event_id"], r["alert"]) for r in last.of("delivery") if r["outcome"] == "sweep_quarantined"]
    assert swept == [(bad, "event_quarantined")]
    q = bench.queue()
    assert (q[bad].quarantine, q[bad].attempts) == ("attempts_exhausted", 8)
    assert (q[good].published, q[good].attempts) == (True, 2)
    assert (q[held].published, q[held].attempts) == (False, 0)
    assert [k[2] for k in bench.inbox()] == [good]


@pytest.mark.parametrize("other_relay", [True, False], ids=["taken-over", "alone"])
def test_late_acknowledgement_changes_nothing(bench: Bench, other_relay: bool) -> None:
    """K10 (N-58): the process hangs longer than its lease; the late acknowledgement changes 0 rows, ``lease_lost``."""
    with bench.api() as cast:
        event = bench.event_of(cast.goal("a"))
    slow = bench.start_relay("--once", REVENUEOS_FAULT_INJECT="relay_slow_past_lease", REVENUEOS_RELAY_TEST_LEASE_MS=3000)
    try:
        if other_relay:
            end = time.monotonic() + 20
            while (e := bench.queue()[event]).attempts != 1 or not bench.inbox():
                assert time.monotonic() < end, vars(e)
                time.sleep(0.05)
            bench.end_leases()  # the slow relay sleeps on; the other one takes over
            other = bench.relay()
            assert (other.rc, other.outcomes()) == (0, Counter(acknowledged=1))
            published_at = bench.queue()[event].published_at
        run = slow.finish()
    finally:
        slow.kill()
    assert run.rc == 0
    assert run.outcomes() == (Counter(lease_lost=1) if other_relay else Counter(lease_lost=1, acknowledged=1))
    if other_relay:
        assert bench.queue()[event].published_at == published_at, "the late acknowledgement wrote to a published event"
    bench.delivered_exactly_once()
    assert bench.queue()[event].attempts == 2


def test_api_killed_between_goal_update_and_event_insert(bench: Bench) -> None:
    """K11: SIGKILL to the API while its transaction waits at the event insert, with the goal already updated. Nothing
    stays; the client repeats with the same key at a new API process and gets one 200 and one event."""
    key = new_key()
    with bench.api() as cast:
        goal = cast.goal("a")
        before = (bench.goals(), len(bench.queue()))
        locker = subprocess.Popen([*shlex.split(os.environ["REVENUEOS_S02_SCRATCH_CMD"]), "sql", bench.db.name], text=True,
                                  stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        locker.stdin.write("BEGIN; LOCK TABLE domain_events IN SHARE MODE; SELECT pg_sleep(4); COMMIT;")
        locker.stdin.close()
        granted = "SELECT count(*) FROM pg_locks WHERE relation = 'domain_events'::regclass AND mode = 'ShareLock' AND granted"
        _until(lambda: bench.db.one(granted) == "1")
        own = cast.own
        with ThreadPoolExecutor(1) as pool:
            sent = pool.submit(own.send, goal, command_body("pause", 1), key)
            waiting = ("SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a USING (pid) WHERE NOT l.granted AND "
                       "l.relation = 'domain_events'::regclass AND a.usename = 'revenueos_app' AND a.query ILIKE '%INSERT INTO domain_events%' "
                       "AND EXISTS (SELECT 1 FROM pg_locks g WHERE g.pid = l.pid AND g.relation = 'goals'::regclass "
                       "AND g.mode = 'RowExclusiveLock' AND g.granted)")
            _until(lambda: bench.db.one(waiting) == "1")
            os.kill(cast.pid, signal.SIGKILL)
            assert sent.exception(timeout=30) is not None, "the client got an answer from a killed API"
        assert locker.wait(30) == 0
    _until(lambda: bench.db.one("SELECT count(*) FROM pg_stat_activity WHERE usename = 'revenueos_app'") == "0")
    assert (bench.goals(), len(bench.queue())) == before
    with bench.api() as cast:
        r = cast.own.send(goal, command_body("pause", 1), key)
        assert (r.status_code, r.json()["row_version"]) == (200, 2), r.text[:300]
    assert [e.version for e in bench.queue().values()] == [1, 2]


def _until(done, timeout: float = 20) -> None:
    end = time.monotonic() + timeout
    while not done():
        assert time.monotonic() < end, "condition not reached in time"
        time.sleep(0.05)


def test_purge_killed_before_commit_deletes_nothing(bench: Bench) -> None:
    """K12 (N-64)."""
    with bench.api() as cast:
        cast.goal("a")
        cast.goal("b")
    bench.db.sql("UPDATE goal_requests SET created_at = now() - interval '8 days', expires_at = now() - interval '1 day';")
    killed = bench.purge(REVENUEOS_FAULT_INJECT="purge_kill")
    assert (killed.rc, killed.of("purge")) == (KILLED, [])
    assert bench.db.one("SELECT count(*) FROM goal_requests") == "2"
    run = bench.purge()
    assert (run.rc, [r["count"] for r in run.of("purge")]) == (0, [2])
    assert bench.db.one("SELECT count(*) FROM goal_requests") == "0"


MOST_THEFTS = 40
# Up to 40 times: wait for a live lease, and end all there are. In one session, because a new one for each time is too slow to meet
# many. A minute ago and not now(): an acknowledgement compares with the start of its own transaction, which may be a little earlier.
END_LEASES = f"""
CREATE TABLE public.qa_ended (n int);
DO $$
DECLARE ended int; latest timestamptz := clock_timestamp() + interval '60 seconds';
BEGIN
  WHILE (SELECT count(*) FROM public.qa_ended) < {MOST_THEFTS} AND clock_timestamp() < latest LOOP
    UPDATE outbox_events SET claimed_until = clock_timestamp() - interval '1 minute'
     WHERE claimed_until > clock_timestamp() AND published_at IS NULL;
    GET DIAGNOSTICS ended = ROW_COUNT;
    IF ended > 0 THEN INSERT INTO public.qa_ended VALUES (ended); END IF;
    COMMIT;
    PERFORM pg_sleep(CASE WHEN ended > 0 THEN 0.1 ELSE 0.002 END);
  END LOOP;
END $$;
"""


@pytest.mark.parametrize("lost_leases", [False, True], ids=["normal-lease", "lost-leases"])
def test_four_relays_during_writes(bench: Bench, lost_leases: bool) -> None:
    """N-32: 16 goals with 9 versions each, of two tenants, written while four relays run. One effect per event, in version order;
    every attempt has one recorded end; nothing quarantined.

    ``lost-leases``: again and again, all leases of the moment end in the database while their relays are still at work, so another
    relay takes the event over in the middle of a delivery. Before, a lease of 20 ms did this. On a busy machine check and
    acknowledgement did not fit into it, and events used up all 50 attempts. Now the speed does not matter: one end of all leases
    costs an event at most one attempt, so with 40 of them and a limit of 50 nothing can be quarantined."""
    settings = {"REVENUEOS_RELAY_MAX_ATTEMPTS": 50, "REVENUEOS_RELAY_BACKOFF_CAP_S": 1} if lost_leases else {}

    def finished() -> bool:
        """Also at the first quarantine: it holds back later versions for good, so waiting for them would only hide it."""
        q = bench.queue().values()
        return any(e.quarantine for e in q) or all(e.published for e in q)

    with bench.api() as cast, ThreadPoolExecutor(5) as pool:
        relays = [bench.start_relay(REVENUEOS_RELAY_POLL_INTERVAL_MS=10, **settings) for _ in range(4)]
        try:
            for r in relays:
                r.wait_for('"startup"')
            thief = pool.submit(bench.db.sql, END_LEASES) if lost_leases else None
            writes = [pool.submit(history, bench, cast, tenant="ab"[i % 2], versions=9) for i in range(16)]
            goals = [w.result() for w in writes]
            _until(finished, 120)
            if thief:
                thief.result(timeout=90)
        finally:
            runs = [r.stop() for r in relays]
    ended = [int(n) for (n,) in bench.db.sql("SELECT n FROM public.qa_ended")] if lost_leases else []
    assert [r.rc for r in runs] == [0] * 4
    q = bench.queue()
    assert not [e for e in q.values() if e.quarantine], "an event was quarantined"
    assert len(q) == 9 * 16 and {e.goal for e in q.values()} == set(goals)
    bench.delivered_exactly_once()
    outcomes = sum((r.outcomes() for r in runs), Counter())
    assert outcomes == Counter(acknowledged=len(q)) + Counter(lease_lost=sum(ended)), (outcomes, ended)
    assert sum(outcomes.values()) == sum(e.attempts for e in q.values()) and max(e.attempts for e in q.values()) <= 1 + len(ended)
    assert not lost_leases or sum(ended) >= 20, f"too few leases were lost to show anything: {ended}"
    assert sum(1 for r in runs if r.outcomes()["acknowledged"]) >= 2, "only one relay worked: nothing ran at the same time"
    print(f"leases ended: {sum(ended)} in {len(ended)} times, most attempts {max(e.attempts for e in q.values())}, {dict(outcomes)}")
