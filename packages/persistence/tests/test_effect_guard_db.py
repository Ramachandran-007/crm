"""``effect_guard.lock_goal_for_effect``: checks 2 to 4 of design section 5.3, and that its locks hold (SR-122).

The refusals come first. The rows that change state here are written by the owner role inside the tenant's context, as an
operator would; no runtime role can suspend a tenant or quarantine an event with the app role's rights.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from conftest import INSERT_GOAL, INSERT_LEDGER, INSERT_OUTBOX, event_row, goal_row, seed_tenant
from revenueos_contracts import RunOutcome
from sqlalchemy import Connection, Engine, event, exc, text

from revenueos_persistence import tenant_transaction
from revenueos_persistence.advisory_locks import TENANT, hold_tenant_gate, lock_key, share_tenant
from revenueos_persistence.effect_guard import LockedGoal, NotAllowed, lock_goal_for_effect

pytestmark = pytest.mark.usefixtures("migrated")
SUSPEND = "UPDATE tenants SET status = 'suspended'"


@pytest.fixture(scope="module", autouse=True)
def no_rows_left(migrated: None, owner_engine: Engine) -> Iterator[None]:
    """The downgrade at the end of the session refuses the states that these tests leave."""
    yield
    with owner_engine.begin() as c:
        c.execute(text("TRUNCATE tenants CASCADE"))


def add_goal(app: Engine, tenant: uuid.UUID, **overrides: Any) -> uuid.UUID:
    goal = goal_row(tenant, **overrides)
    event = event_row(tenant, goal["id"])
    with tenant_transaction(app, tenant) as c:
        c.execute(INSERT_GOAL, goal)
        c.execute(INSERT_LEDGER, event)
        c.execute(INSERT_OUTBOX, event)
    return goal["id"]  # type: ignore[no-any-return]


def as_owner(owner: Engine, tenant: uuid.UUID, sql: str, **params: Any) -> None:
    with tenant_transaction(owner, tenant) as c:
        c.execute(text(sql), params)


def ask(app: Engine, tenant: uuid.UUID, goal: uuid.UUID) -> LockedGoal | NotAllowed:
    with tenant_transaction(app, tenant) as c:
        return lock_goal_for_effect(c, tenant, goal)


class Later(threading.Thread):
    """Runs ``what`` in a second connection."""

    def __init__(self, what: Callable[[], Any]) -> None:
        super().__init__(daemon=True)
        self.what, self.got, self.at = what, None, 0.0
        self.start()

    def run(self) -> None:
        try:
            self.got = self.what()
        except exc.DBAPIError as e:
            self.got = e
        self.at = time.monotonic()

    def waits(self) -> bool:
        self.join(0.6)
        return self.is_alive()

    def result(self) -> Any:
        self.join(15)
        assert not self.is_alive()
        return self.got


def test_a_goal_that_is_not_there(owner_engine: Engine, app_engine: Engine) -> None:
    tenant, other = seed_tenant(owner_engine), seed_tenant(owner_engine)
    goal = add_goal(app_engine, tenant)
    missing = NotAllowed("goal_not_found", None)
    assert ask(app_engine, tenant, uuid.uuid4()) == missing
    assert ask(app_engine, other, goal) == missing  # another tenant asks: the same answer
    with tenant_transaction(app_engine, other) as c:  # the IDs do not decide, the tenant of the transaction does
        assert lock_goal_for_effect(c, tenant, goal) == missing


def test_a_suspended_tenant(owner_engine: Engine, app_engine: Engine) -> None:
    tenant = seed_tenant(owner_engine)
    goal = add_goal(app_engine, tenant)
    as_owner(owner_engine, tenant, SUSPEND)
    got = ask(app_engine, tenant, goal)
    assert isinstance(got, NotAllowed) and got.reason == "tenant_not_active"
    assert got.goal is not None and got.goal.goal_id == goal and got.goal.status == "accepted"


def test_a_goal_with_a_quarantined_event(owner_engine: Engine, app_engine: Engine) -> None:
    tenant = seed_tenant(owner_engine)
    held, free = add_goal(app_engine, tenant), add_goal(app_engine, tenant)
    quarantine = "UPDATE outbox_events SET quarantined_at = {}, quarantine_reason = {} WHERE aggregate_id = :g"
    as_owner(owner_engine, tenant, quarantine.format("now()", "'rejected'"), g=held)
    got = ask(app_engine, tenant, held)
    assert isinstance(got, NotAllowed) and got.reason == "held" and got.goal is not None
    assert isinstance(ask(app_engine, tenant, free), LockedGoal)
    as_owner(owner_engine, tenant, quarantine.format("NULL", "NULL"), g=held)  # released (section 9.4)
    assert isinstance(ask(app_engine, tenant, held), LockedGoal)
    # The tenant comes first when both are true.
    as_owner(owner_engine, tenant, quarantine.format("now()", "'rejected'"), g=held)
    as_owner(owner_engine, tenant, SUSPEND)
    got = ask(app_engine, tenant, held)
    assert isinstance(got, NotAllowed) and got.reason == "tenant_not_active"


def test_the_reasons_are_the_ones_of_the_contracts() -> None:
    assert {"goal_not_found", "tenant_not_active", "held"} <= {o.value for o in RunOutcome}


def test_what_the_caller_gets(owner_engine: Engine, app_engine: Engine) -> None:
    tenant = seed_tenant(owner_engine)
    deadline = datetime.now(UTC) + timedelta(seconds=100)
    goal = add_goal(app_engine, tenant, deadline=deadline)
    got = ask(app_engine, tenant, goal)
    assert isinstance(got, LockedGoal)
    assert (got.tenant_id, got.goal_id, got.status, got.row_version) == (tenant, goal, "accepted", 1)
    assert (got.interrupted_status, got.requested_roles, got.requested_by) == (None, None, "synthetic-principal-1")
    assert got.max_model_spend_minor == 20000 and got.deadline == deadline and 90 < got.seconds_left <= 100
    assert abs((got.db_now - datetime.now(UTC)).total_seconds()) < 5
    # Status and deadline are not decided here (step 5): the caller gets the row and a number that is not positive.
    late = add_goal(app_engine, tenant)
    sql = "UPDATE goals SET status = 'cancelled', deadline = clock_timestamp() - interval '5 seconds', requested_roles = :r WHERE id = :g"
    as_owner(owner_engine, tenant, sql, g=late, r=["business_owner", "enterprise_supervisor"])
    got = ask(app_engine, tenant, late)
    assert isinstance(got, LockedGoal) and got.status == "cancelled" and got.seconds_left in (-5, -6, -4)
    assert got.requested_roles == ("business_owner", "enterprise_supervisor")


def test_a_later_suspension_waits_for_the_effect(owner_engine: Engine, app_engine: Engine) -> None:
    tenant = seed_tenant(owner_engine)
    goal = add_goal(app_engine, tenant)
    with tenant_transaction(app_engine, tenant) as c:
        assert isinstance(lock_goal_for_effect(c, tenant, goal), LockedGoal)
        suspension = Later(lambda: as_owner(owner_engine, tenant, SUSPEND))
        assert suspension.waits()
        c.execute(text("UPDATE goals SET status = 'planning', row_version = 2 WHERE id = :g"), {"g": goal})  # the effect
        effect_done = time.monotonic()
    assert suspension.result() is None and suspension.at >= effect_done
    got = ask(app_engine, tenant, goal)
    assert isinstance(got, NotAllowed) and got.reason == "tenant_not_active"
    assert got.goal is not None and got.goal.status == "planning"


def test_an_earlier_suspension_stops_the_effect(owner_engine: Engine, app_engine: Engine) -> None:
    """The effect starts while the suspension is not committed yet: it waits, and then it sees it."""
    tenant = seed_tenant(owner_engine)
    goal = add_goal(app_engine, tenant)
    with tenant_transaction(owner_engine, tenant) as c:
        c.execute(text(SUSPEND))
        effect = Later(lambda: ask(app_engine, tenant, goal))
        assert effect.waits()
    got = effect.result()
    assert isinstance(got, NotAllowed) and got.reason == "tenant_not_active"


def test_two_goals_of_one_tenant_do_not_wait_and_two_effects_of_one_goal_do(owner_engine: Engine, app_engine: Engine) -> None:
    tenant = seed_tenant(owner_engine)
    one, two = add_goal(app_engine, tenant), add_goal(app_engine, tenant)
    with tenant_transaction(app_engine, tenant) as c:
        first = lock_goal_for_effect(c, tenant, one)
        assert isinstance(first, LockedGoal)
        assert isinstance(Later(lambda: ask(app_engine, tenant, two)).result(), LockedGoal)
        same = Later(lambda: ask(app_engine, tenant, one))
        assert same.waits()
        c.execute(text("UPDATE goals SET row_version = 2, updated_at = now() WHERE id = :g"), {"g": one})
        before = c.execute(text("SELECT clock_timestamp()")).scalar_one()
    second = same.result()
    # What the second one gets is what was true when it had the lock, its time included.
    assert isinstance(second, LockedGoal) and second.row_version == 2 and second.db_now > before


def test_an_event_quarantined_while_the_effect_waits(owner_engine: Engine, app_engine: Engine) -> None:
    tenant = seed_tenant(owner_engine)
    goal = add_goal(app_engine, tenant)
    with tenant_transaction(owner_engine, tenant) as c:
        c.execute(text("SELECT 1 FROM goals WHERE id = :g FOR UPDATE"), {"g": goal})
        effect = Later(lambda: ask(app_engine, tenant, goal))
        assert effect.waits()
        c.execute(text("UPDATE outbox_events SET quarantined_at = now(), quarantine_reason = 'rejected' WHERE aggregate_id = :g"), {"g": goal})
    got = effect.result()
    assert isinstance(got, NotAllowed) and got.reason == "held"


def test_a_lock_that_is_not_free_in_time_is_an_error(owner_engine: Engine, app_engine: Engine) -> None:
    """Never "allowed": the exception ends the caller's transaction, and nothing is recorded."""
    tenant = seed_tenant(owner_engine)
    goal = add_goal(app_engine, tenant)
    with tenant_transaction(owner_engine, tenant) as c:
        c.execute(text(SUSPEND))
        with pytest.raises(exc.OperationalError, match="lock timeout"), tenant_transaction(app_engine, tenant) as mine:
            mine.execute(text("SET LOCAL lock_timeout = '200ms'"))
            lock_goal_for_effect(mine, tenant, goal)


def test_the_locks_are_all_that_the_app_role_can_do_to_a_tenant(owner_engine: Engine, app_engine: Engine) -> None:
    tenant = seed_tenant(owner_engine)
    goal = add_goal(app_engine, tenant)
    with pytest.raises(exc.ProgrammingError, match="permission denied"), tenant_transaction(app_engine, tenant) as c:
        assert isinstance(lock_goal_for_effect(c, tenant, goal), LockedGoal)
        c.execute(text(SUSPEND))


# ---- SR-153: the gate in front of the tenant row -------------------------------------------------------------------------


def suspend(owner: Engine, tenant: uuid.UUID) -> None:
    """A suspension as the command does it."""
    with tenant_transaction(owner, tenant) as c:
        hold_tenant_gate(c, tenant)
        c.execute(text(SUSPEND))


def gate(c: Connection, tenant: uuid.UUID) -> list[tuple[str, bool]]:
    """Who has the gate of ``tenant`` or waits for it: (mode, granted), as PostgreSQL shows it."""
    sql = """SELECT mode, granted FROM pg_locks WHERE locktype = 'advisory' AND objsubid = 2 AND classid = CAST(:c AS oid)
                AND objid = CAST(:k AS oid) AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
              ORDER BY granted DESC, mode"""
    return [(m, g) for m, g in c.execute(text(sql), {"c": TENANT.lock_class, "k": lock_key(tenant) % 2**32})]


def test_the_order_of_the_statements(owner_engine: Engine, app_engine: Engine) -> None:
    """Goal, gate, tenant row, and then what is read under all of them. The gate after the row could deadlock."""
    tenant = seed_tenant(owner_engine)
    goal = add_goal(app_engine, tenant)
    seen: list[str] = []

    def note(_conn: Any, _cursor: Any, sql: str, *_rest: Any) -> None:
        seen.append(" ".join(sql.split()))

    with tenant_transaction(app_engine, tenant) as c:
        event.listen(app_engine, "before_cursor_execute", note)
        try:
            assert isinstance(lock_goal_for_effect(c, tenant, goal), LockedGoal)
        finally:
            event.remove(app_engine, "before_cursor_execute", note)
        assert gate(c, tenant) == [("ShareLock", True)]
    marks = ("FROM goals", "pg_advisory_xact_lock_shared(", "FROM tenants", "clock_timestamp()")
    assert [[m in sql for m in marks] for sql in seen] == [[n == m for m in range(4)] for n in range(4)], seen
    assert seen[0].endswith("FOR UPDATE") and seen[2].endswith("FOR SHARE")


def test_an_effect_does_not_pass_a_suspension_that_waits(owner_engine: Engine, app_engine: Engine) -> None:
    """The cause of SR-153: with the row lock alone the second effect is let in, and a chain of them keeps the suspension out."""
    tenant = seed_tenant(owner_engine)
    one, two = add_goal(app_engine, tenant), add_goal(app_engine, tenant)
    with tenant_transaction(app_engine, tenant) as c:
        assert isinstance(lock_goal_for_effect(c, tenant, one), LockedGoal)
        suspension = Later(lambda: suspend(owner_engine, tenant))
        assert suspension.waits()
        effect = Later(lambda: ask(app_engine, tenant, two))
        assert effect.waits()
        assert gate(c, tenant) == [("ShareLock", True), ("ExclusiveLock", False), ("ShareLock", False)]
        # The effect that is in may ask again, as run_tool does: it does not wait for the suspension, which waits for it.
        c.execute(text("SET LOCAL lock_timeout = '1s'"))
        assert isinstance(lock_goal_for_effect(c, tenant, one), LockedGoal)
        with c.begin_nested():
            assert isinstance(lock_goal_for_effect(c, tenant, one), LockedGoal)
    assert suspension.result() is None
    got = effect.result()
    assert isinstance(got, NotAllowed) and got.reason == "tenant_not_active"


def test_another_tenant_does_not_wait_at_the_gate(owner_engine: Engine, app_engine: Engine) -> None:
    tenant, other = seed_tenant(owner_engine), seed_tenant(owner_engine)
    goal = add_goal(app_engine, other)
    with tenant_transaction(owner_engine, tenant) as c:
        hold_tenant_gate(c, tenant)
        assert isinstance(Later(lambda: ask(app_engine, other, goal)).result(), LockedGoal)


def test_a_gate_that_is_never_free_stops_the_effect(owner_engine: Engine, app_engine: Engine) -> None:
    tenant = seed_tenant(owner_engine)
    goal = add_goal(app_engine, tenant)
    with tenant_transaction(owner_engine, tenant) as c:
        hold_tenant_gate(c, tenant)
        with pytest.raises(exc.OperationalError, match="lock timeout"), tenant_transaction(app_engine, tenant) as mine:
            mine.execute(text("SET LOCAL lock_timeout = '200ms'"))
            lock_goal_for_effect(mine, tenant, goal)
    assert isinstance(ask(app_engine, tenant, goal), LockedGoal)  # the gate ends with the transaction


def test_both_sides_of_the_gate_meet(owner_engine: Engine, app_engine: Engine) -> None:
    tenant = seed_tenant(owner_engine)
    with tenant_transaction(app_engine, tenant) as c:
        assert share_tenant(c, tenant) == "active"
        assert Later(lambda: _share(app_engine, tenant)).result() == "active"  # two effects are in at the same time
        with pytest.raises(exc.OperationalError, match="lock timeout"), tenant_transaction(owner_engine, tenant) as other:
            other.execute(text("SET LOCAL lock_timeout = '200ms'"))
            hold_tenant_gate(other, tenant)


def _share(app: Engine, tenant: uuid.UUID) -> str:
    with tenant_transaction(app, tenant) as c:
        return share_tenant(c, tenant)


def test_a_tenant_that_the_transaction_cannot_see_is_an_error(owner_engine: Engine, app_engine: Engine) -> None:
    tenant, other = seed_tenant(owner_engine), seed_tenant(owner_engine)
    with pytest.raises(LookupError), tenant_transaction(app_engine, tenant) as c:
        share_tenant(c, other)
