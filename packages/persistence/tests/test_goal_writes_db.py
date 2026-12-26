"""The shared writer of goal state and events (S03_WORKFLOW_DESIGN.md §4.4, ticket S03-T3).

Every row that a test commits is removed at its end: a later downgrade refuses moved goals.
"""

from __future__ import annotations

import inspect
import subprocess
import sys
import threading
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from conftest import INSERT_GOAL, event_row, goal_row, seed_tenant
from sqlalchemy import Engine, exc, text

from revenueos_contracts import OUTBOX_COLUMN_MAP
from revenueos_persistence import new_id, tenant_transaction
from revenueos_persistence.goal_writes import EVENT_COLUMNS, change_status, write_event

EVENTS = ("domain_events", "outbox_events")


class Goals:
    """One tenant with one accepted goal at version 1, seen as the owner."""

    def __init__(self, owner: Engine, app: Engine) -> None:
        self.owner, self.app = owner, app
        self.tenant = seed_tenant(owner)
        self.goal = self.add()

    def add(self) -> uuid.UUID:
        row = goal_row(self.tenant)
        with tenant_transaction(self.app, self.tenant) as c:
            c.execute(INSERT_GOAL, row)
        return uuid.UUID(str(row["id"]))

    def rows(self, table: str = "goals") -> list[dict[str, Any]]:
        with tenant_transaction(self.owner, self.tenant) as c:
            return [dict(r) for r in c.execute(text(f"SELECT * FROM {table} ORDER BY id")).mappings()]

    def event(self, version: int = 2, **columns: Any) -> dict[str, Any]:
        return event_row(self.tenant, self.goal, aggregate_version=version, event_type="goal.paused", **columns)

    def remove(self) -> None:
        with tenant_transaction(self.owner, self.tenant) as c:
            for table in ("outbox_events", "domain_events", "goals"):
                c.execute(text(f"DELETE FROM {table}"))
            c.execute(text("DELETE FROM tenants WHERE id = :t"), {"t": self.tenant})


@pytest.fixture
def one(migrated: None, owner_engine: Engine, app_engine: Engine) -> Iterator[Goals]:
    goals = Goals(owner_engine, app_engine)
    yield goals
    goals.remove()


@pytest.fixture
def other(migrated: None, owner_engine: Engine, app_engine: Engine) -> Iterator[Goals]:
    goals = Goals(owner_engine, app_engine)
    yield goals
    goals.remove()


# -- refused: nothing changes ------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("from_status", "version"),
    [("accepted", 0), ("accepted", 2), ("planning", 1), ("paused", 1), ("paused", 2)],
)
def test_a_wrong_status_or_version_changes_nothing(one: Goals, from_status: str, version: int) -> None:
    before = one.rows()
    with tenant_transaction(one.app, one.tenant) as c:
        assert change_status(c, one.tenant, one.goal, from_status, "cancelled", version, None) is False
    assert one.rows() == before


def test_a_goal_of_another_tenant_or_none_changes_nothing(one: Goals, other: Goals) -> None:
    before = one.rows(), other.rows()
    pairs = (one.tenant, other.goal), (other.tenant, other.goal), (other.tenant, one.goal), (one.tenant, new_id())
    for tenant, goal in pairs:
        with tenant_transaction(one.app, one.tenant) as c:
            assert change_status(c, tenant, goal, "accepted", "cancelled", 1, None) is False
    with one.app.begin() as c:  # no tenant context at all
        assert change_status(c, one.tenant, one.goal, "accepted", "cancelled", 1, None) is False
    assert (one.rows(), other.rows()) == before


def test_of_two_changes_at_once_the_second_gets_false(one: Goals) -> None:
    """The second waits for the first, sees its commit and gives up. It does not try again."""
    answers: list[bool] = []

    def second() -> None:
        with tenant_transaction(one.app, one.tenant) as c:
            answers.append(change_status(c, one.tenant, one.goal, "accepted", "cancelled", 1, None))

    thread = threading.Thread(target=second)
    with tenant_transaction(one.app, one.tenant) as c:
        assert change_status(c, one.tenant, one.goal, "accepted", "paused", 1, "accepted") is True
        thread.start()
        thread.join(0.5)
        assert thread.is_alive() and answers == []
    thread.join(20)
    assert answers == [False]
    (goal,) = one.rows()
    assert (goal["status"], goal["row_version"]) == ("paused", 2)


@pytest.mark.parametrize("wrong", ["missing", "extra", "relay column"])
def test_an_event_row_with_other_columns_is_refused_before_any_write(one: Goals, wrong: str) -> None:
    row = one.event(actor_id="SECRET-MARKER")
    if wrong == "missing":
        del row["causation_id"]
    else:
        row["published_at" if wrong == "relay column" else "note"] = "SECRET-MARKER"
    with tenant_transaction(one.app, one.tenant) as c, pytest.raises(ValueError, match="columns") as info:
        write_event(c, row)
    assert "SECRET-MARKER" not in str(info.value)
    assert [one.rows(t) for t in EVENTS] == [[], []]


def test_an_event_of_another_tenant_or_without_context_is_refused(one: Goals, other: Goals) -> None:
    with pytest.raises(exc.DBAPIError, match="row-level security"), tenant_transaction(one.app, other.tenant) as c:
        write_event(c, one.event())
    with pytest.raises(exc.DBAPIError, match="row-level security"), one.app.begin() as c:
        write_event(c, one.event())
    assert [g.rows(t) for g in (one, other) for t in EVENTS] == [[]] * 4


def test_if_the_event_cannot_be_written_the_goal_does_not_change(one: Goals) -> None:
    with tenant_transaction(one.app, one.tenant) as c:
        write_event(c, one.event(2))
    before = one.rows(), [one.rows(t) for t in EVENTS]
    with pytest.raises(exc.IntegrityError), tenant_transaction(one.app, one.tenant) as c:
        assert change_status(c, one.tenant, one.goal, "accepted", "paused", 1, "accepted")
        write_event(c, one.event(2))  # that version of the goal already has an event
    assert (one.rows(), [one.rows(t) for t in EVENTS]) == before


# -- applied -------------------------------------------------------------------------------------------
def test_a_change_touches_five_columns_of_one_goal(one: Goals) -> None:
    untouched = one.add()
    before = {r["id"]: r for r in one.rows()}
    with tenant_transaction(one.app, one.tenant) as c:
        now = c.execute(text("SELECT now()")).scalar_one()
        assert change_status(c, one.tenant, one.goal, "accepted", "paused", 1, "accepted") is True
    after = {r["id"]: r for r in one.rows()}
    assert after[untouched] == before[untouched]
    changed = {k: v for k, v in after[one.goal].items() if v != before[one.goal][k]}
    assert changed == {"status": "paused", "row_version": 2, "interrupted_status": "accepted",
                       "status_entered_at": now, "updated_at": now}  # fmt: skip
    with tenant_transaction(one.app, one.tenant) as c:  # D-55: and back, which clears the stored status
        assert change_status(c, one.tenant, one.goal, "paused", "accepted", 2, None) is True
    goal = next(r for r in one.rows() if r["id"] == one.goal)
    assert (goal["status"], goal["row_version"], goal["interrupted_status"]) == ("accepted", 3, None)


def test_an_event_is_written_to_ledger_and_outbox_alike(one: Goals) -> None:
    row = one.event(causation_id=new_id(), trace_id="req-1")
    with tenant_transaction(one.app, one.tenant) as c:
        write_event(c, row)
    (ledger,), (outbox,) = (one.rows(t) for t in EVENTS)
    assert {k: ledger[k] for k in EVENT_COLUMNS} == {k: outbox[k] for k in EVENT_COLUMNS}
    assert {k: ledger[k] for k in EVENT_COLUMNS if k != "payload"} == {k: v for k, v in row.items() if k != "payload"}
    assert ledger["payload"] == {"goal_type": "research_accounts"}


# -- the interface ---------------------------------------------------------------------------------------
def test_interface_and_columns() -> None:
    names = ["conn", "tenant_id", "goal_id", "from_status", "to_status", "row_version", "interrupted_status"]
    assert list(inspect.signature(change_status).parameters) == names
    assert list(inspect.signature(write_event).parameters) == ["conn", "row"]
    assert len(EVENT_COLUMNS) == len(set(EVENT_COLUMNS)) and set(EVENT_COLUMNS) == set(OUTBOX_COLUMN_MAP.values())


def test_it_does_not_import_the_contracts_package() -> None:
    code = "import sys, revenueos_persistence.goal_writes; sys.exit('revenueos_contracts' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], timeout=60, check=False).returncode == 0
