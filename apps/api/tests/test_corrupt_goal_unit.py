"""A corrupt stored goal and a wrong host clock (NEG-19, NEG-21, NEG-22, SR-91; S02_COMMAND_CONTRACT.md §5.3).

The database's constraints make such a goal impossible, and no test may drop them. So the real app
and the real ``GoalStore`` run on a stubbed connection that returns the corrupt row. The stub holds
the database's ``now()``. The API host's clocks (the app's and the store's) are moved by 30 days.
Only the SQL is not exercised here: test_commands_db.py does that.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from api_testkit import TENANT_A, claims
from fastapi.testclient import TestClient

import revenueos_api.store as store_mod
from revenueos_api.app import Runtime, create_app
from revenueos_api.jsonlog import JsonFormatter
from revenueos_persistence import goal_writes

GOAL = uuid.UUID("019b1a00-5eed-7000-8000-000000000001")
DB_NOW = datetime(2026, 12, 25, 10, 0, 0, 123456, tzinfo=UTC)
ALERT = "invalid_previous_state"
CORRUPT = [None, "failed", "cancelled", "Planning", ""]


class _Result:
    def __init__(self, value: Any, rowcount: int = 1) -> None:
        self.value, self.rowcount = value, rowcount

    def one(self) -> Any:
        return self.value

    one_or_none = scalar_one = scalar_one_or_none = one


class StubDatabase:
    """One goal row, no stored key, and every written row by table. A rolled-back write is dropped."""

    def __init__(self, status: str, stored: str | None, age: timedelta) -> None:
        self.goal = SimpleNamespace(status=status, row_version=5, interrupted_status=stored,
                                    status_entered_at=DB_NOW - age, db_now=DB_NOW)
        self.rows: dict[str, list[dict[str, Any]]] = {}

    @contextmanager
    def transaction(self, _engine: Any, tenant_id: uuid.UUID) -> Iterator[Any]:
        assert tenant_id == TENANT_A
        written: list[tuple[str, dict[str, Any]]] = []

        def execute(statement: Any, params: Any = None) -> _Result:
            tables = {store_mod._INSERT_REQUEST_SQL: "goal_requests", goal_writes._UPDATE_GOAL_SQL: "goals",
                      goal_writes._INSERT_LEDGER_SQL: "domain_events", goal_writes._INSERT_OUTBOX_SQL: "outbox_events",
                      store_mod._INSERT_AUDIT_SQL: "audit_log"}
            if statement in tables:
                written.append((tables[statement], params))
                return _Result(uuid.uuid4())
            if statement is store_mod._COMMAND_GOAL_SQL:
                return _Result(self.goal)
            if statement is store_mod._SELECT_REQUEST_SQL:
                return _Result(None)
            if statement is store_mod._DB_NOW_SQL:
                return _Result(DB_NOW)
            assert " tenants " in " ".join(str(statement).split()), statement
            return _Result("active")

        yield SimpleNamespace(execute=execute)
        for table, row in written:  # reached only without an exception: COMMIT
            self.rows.setdefault(table, []).append(row)


@pytest.fixture(params=[timedelta(days=30), timedelta(days=-30)], ids=["host+30d", "host-30d"])
def send(request: Any, monkeypatch: pytest.MonkeyPatch, sign: Any, verifier: Any, caplog: Any) -> Any:
    host_now = DB_NOW + request.param

    def _send(db: StubDatabase, command: str, version: int = 5) -> tuple[Any, list[dict[str, Any]]]:
        monkeypatch.setattr(store_mod, "tenant_transaction", db.transaction)
        store = store_mod.GoalStore(engine=object(), clock=lambda: host_now)  # type: ignore[arg-type]
        app = create_app(Runtime(store=store, verifier=verifier, clock=host_now.timestamp))
        token = sign(claims(int(host_now.timestamp()), roles=["business_owner"]))
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="revenueos_api"):
            response = TestClient(app, raise_server_exceptions=False).post(
                f"/v1/goals/{GOAL}/commands",
                content=json.dumps({"command": command, "expected_row_version": version,
                                    "reason_code": "operator_request"}),
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                         "Idempotency-Key": "unit-key-corrupt-1"},
            )
        lines = [json.loads(JsonFormatter().format(r)) for r in caplog.records if r.name.startswith("revenueos_api")]
        return response, [line for line in lines if line.get("event") == "goal_command_alert"]

    return _send


def database_time_only(db: StubDatabase) -> dict[str, Any]:
    """Every event and audit row carries the database's time. Returns the one audit row."""
    events = db.rows.get("domain_events", [])
    assert events == db.rows.get("outbox_events", [])
    assert [row["occurred_at"] for row in events] == [DB_NOW] * len(events)
    (audit,) = db.rows["audit_log"]
    assert audit["occurred_at"] == DB_NOW
    return audit


@pytest.mark.parametrize("stored", CORRUPT)
@pytest.mark.parametrize("status", ["paused", "paused_budget"])
def test_neg19_neg21_resume_of_a_corrupt_goal_is_refused_with_an_alert(send: Any, status: str, stored: Any) -> None:
    db = StubDatabase(status, stored, timedelta(days=1))
    response, alerts = send(db, "resume")
    assert (response.status_code, response.json()["code"]) == (409, "invalid_transition"), response.text
    audit = database_time_only(db)
    assert (audit["outcome"], audit["refusal_reason"], audit["alert"]) == ("refused", ALERT, ALERT)
    assert [a["alert"] for a in alerts] == [ALERT] and alerts[0]["goal_id"] == str(GOAL)
    assert set(db.rows) == {"audit_log"}  # no change, no event, no key


@pytest.mark.parametrize("age", [timedelta(days=1), timedelta(days=8)], ids=["1d", "8d"])
@pytest.mark.parametrize("stored", CORRUPT)
@pytest.mark.parametrize("status", ["paused", "paused_budget"])
def test_neg19_neg22_cancel_of_a_corrupt_goal_works_with_an_alert(
    send: Any, status: str, stored: Any, age: timedelta
) -> None:
    db = StubDatabase(status, stored, age)
    response, alerts = send(db, "cancel")
    assert response.status_code == 200 and response.json()["status"] == "cancelled", response.text
    audit = database_time_only(db)
    assert (audit["outcome"], audit["alert"], audit["row_version"]) == ("applied", ALERT, 6)
    assert [e["event_type"] for e in db.rows["domain_events"]] == ["goal.cancelled"]
    assert db.rows["goals"][0]["interrupted_status"] is None
    assert [a["alert"] for a in alerts] == [ALERT]


@pytest.mark.parametrize("command", ["pause", "resume", "cancel"])
@pytest.mark.parametrize("status", ["paused", "paused_budget"])
def test_sr91_a_stale_version_on_a_corrupt_goal_still_raises_the_alert(send: Any, status: str, command: str) -> None:
    db = StubDatabase(status, "Planning", timedelta(days=1))
    response, alerts = send(db, command, 4)
    assert (response.status_code, response.json()["code"]) == (409, "version_conflict")
    audit = database_time_only(db)
    assert (audit["refusal_reason"], audit["alert"]) == ("version_conflict", ALERT) and len(alerts) == 1


@pytest.mark.parametrize(("age", "reason"), [
    (timedelta(days=1), "paused_budget_resume_unavailable"),
    (timedelta(days=7), "auto_cancel_due"),
])
def test_neg21_the_seven_days_are_counted_on_database_time(send: Any, age: timedelta, reason: str) -> None:
    """Judged by a host 30 days off, the first case would be due and the second would not."""
    db = StubDatabase("paused_budget", "running", age)
    response, alerts = send(db, "resume")
    assert response.status_code == 409
    audit = database_time_only(db)
    assert (audit["refusal_reason"], audit["alert"]) == (reason, None) and alerts == []


def test_a_pause_event_and_its_audit_record_carry_the_database_time(send: Any) -> None:
    db = StubDatabase("running", None, timedelta(hours=1))
    response, alerts = send(db, "pause")
    assert response.status_code == 200, response.text
    assert database_time_only(db)["alert"] is None and alerts == []
    assert len(db.rows["domain_events"]) == 1 and db.rows["goals"][0]["interrupted_status"] == "running"
