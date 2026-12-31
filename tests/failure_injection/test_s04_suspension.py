"""SR-153 (S04-SEC-13): a customer is suspended while its effects never stop. GATE.

The effects are the real ``lock_goal_for_effect`` on the real app engine, with the time limit of the activities; the suspension is the real
``revenueos-seed set-tenant-status`` as a process of its own. Throwaway PostgreSQL, no Temporal. What must not happen, written down first:

* N1  effects overlap, so at every moment one holds the locks, and a suspension waits longer than one second;
* N2  the same for the way back: a refused effect holds the same locks;
* N3  an effect is allowed after the suspension has committed;
* N4  a deadlock, a lock timeout or any other error, in an effect or in the command;
* N5  an effect of this customer passes a suspension that already waits, or one that is running waits for it when it asks a second time;
* N6  an effect of another customer waits;
* N7  two suspensions at once: one fails, or both say that they changed it;
* N8  a suspension and a resumption at once: one fails, or the end is not what the later one asked for;
* N9  an effect that does not end: the command waits past its own limit, says nothing, changes something or leaves a lock behind;
* N10 this file is green although a part of the gate is missing, because the computer is fast;
* N11 a command killed with SIGKILL, at the gate or between its ``UPDATE`` and the commit, changes something or leaves a lock behind;
* N12 a command that gives up does not say who is in the way;
* N13 the gate has the number of another advisory lock.

**The load does not depend on the speed of the computer (N10).** An effect keeps its locks until another effect has them too, so without the
gate a suspension never finds the row free. The controls take one part of the gate away under this same load.
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from itertools import groupby
from typing import Any, NamedTuple

import pytest

from security._s04 import Ledger
from security._scratch import scratch_cluster

pytestmark = [
    pytest.mark.security, pytest.mark.failure_injection, pytest.mark.S04_SEC_13,
    pytest.mark.requires_env("REVENUEOS_S02_SCRATCH_CMD", "REVENUEOS_FI_PROJECT"),
]
A, R = uuid.UUID("019b1a00-5eed-7000-8000-00000000000a"), uuid.UUID("019b1a00-5eed-7000-8000-00000000000d")  # two of the seeded customers
ALLOWED, REFUSED = "allowed", "tenant_not_active"
WITHIN = 1.0  # seconds of the server's clock
NO_OTHER = 0.3  # an effect ends after this time if no other one has come in; so a suspension that waits in front of the others gets its turn
PATIENCE = 30  # for a command that should have ended long ago
GATE = 5002  # 5001 is the identity lock of S05
OWN_LIMIT = 10  # of the command; an effect ends after 5 s at the latest


@pytest.fixture(scope="module")
def scratch() -> Iterator:
    with scratch_cluster() as s:
        yield s


@pytest.fixture(scope="module")
def template(scratch):
    db = scratch.new().make_empty_head()
    scratch.ok("seed", db.name, "tenants")
    return db


@pytest.fixture
def ledger(scratch, template) -> Iterator[Ledger]:
    bench = Ledger(scratch.new(template.name), pool=40)
    try:
        yield bench
    finally:
        bench.close()


class Seen(NamedTuple):
    at: datetime  # the server's clock, after the locks were taken
    answer: str
    at_its_end: str  # the status of the customer, asked again in the same transaction just before its end


class Changed:
    """The connection of an effect without the gate, or with the gate only after the lock on the row (``late``)."""

    def __init__(self, conn: Any, late: bool = False) -> None:
        self.conn, self.late, self.gate = conn, late, None

    def execute(self, statement: Any, params: Any = None) -> Any:
        if "pg_advisory" in str(statement):
            self.gate = (statement, params)
            return None
        answer = self.conn.execute(statement, params)
        if self.late and self.gate and "FOR SHARE" in str(statement):
            self.conn.execute(*self.gate)
        return answer


def _effect(ledger: Ledger, tenant: uuid.UUID, goal: uuid.UUID, meanwhile: Callable[[], object] = lambda: None,
            change: Callable[[Any], Any] = lambda conn: conn) -> Seen:
    from sqlalchemy import text

    from revenueos_persistence import tenant_transaction
    from revenueos_persistence.effect_guard import LockedGoal, lock_goal_for_effect

    with tenant_transaction(ledger.app, tenant) as conn:
        conn.execute(text("SET LOCAL transaction_timeout = '5s'"))  # as in the activities
        used = change(conn)
        got = lock_goal_for_effect(used, tenant, goal)
        assert used is conn or used.gate, "vacuous: the guard has no gate that could be taken away"
        meanwhile()
        status = conn.execute(text("SELECT status FROM tenants WHERE id = :id"), {"id": tenant}).scalar_one()
    return Seen(got.db_now, ALLOWED, status) if isinstance(got, LockedGoal) else Seen(got.goal.db_now, got.reason, status)


class Load:
    """So many effects of customer R at the same time, each on its own goal and one after the other, until the block ends.

    ``lasts``: how long an effect keeps its locks, in seconds; ``None``: until another one has them too.
    """

    def __init__(self, ledger: Ledger, effects: int, change: Callable[[Any], Any] = lambda conn: conn, lasts: float | None = None) -> None:
        self.ledger, self.goals, self.change, self.lasts = ledger, ledger.goals(*[R] * effects), change, lasts
        self.seen: list[Seen] = []
        self.errors: list[str] = []
        self.came, self.over, self.turn = 0, False, threading.Condition()

    def _hold(self) -> None:
        if self.lasts is not None:
            time.sleep(self.lasts)
            return
        with self.turn:
            self.came += 1
            mine = self.came
            self.turn.notify_all()
            self.turn.wait_for(lambda: self.came > mine or self.over, NO_OTHER)

    def _work(self, goal: uuid.UUID, begun: threading.Barrier) -> None:
        begun.wait()
        while not self.over:
            try:
                self.seen.append(_effect(self.ledger, R, goal, self._hold, self.change))
            except Exception as exc:  # noqa: BLE001 (every error is a finding, whatever its type)
                self.errors.append(f"{type(exc).__name__}: {str(getattr(exc, 'orig', exc)).splitlines()[0][:120]}")

    def __enter__(self) -> Load:
        begun = threading.Barrier(len(self.goals))
        self.threads = [threading.Thread(target=self._work, args=(goal, begun)) for goal in self.goals]
        for thread in self.threads:
            thread.start()
        self.more(len(self.goals) * 3)
        return self

    def __exit__(self, *_: object) -> None:
        self.over = True
        with self.turn:
            self.turn.notify_all()
        for thread in self.threads:
            thread.join(30)
        assert not any(thread.is_alive() for thread in self.threads), "an effect did not end"

    def more(self, effects: int, answer: str = ALLOWED) -> None:
        """Wait for so many more effects with this answer."""
        def count() -> int:
            return sum(s.answer == answer for s in list(self.seen))

        want = count() + effects
        _wait(lambda: count() >= want or self.errors, f"{effects} more effects with the answer {answer}")

    def fine(self) -> None:
        """N3 and N4. No status changes under a running effect, so an effect whose customer is suspended at its end was not allowed."""
        assert self.errors == [], (len(self.errors), self.errors[:3])
        assert {(s.answer, s.at_its_end) for s in self.seen} <= {(ALLOWED, "active"), (REFUSED, "suspended")}

    def phases(self) -> list[str]:
        """The answers in the order of the server's clock, equal neighbours as one. An allowed effect after a refused one shows here."""
        return [answer for answer, _ in groupby(s.answer for s in sorted(self.seen))]


def _wait(condition: Callable[[], object], what: str, seconds: float = 30) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, f"not within {seconds} s: {what}"
        time.sleep(0.02)


def _command(ledger: Ledger, *args: str, program: str = "seed") -> Any:
    return ledger.db.scratch.call(program, ledger.db.name, *args)


def _set(ledger: Ledger, status: str, program: str = "seed") -> Any:
    return _command(ledger, "set-tenant-status", str(R), status, program=program)


def _end(command: Future) -> Any:
    """What the command said. Without a gate it ends only with the effects, and those end after this failure."""
    try:
        return command.result(PATIENCE)
    except TimeoutError:
        raise AssertionError(f"the command still waits after {PATIENCE} s") from None


def _said(run: Any, status: str, how: str = "changed") -> None:
    assert (run.returncode, run.stdout) == (0, f"REVENUEOS_TENANT_R_STATUS={status}\n"), (run.returncode, run.stderr[-300:])
    assert run.stderr == f"seed: tenant R {R} {status} {how}\n"


def _status(ledger: Ledger) -> str:
    return ledger.one("SELECT status FROM tenants WHERE id = %s", (R,))


def _waiting(ledger: Ledger, mode: str) -> int:
    """Requests that wait for the gate: ``ExclusiveLock`` from a command, ``ShareLock`` from an effect. Everybody may see the locks."""
    return ledger.one("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND classid = %s AND NOT granted AND mode = %s AND database = "
                      "(SELECT oid FROM pg_database WHERE datname = current_database())", (GATE, mode))


def _locks(ledger: Ledger) -> int:
    """Every advisory lock and every lock of a change of ``tenants``, granted or not."""
    return ledger.one("SELECT count(*) FROM pg_locks WHERE (locktype = 'advisory' OR relation = 'tenants'::regclass AND mode <> 'AccessShareLock') "
                      "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())")


def _writing(ledger: Ledger) -> int:
    """Transactions that have come to the ``UPDATE`` of ``tenants``. Only a command writes there."""
    return ledger.one("SELECT count(*) FROM pg_locks WHERE relation = 'tenants'::regclass AND mode = 'RowExclusiveLock' AND database = "
                      "(SELECT oid FROM pg_database WHERE datname = current_database())")


def _waited(ledger: Ledger, load: Load, answer: str) -> float:
    """From the start of the command's transaction (``updated_at``) to the first effect that saw what it had committed, on one clock."""
    began = ledger.one("SELECT updated_at FROM tenants WHERE id = %s", (R,))
    return min((s.at - began).total_seconds() for s in list(load.seen) if s.answer == answer and s.at > began)


# ---------------------------------------------------------------------------
# N1 to N4: the drill
# ---------------------------------------------------------------------------
BACK, SEED = ("set-tenant-status", str(R), "active"), ("tenants",)  # the seed of all customers writes the status as well


@pytest.mark.parametrize(("effects", "lasts", "back"), [(16, None, BACK), (32, None, SEED), (16, 0.01, BACK), (16, 0.05, BACK), (32, 0.05, BACK)],
                         ids=["16-overlapping", "32-overlapping", "16-of-10-ms", "16-of-50-ms", "32-of-50-ms"])
def test_a_suspension_does_not_wait_for_effects_that_come_later(ledger, effects, lasts, back) -> None:
    """Three times there and back under one load."""
    waits: list[float] = []
    with ThreadPoolExecutor(1) as pool, Load(ledger, effects, lasts=lasts) as load:
        for _ in range(3):
            _said(_end(pool.submit(_set, ledger, "suspended")), "suspended")
            load.more(effects, REFUSED)
            waits.append(_waited(ledger, load, REFUSED))
            run = _end(pool.submit(_command, ledger, *back))
            assert run.returncode == 0, run.stderr[-300:]
            load.more(effects)
            waits.append(_waited(ledger, load, ALLOWED))
    print(f"{effects} effects at once, {len(load.seen)} in all; suspended and active again after {', '.join(f'{w:.3f}' for w in waits)} s")
    load.fine()
    assert load.phases() == [*[ALLOWED, REFUSED] * 3, ALLOWED]
    assert max(waits) <= WITHIN, waits


# ---------------------------------------------------------------------------
# N10: the same load, and one part of the gate is missing
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("missing", ["guard", "command"])
def test_control_without_the_gate_the_same_load_holds_a_suspension_up(ledger, missing) -> None:
    """Three times as long as the drill allows, and it still waits; it commits only when the effects stop."""
    change = Changed if missing == "guard" else lambda conn: conn
    with ThreadPoolExecutor(1) as pool:
        with Load(ledger, 16, change) as load:
            asked = pool.submit(_set, ledger, "suspended", "seed" if missing == "guard" else "seed-without-gate")
            _wait(lambda: _writing(ledger), "the command has come to its UPDATE")
            before = len(load.seen)
            time.sleep(3 * WITHIN)
            passed = len(load.seen) - before
            assert not asked.done() and _status(ledger) == "active", "the drill would not have seen that this part is missing"
        run = _end(asked)
    print(f"without the gate in the {missing}: it still waited after {3 * WITHIN} s, and {passed} effects had passed it")
    assert run.returncode == 0 and _status(ledger) == "suspended", run.stderr[-300:]
    assert missing == "guard" or run.stderr.endswith("left out: 1\n"), "vacuous: the command has no gate that could be left out"
    load.fine()
    assert passed >= 16 and set(load.phases()) <= {ALLOWED, REFUSED}


def test_control_a_gate_after_the_row_deadlocks(ledger) -> None:
    with ThreadPoolExecutor(1) as pool, Load(ledger, 16, lambda conn: Changed(conn, late=True)) as load:
        run = _end(pool.submit(_set, ledger, "suspended"))
    assert "deadlock detected" in " ".join([*load.errors, run.stderr]), "the drill would not have seen the wrong order"


# ---------------------------------------------------------------------------
# N5 to N8: who waits for whom, one step after the other, without any measured time
# ---------------------------------------------------------------------------
class Open:
    """One effect of customer R that has its locks and does not end before the block does. It has no time limit of its own."""

    def __init__(self, ledger: Ledger, change: Callable[[Any], Any] = lambda conn: conn) -> None:
        self.ledger, self.goal, self.change = ledger, ledger.goal(R), change

    def ask(self) -> str:
        from revenueos_persistence.effect_guard import LockedGoal, lock_goal_for_effect

        return ALLOWED if isinstance(lock_goal_for_effect(self.change(self.conn), R, self.goal), LockedGoal) else REFUSED

    def __enter__(self) -> Open:
        from revenueos_persistence import tenant_transaction

        self.transaction = tenant_transaction(self.ledger.app, R)
        self.conn = self.transaction.__enter__()
        self.pid = self.conn.exec_driver_sql("SELECT pg_backend_pid()").scalar_one()
        assert self.ask() == ALLOWED
        return self

    def __exit__(self, *exc: Any) -> None:
        self.transaction.__exit__(*exc)


def test_one_customer_waits_in_order_and_another_one_not_at_all(ledger) -> None:
    late, others = ledger.goal(R), ledger.goals(*[A] * 16)
    with ThreadPoolExecutor(2) as pool:
        with Open(ledger) as running:
            command = pool.submit(_set, ledger, "suspended")
            _wait(lambda: _waiting(ledger, "ExclusiveLock") == 1, "the suspension waits for the running effect")
            behind = pool.submit(_effect, ledger, R, late)
            _wait(lambda: _waiting(ledger, "ShareLock") == 1, "the later effect waits behind the suspension")  # N5
            assert running.ask() == ALLOWED, "``run_tool`` takes the locks twice in one transaction"
            assert [_effect(ledger, A, goal)[1:] for goal in others] == [(ALLOWED, "active")] * 16  # N6
            assert (_waiting(ledger, "ExclusiveLock"), _waiting(ledger, "ShareLock")) == (1, 1), "vacuous: nobody waited any more"
            assert not command.done() and not behind.done() and _status(ledger) == "active"
        _said(_end(command), "suspended")
        assert _end(behind)[1:] == (REFUSED, "suspended")
    assert _effect(ledger, A, others[0]).answer == ALLOWED


@pytest.mark.parametrize(("first", "second", "said"), [
    ("suspended", "suspended", ("changed", "unchanged")), ("suspended", "active", ("changed", "changed")),
    ("active", "suspended", ("unchanged", "changed"))])
def test_two_commands_at_once_take_their_turn(ledger, first, second, said) -> None:
    """N7, N8: both have asked before either can go on, and the second one decides."""
    goal, commands = ledger.goal(R), []
    with ThreadPoolExecutor(2) as pool:
        with Open(ledger):
            for n, status in enumerate((first, second), 1):
                commands.append(pool.submit(_set, ledger, status))
                _wait(lambda n=n: _waiting(ledger, "ExclusiveLock") == n, f"command {n} waits")
        for command, status, how in zip(commands, (first, second), said, strict=True):
            _said(_end(command), status, how)
    assert _status(ledger) == second
    assert _effect(ledger, R, goal).answer == (ALLOWED if second == "active" else REFUSED)


def test_opposite_commands_under_load(ledger) -> None:
    """N4, N8 in any order, five times: what the two say and what is in the row fit together, and every effect sees one of the two."""
    with ThreadPoolExecutor(2) as pool, Load(ledger, 16) as load:
        for _ in range(5):
            before = _status(ledger)
            runs: dict[str, Future] = {status: pool.submit(_set, ledger, status) for status in ("suspended", "active")}
            changed = 0
            for status, run in runs.items():
                how = "unchanged" if _end(run).stderr.endswith(" unchanged\n") else "changed"
                _said(run.result(), status, how)
                changed += how == "changed"
            after = _status(ledger)
            assert changed == (2 if after == before else 1), (before, after, changed)
            load.more(16, ALLOWED if after == "active" else REFUSED)
    load.fine()


# ---------------------------------------------------------------------------
# N9: the command's own limit
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("held", ["gate", "row"])
def test_the_command_gives_up_after_its_own_limit(ledger, held) -> None:
    """``row``: whoever holds the row did not come through the gate, for example SQL by hand."""
    goal = ledger.goal(R)
    with ThreadPoolExecutor(1) as pool, Open(ledger, Changed if held == "row" else lambda conn: conn) as holder, ledger.no_effect():
        began = time.monotonic()
        run = _end(pool.submit(_set, ledger, "suspended"))
        took = time.monotonic() - began
    assert (run.returncode, run.stdout) == (2, ""), run.stderr[-300:]
    refusal, *hints = run.stderr.splitlines()
    assert refusal.startswith("seed_refused:busy ") and all(hint.startswith("seed: ") for hint in hints), run.stderr[-900:]
    assert str(R) in refusal and "was not changed" in refusal and f"{OWN_LIMIT} s" in refusal and "postgresql://" not in run.stderr
    since = r"since before 20[-\d]+ [\d:]+ UTC" if held == "gate" else "may be"  # a lock on a row can be one that is in nobody's way
    assert re.fullmatch(rf"seed: in the way {since}: pid {holder.pid}, role revenueos_app, program \S+", hints[0]), hints  # N12
    assert "in the way" not in "".join(hints[1:]), "it names somebody who is not in the way"
    assert OWN_LIMIT <= took < OWN_LIMIT + 10, took
    assert _status(ledger) == "active" and _effect(ledger, R, goal).answer == ALLOWED, "it left something behind"
    _said(_set(ledger, "suspended"), "suspended")
    assert _effect(ledger, R, goal).answer == REFUSED


# ---------------------------------------------------------------------------
# N11: the command is killed
# ---------------------------------------------------------------------------
def _killed(ledger: Ledger, at: str) -> Any:
    return ledger.db.scratch.call("seed-killed", at, ledger.db.name, "set-tenant-status", str(R), "suspended")


def _nothing_left(ledger: Ledger) -> None:
    _wait(lambda: _locks(ledger) == 0, "no lock is left", 5)
    goal = ledger.goal(R)
    assert _status(ledger) == "active" and _effect(ledger, R, goal)[1:] == (ALLOWED, "active")
    _said(_set(ledger, "suspended"), "suspended")
    assert _effect(ledger, R, goal)[1:] == (REFUSED, "suspended")


def test_a_command_that_is_killed_at_the_gate_changes_nothing(ledger) -> None:
    """PostgreSQL may see only later that the program is gone, so its request can stay in the queue: until the running effects end."""
    later = ledger.goal(R)
    with ThreadPoolExecutor(2) as pool:
        with Open(ledger):
            command = pool.submit(_killed, ledger, "gate")
            _wait(lambda: _waiting(ledger, "ExclusiveLock") == 1, "the suspension waits for the running effect")
            run = _end(command)
            assert (run.returncode, run.stdout) == (137, "") and "killed 2 s after it asked" in run.stderr, run.stderr[-300:]
            behind = pool.submit(_effect, ledger, R, later)
            time.sleep(0.5)
            print(f"0.5 s after the kill: {_waiting(ledger, 'ExclusiveLock')} request of the dead command waits, the next effect waits: {not behind.done()}")
        assert _end(behind)[1:] == (ALLOWED, "active")
    _nothing_left(ledger)


def test_a_command_that_is_killed_before_its_commit_changes_nothing(ledger) -> None:
    with ThreadPoolExecutor(1) as pool, Load(ledger, 16) as load:
        run = _end(pool.submit(_killed, ledger, "update"))
        assert (run.returncode, run.stdout) == (137, "") and "killed after the UPDATE of 1 row" in run.stderr, run.stderr[-300:]
        load.more(32)
    load.fine()
    assert load.phases() == [ALLOWED]
    _nothing_left(ledger)
