"""S02-T4 integration tests: goal commands against PostgreSQL with the real roles.

Case numbers are those of docs/architecture/S02_COMMAND_CONTRACT.md §10. "Unchanged" compares every
goal, event, delivery and key row of the tenant. A goal that was paused while accepted resumes to
``accepted`` (S03-ratified D-55); every other resume needs a fixture goal here.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from pg_testkit import APP_ENV, OWNER_ENV, Api, command, err, goal_body, key, same, together
from sqlalchemy import text

from revenueos_api import profile_safety
from revenueos_api.bootstrap import build_runtime
from revenueos_api.profile_safety import ProfileSafetyError, assert_db_role_check
from revenueos_contracts import AUDIT_RECORD_MAX_BYTES, COMMAND_REASON_CODES, CommandReasonCode, GoalCommand
from revenueos_persistence import create_app_engine, tenant_transaction

ROUNDS = 25  # of each concurrency case
COMMANDS = ("pause", "resume", "cancel")
HUMAN = ("business_owner", "enterprise_supervisor", "security_compliance", "platform_sre")
E1 = command("pause", 1)


@pytest.fixture
def tenant(api: Api) -> uuid.UUID:
    return api.db.tenant()


@pytest.fixture
def own(api: Api, tenant: uuid.UUID) -> str:
    return api.token(tenant)


def refused(api: Api, tenant: uuid.UUID, reason: str, count: int = 1) -> dict[str, Any]:
    """Exactly ``count`` audit records, the last one refused for ``reason``."""
    rows = api.db.audits(tenant)
    assert len(rows) == count, rows
    row = rows[-1]
    assert (row["outcome"], row["refusal_reason"], row["event_id"], row["to_status"]) == ("refused", reason, None, None)
    return row


# -- applied, no change, replay ------------------------------------------------------------------------
def test_applied_pause_writes_goal_event_twice_key_and_audit(api: Api, tenant: uuid.UUID, own: str) -> None:
    g, k = api.create(own), key()
    r = api.send(own, g, E1, k)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body == {"goal_id": str(g), "command": "pause", "status": "paused", "row_version": 2,
                    "event_id": body["event_id"]}
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    rid = r.headers["x-request-id"]

    goal = api.db.goal(tenant, g)
    assert (goal["status"], goal["row_version"], goal["interrupted_status"]) == ("paused", 2, "accepted")
    assert goal["status_entered_at"] == goal["updated_at"]

    ledger, outbox = api.db.events(tenant), api.db.events(tenant, "outbox_events")
    assert ledger == outbox and [e["aggregate_version"] for e in ledger] == [1, 2]  # D-30, N-24
    event = ledger[1]
    assert str(event["id"]) == body["event_id"] and event["event_type"] == "goal.paused"
    assert event["payload"] == {"goal_id": str(g), "from_status": "accepted", "to_status": "paused",
                                "reason_code": "operator_request"}
    assert (event["actor_type"], event["actor_id"], event["trace_id"]) == ("human", "it-principal-1", rid)
    assert event["causation_id"] is None

    (audit,) = api.db.audits(tenant)
    assert (audit["outcome"], audit["command"], audit["from_status"], audit["to_status"], audit["row_version"]) == (
        "applied", "pause", "accepted", "paused", 2)
    assert audit["event_id"] == event["id"] and audit["correlation_id"] == event["correlation_id"]
    assert audit["request_id"] == rid and audit["actor_roles"] == ["business_owner"]
    assert (audit["expected_row_version"], audit["reason_code"]) == (1, "operator_request")
    # One database now() for the change, the event and the audit record (§5.3).
    assert audit["occurred_at"] == event["occurred_at"] == goal["updated_at"]

    stored = next(row for row in api.db.keys(tenant) if row["idempotency_key"] == k)
    assert stored["response_status"] == 200 and stored["response_summary"] == body
    log = api.logs.of_request(rid)
    assert log["route"] == "/v1/goals/{goal_id}/commands" and log["outcome"] == "applied"


def test_no_change_is_a_quiet_success_with_one_audit_record(api: Api, tenant: uuid.UUID, own: str) -> None:
    g = api.create(own)
    api.send(own, g, E1)
    before = api.db.goal(tenant, g)
    r = api.send(own, g, command("pause", 2))
    assert r.status_code == 200 and r.json() == {"goal_id": str(g), "command": "pause", "status": "paused",
                                                 "row_version": 2, "event_id": None}
    assert api.db.goal(tenant, g) == before and len(api.db.events(tenant)) == 2
    audits = api.db.audits(tenant)
    assert [a["outcome"] for a in audits] == ["applied", "no_change"]
    assert audits[1]["event_id"] is None and audits[1]["from_status"] == audits[1]["to_status"] == "paused"
    assert api.logs.of_request(r.headers["x-request-id"])["outcome"] == "no_change"


def test_neg08_neg09_replay_returns_the_stored_answer(api: Api, tenant: uuid.UUID, own: str) -> None:
    g, k = api.create(own), key()
    first, again = api.send(own, g, E1, k), api.send(own, g, E1, k)
    assert first.status_code == again.status_code == 200 and first.content == again.content
    assert len(api.db.events(tenant)) == 2 and len(api.db.audits(tenant)) == 1
    assert api.send(own, g, command("cancel", 2)).status_code == 200
    late = api.send(own, g, E1, k)
    assert late.status_code == 200 and late.content == first.content
    assert api.db.goal(tenant, g)["status"] == "cancelled" and len(api.db.audits(tenant)) == 2


def test_neg10_neg11_key_reuse_is_one_identical_409(api: Api, tenant: uuid.UUID, own: str) -> None:
    g1, g2, k = api.create(own, "one"), api.create(own, "two"), key()
    assert api.send(own, g1, E1, k).status_code == 200
    before = api.db.everything(tenant)
    answers = [
        api.send(own, g2, E1, k),
        api.send(own, g1, command("cancel", 1), k),
        api.send(api.token(tenant, sub="it-principal-2"), g1, E1, k),
    ]
    for r in answers:
        err(r, 409, "idempotency_key_conflict")
    same(*answers)
    assert api.db.everything(tenant) == before
    row = refused(api, tenant, "idempotency_key_conflict", 4)
    assert row["expected_row_version"] is None and row["reason_code"] is None and row["command"] == "pause"


def test_neg12_a_refusal_does_not_reserve_the_key(api: Api, tenant: uuid.UUID, own: str) -> None:
    g, k = api.create(own), key()
    err(api.send(own, g, command("pause", 7), k), 409, "version_conflict")
    assert k not in {row["idempotency_key"] for row in api.db.keys(tenant)}
    assert api.send(own, g, E1, k).status_code == 200


def test_neg13_one_key_space_for_both_routes(api: Api, tenant: uuid.UUID, own: str) -> None:
    g, k_command, k_goal = api.create(own), key(), key()
    assert api.send(own, g, E1, k_command).status_code == 200
    second = api.create(own, "other", k_goal)
    before, audits = api.db.everything(tenant), len(api.db.audits(tenant))
    to_goals = api.post("/v1/goals", own, goal_body(), k_command)
    err(to_goals, 409, "idempotency_key_conflict")
    assert len(api.db.audits(tenant)) == audits  # not a command: no audit record
    to_commands = api.send(own, second, E1, k_goal)
    err(to_commands, 409, "idempotency_key_conflict")
    same(to_goals, to_commands)
    refused(api, tenant, "idempotency_key_conflict", audits + 1)
    assert api.db.everything(tenant) == before


def test_neg55_the_same_key_value_in_two_tenants(api: Api, tenant: uuid.UUID, own: str) -> None:
    own_b, k = api.token(api.db.tenant()), key()
    g1, g2 = api.create(own), api.create(own_b)
    a, b = api.send(own, g1, E1, k), api.send(own_b, g2, E1, k)
    assert a.status_code == b.status_code == 200 and a.json()["event_id"] != b.json()["event_id"]


def test_neg56_an_upper_case_path_id_is_the_same_request(api: Api, tenant: uuid.UUID, own: str) -> None:
    g, k = api.create(own), key()
    first = api.send(own, g, E1, k)
    upper = api.send(own, str(g).upper(), E1, k)
    assert upper.status_code == 200 and upper.content == first.content and len(api.db.events(tenant)) == 2


# -- request validation ----------------------------------------------------------------------------------
BAD_BODIES = [
    *({k: v for k, v in E1.items() if k != missing} for missing in E1),  # NEG-01
    *({**E1, "command": v} for v in ("Pause", "stop", 1, None)),
    *({**E1, "expected_row_version": v} for v in (0, -1, "1", True, 2147483648)),  # NEG-03
    {**E1, "reason_code": "MARKER because the customer called us"},  # NEG-05
    *(  # NEG-05: every reason with every command it is not allowed for
        command(c.value, 1, reason.value)
        for c in GoalCommand
        for reason in CommandReasonCode
        if reason not in COMMAND_REASON_CODES[c]
    ),
]


def test_neg01_neg03_neg05_invalid_bodies(api: Api, tenant: uuid.UUID, own: str) -> None:
    g = api.create(own)
    before = api.db.everything(tenant)
    for n, body in enumerate(BAD_BODIES, 1):
        r = api.send(own, g, body)
        err(r, 422, "validation_failed")
        assert "MARKER" not in r.text
        row = refused(api, tenant, "validation_failed", n)
        assert row["goal_id"] == g and row["expected_row_version"] is None and row["reason_code"] is None
        assert row["command"] == (body.get("command") if body.get("command") in COMMANDS else None)
        assert "MARKER" not in str(row)
    assert api.db.everything(tenant) == before


@pytest.mark.parametrize("field", ["tenant_id", "status", "actor_type", "previous_state", "note"])
def test_neg02_unknown_fields_are_refused_and_not_repeated(api: Api, tenant: uuid.UUID, own: str, field: str) -> None:
    g = api.create(own)
    r = api.send(own, g, {**E1, field: "MARKER-VALUE"})
    data = err(r, 422, "validation_failed")
    assert data["details"]["errors"][0]["loc"] == ["body", "*"]
    row = refused(api, tenant, "validation_failed")
    log = json.dumps(api.logs.of_request(r.headers["x-request-id"]))
    assert f'"{field}"' not in r.text and "MARKER" not in r.text + str(row) + log


@pytest.mark.parametrize("number", ["1.0", "1e0", "-0"])
def test_neg04_number_forms_fail_at_parsing(api: Api, tenant: uuid.UUID, own: str, number: str) -> None:
    g = api.create(own)
    raw = f'{{"command":"pause","expected_row_version":{number},"reason_code":"operator_request"}}'.encode()
    err(api.send(own, g, None, raw=raw), 422, "validation_failed")
    assert refused(api, tenant, "body_invalid")["command"] is None


def test_neg06_idempotency_key(api: Api, tenant: uuid.UUID, own: str) -> None:
    g = api.create(own)
    path, base = f"/v1/goals/{g}/commands", [("Content-Type", "application/json"), ("Authorization", f"Bearer {own}")]
    variants = [[], [("Idempotency-Key", key()), ("Idempotency-Key", key())], [("Idempotency-Key", "short-1")],
                [("Idempotency-Key", "with a space")]]
    for n, extra in enumerate(variants, 1):
        r = api.post(path, own, E1, headers=base + extra)
        assert err(r, 422, "validation_failed")["details"]["errors"][0]["loc"] == ["header", "idempotency_key"]
        assert refused(api, tenant, "idempotency_key_invalid", n)["command"] == "pause"


def test_neg07_path_id_that_is_not_a_uuid(api: Api, tenant: uuid.UUID, own: str) -> None:
    g, used = api.create(own), key()
    assert api.send(own, g, E1, used).status_code == 200
    r = api.send(own, "not-a-uuid", {"command": "pause"})
    locs = [e["loc"] for e in err(r, 422, "validation_failed")["details"]["errors"]]
    assert locs == [["path", "goal_id"], ["body", "expected_row_version"], ["body", "reason_code"]]  # all listed
    assert refused(api, tenant, "validation_failed", 2)["goal_id"] is None
    err(api.send(own, "not-a-uuid", E1, used), 409, "idempotency_key_conflict")
    assert refused(api, tenant, "idempotency_key_conflict", 3)["goal_id"] is None


def test_neg51_two_command_members_never_reach_step_6a(api: Api, tenant: uuid.UUID, own: str) -> None:
    g = api.create(own)
    raw = b'{"command":"pause","command":"resume","expected_row_version":1,"reason_code":"operator_request"}'
    err(api.send(api.token(tenant, "enterprise_supervisor"), g, None, raw=raw), 422, "validation_failed")
    refused(api, tenant, "body_invalid")


def test_neg58_audit_record_size_does_not_grow_with_the_request(api: Api, tenant: uuid.UUID, own: str) -> None:
    g, big = api.create(own), "x" * 60_000
    sizes = []
    for n, body in enumerate(({**E1, big: 1}, {**E1, "reason_code": big}, {**E1, "command": big}), 1):
        err(api.send(own, g, body), 422, "validation_failed")
        sizes.append(len(json.dumps(refused(api, tenant, "validation_failed", n), default=str)))
    assert max(sizes) <= AUDIT_RECORD_MAX_BYTES


# -- the state table -------------------------------------------------------------------------------------
# status -> (interrupted_status, then for pause / resume / cancel: new status, "same", or refusal reason)
TABLE: dict[str, tuple[str | None, str, str, str]] = {
    "accepted": (None, "paused", "goal_not_paused", "cancelled"),
    "planning": (None, "paused", "goal_not_paused", "cancelled"),
    "running": (None, "paused", "goal_not_paused", "cancelled"),
    "awaiting_approval": (None, "paused", "goal_not_paused", "cancelled"),
    "paused": ("running", "same", "running", "cancelled"),
    "paused_budget": ("running", "paused_budget_pause_refused", "budget_not_available", "cancelled"),
    "blocked": ("running", "paused", "goal_not_paused", "cancelled"),
    "completed": (None, "goal_closed", "goal_closed", "goal_closed"),
    "failed": (None, "goal_closed", "goal_closed", "goal_closed"),
    "cancelled": (None, "goal_closed", "goal_closed", "same"),
}


@pytest.mark.parametrize("name", COMMANDS)
@pytest.mark.parametrize("status", TABLE)
def test_neg15_neg16_neg36_every_cell(api: Api, tenant: uuid.UUID, own: str, status: str, name: str) -> None:
    interrupted, *cells = TABLE[status]
    expected = cells[COMMANDS.index(name)]
    g = api.db.fixture_goal(tenant, status, interrupted=interrupted)
    before = api.db.everything(tenant)
    for n, stale in enumerate((4, 6), 1):  # the version comes first, in every cell
        err(api.send(own, g, command(name, stale)), 409, "version_conflict")
        row = refused(api, tenant, "version_conflict", n)
        assert (row["from_status"], row["row_version"], row["expected_row_version"]) == (status, 5, stale)
    assert api.db.everything(tenant) == before

    r = api.send(own, g, command(name, 5))
    goal = api.db.goal(tenant, g)
    if expected == "same":
        assert r.status_code == 200 and r.json()["event_id"] is None and r.json()["row_version"] == 5
        assert (goal["status"], goal["row_version"], goal["interrupted_status"]) == (status, 5, interrupted)
        assert api.db.events(tenant) == [] and api.db.audits(tenant)[-1]["outcome"] == "no_change"
    elif expected in TABLE:
        assert r.status_code == 200 and r.json()["status"] == expected and r.json()["row_version"] == 6
        kept = status if expected == "paused" else None  # set by pause, cleared by every other exit
        assert (goal["status"], goal["row_version"], goal["interrupted_status"]) == (expected, 6, kept)
        (event,) = api.db.events(tenant)
        assert event["aggregate_version"] == 6 and event["payload"]["from_status"] == status
        assert api.db.audits(tenant)[-1]["outcome"] == "applied"
    else:
        data = err(r, 409, "invalid_transition")
        assert data["message"] == "The goal cannot make this change from its current state." and expected not in r.text
        assert api.db.everything(tenant) == before
        row = refused(api, tenant, expected, 3)
        assert (row["from_status"], row["row_version"], row["alert"]) == (status, 5, None)


def test_d55_paused_while_accepted_resumes_to_accepted(api: Api, tenant: uuid.UUID, own: str) -> None:
    """D-55 replaces NEG-17. The new status comes from the row: a request that names one is refused."""
    g = api.create(own)
    api.send(own, g, E1)
    before = api.db.everything(tenant)
    for name in ("status", "to_status", "interrupted_status"):
        err(api.send(own, g, {**command("resume", 2), name: "planning"}), 422, "validation_failed")
    assert api.db.everything(tenant) == before

    r = api.send(own, g, command("resume", 2))
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["row_version"]) == ("accepted", 3)
    goal = api.db.goal(tenant, g)
    assert (goal["status"], goal["row_version"], goal["interrupted_status"]) == ("accepted", 3, None)
    event = api.db.events(tenant)[-1]
    assert (event["event_type"], event["aggregate_version"]) == ("goal.resumed", 3)
    assert event["payload"] == {"goal_id": str(g), "from_status": "paused", "to_status": "accepted",
                                "reason_code": "operator_request"}
    row = api.db.audits(tenant)[-1]
    assert (row["outcome"], row["from_status"], row["to_status"]) == ("applied", "paused", "accepted")
    page = api.events(own, g).json()["events"]
    assert page[-1]["data"] == {"from_status": "paused", "to_status": "accepted", "reason_code": "operator_request"}
    # The goal is as good as new: it can be paused, resumed and cancelled again.
    for n, (name, status) in enumerate((("pause", "paused"), ("resume", "accepted"), ("cancel", "cancelled")), 3):
        assert api.send(own, g, command(name, n)).json()["status"] == status


@pytest.mark.parametrize("interrupted", ["awaiting_approval", "blocked"])
def test_neg18_not_resumable(api: Api, tenant: uuid.UUID, own: str, interrupted: str) -> None:
    g = api.db.fixture_goal(tenant, "paused", interrupted=interrupted)
    err(api.send(own, g, command("resume", 5)), 409, "invalid_transition")
    refused(api, tenant, "interrupted_status_not_resumable")
    assert api.send(own, g, command("cancel", 5)).status_code == 200


@pytest.mark.parametrize("interrupted", ["planning", "running"])
def test_neg20_a_second_pause_keeps_the_stored_status(api: Api, tenant: uuid.UUID, own: str, interrupted: str) -> None:
    g = api.db.fixture_goal(tenant, "paused", interrupted=interrupted)
    assert api.send(own, g, command("pause", 5)).json()["event_id"] is None
    r = api.send(own, g, command("resume", 5, "review_completed"))
    assert r.status_code == 200 and r.json()["status"] == interrupted
    assert api.db.goal(tenant, g)["interrupted_status"] is None
    assert api.db.events(tenant)[0]["event_type"] == "goal.resumed"


def test_neg21_neg22_paused_budget_uses_database_time(api: Api, tenant: uuid.UUID, own: str) -> None:
    fresh, due, late = (
        api.db.fixture_goal(tenant, "paused_budget", interrupted="planning", entered=age)
        for age in ("1 day", "7 days", "8 days")
    )
    err(api.send(own, fresh, command("resume", 5)), 409, "invalid_transition")
    refused(api, tenant, "budget_not_available", 1)  # its own limit is 1 paisa
    err(api.send(own, due, command("resume", 5)), 409, "invalid_transition")
    refused(api, tenant, "auto_cancel_due", 2)
    for g in (fresh, late):
        assert api.send(own, g, command("cancel", 5)).json()["status"] == "cancelled"


# -- concurrency -------------------------------------------------------------------------------------------
def test_neg14_twenty_identical_requests(api: Api, tenant: uuid.UUID, own: str) -> None:
    for n in range(1, ROUNDS + 1):
        g, k = api.create(own), key()
        answers = together([lambda g=g, k=k: api.send(own, g, E1, k)] * 20)
        assert {r.status_code for r in answers} == {200}, [r.text for r in answers if r.status_code != 200]
        assert len({r.content for r in answers}) == 1
        assert len(api.db.events(tenant)) == 2 * n and len(api.db.audits(tenant)) == n


def test_neg23_twenty_pauses_with_one_version(api: Api, tenant: uuid.UUID, own: str) -> None:
    for n in range(1, ROUNDS + 1):
        g = api.create(own)
        answers = together([lambda g=g: api.send(own, g, E1)] * 20)
        codes = sorted(r.status_code for r in answers)
        assert codes == [200] + [409] * 19, codes
        assert {r.json()["code"] for r in answers if r.status_code == 409} == {"version_conflict"}
        assert api.db.goal(tenant, g)["row_version"] == 2
        assert len(api.db.events(tenant)) == 2 * n and len(api.db.audits(tenant)) == 20 * n
    # A lost race records the version that won, not the one the loser first read.
    assert {(a["expected_row_version"], a["row_version"], a["from_status"])
            for a in api.db.audits(tenant) if a["outcome"] == "refused"} == {(1, 2, "paused")}


def test_neg24_pause_against_cancel(api: Api, tenant: uuid.UUID, own: str) -> None:
    for n in range(1, 4 * ROUNDS + 1):
        g = api.create(own)
        names = ("pause", "cancel") if n % 2 else ("cancel", "pause")
        answers = together([lambda g=g, c=c: api.send(own, g, command(c, 1)) for c in names])
        assert sorted(r.status_code for r in answers) == [200, 409], [r.text for r in answers]
        won = next(r for r in answers if r.status_code == 200).json()
        assert next(r for r in answers if r.status_code == 409).json()["code"] == "version_conflict"
        goal = api.db.goal(tenant, g)
        assert (goal["status"], goal["row_version"]) == (won["status"], 2)
        assert len(api.db.events(tenant)) == 2 * n


def test_same_key_with_two_bodies_at_once(api: Api, tenant: uuid.UUID, own: str) -> None:
    for _ in range(ROUNDS):
        g, k = api.create(own), key()
        answers = together([lambda g=g, k=k, c=c: api.send(own, g, command(c, 1), k) for c in ("pause", "cancel")])
        assert sorted(r.status_code for r in answers) == [200, 409], [r.text for r in answers]
        loser = next(r for r in answers if r.status_code == 409)
        assert loser.json()["code"] == "idempotency_key_conflict"  # never version_conflict: the key comes first
        assert api.db.goal(tenant, g)["row_version"] == 2


def test_same_key_on_both_routes_at_once(api: Api, tenant: uuid.UUID, own: str) -> None:
    for _ in range(ROUNDS):
        g, k, body = api.create(own), key(), goal_body()
        a, b = together([lambda g=g, k=k: api.send(own, g, E1, k),
                         lambda k=k, body=body: api.post("/v1/goals", own, body, k)])
        assert (a.status_code, b.status_code) in {(200, 409), (409, 202)}, (a.text, b.text)
        assert (a if a.status_code == 409 else b).json()["code"] == "idempotency_key_conflict"


def test_neg42_mixed_run_leaves_no_gap_and_equal_event_rows(api: Api, tenant: uuid.UUID, own: str) -> None:
    """NEG-42, N-24, N-25: many goals, many writers, then every event row against every goal row."""
    goals = [api.create(own) for _ in range(15)]

    def worker(seed: int) -> None:
        for step in range(12):
            g = goals[(seed * 7 + step * 3) % len(goals)]
            version = api.goal(own, g).json()["row_version"]
            r = api.send(own, g, command("cancel" if (seed + step) % 5 == 0 else "pause", version))
            assert r.status_code in (200, 409), r.text

    together([lambda s=s: worker(s) for s in range(8)])
    ledger = api.db.events(tenant)
    assert ledger == api.db.events(tenant, "outbox_events")
    for g in goals:
        versions = [e["aggregate_version"] for e in ledger if e["aggregate_id"] == g]
        assert versions == list(range(1, api.db.goal(tenant, g)["row_version"] + 1))
        assert [e["aggregate_version"] for e in api.events(own, g).json()["events"]] == versions
    applied = [a["event_id"] for a in api.db.audits(tenant) if a["outcome"] == "applied"]
    assert applied and sorted(applied) == sorted(e["id"] for e in ledger if e["event_type"] != "goal.created")


# -- who and where -------------------------------------------------------------------------------------------
MAY = {
    "business_owner": {"pause", "cancel", "resume"},
    "enterprise_supervisor": {"pause", "cancel"},
    "security_compliance": {"pause", "cancel"},
}


@pytest.mark.parametrize("name", COMMANDS)
@pytest.mark.parametrize("role", [*HUMAN, "agent", "external_customer", "superadmin", ""])
def test_neg25_role_table_on_a_known_and_an_unknown_goal(api: Api, tenant: uuid.UUID, role: str, name: str) -> None:
    g = api.db.fixture_goal(tenant, "paused", interrupted="running")
    tok = api.token_with(tenant, [role] if role else [])
    unknown, known = api.send(tok, uuid.uuid4(), command(name, 5)), api.send(tok, g, command(name, 5))
    if name in MAY.get(role, set()):
        err(unknown, 404, "not_found")
        assert known.status_code == 200, known.text
        return
    err(known, 403, "forbidden")
    same(known, unknown)
    reason = {"enterprise_supervisor": "step_up_unavailable", "security_compliance": "command_not_permitted",
              "agent": "agent_not_permitted"}.get(role, "capability_missing")
    row = refused(api, tenant, reason, 2)
    assert row["actor_type"] == ("agent" if role == "agent" else "human")
    assert row["actor_roles"] == ([role] if role in (*HUMAN, "agent") else [])
    assert row["command"] == ("resume" if role in MAY else None)  # step 4 has not read the body


def test_neg26_several_roles(api: Api, tenant: uuid.UUID, own: str) -> None:
    g = api.create(own)
    both = api.token(tenant, "business_owner", "enterprise_supervisor")
    err(api.send(both, g, command("resume", 1)), 403, "forbidden")
    refused(api, tenant, "step_up_unavailable", 1)
    err(api.send(api.token(tenant, "agent", "superadmin"), g, E1), 403, "forbidden")
    refused(api, tenant, "agent_not_permitted", 2)
    assert api.send(api.token(tenant, "business_owner", "superadmin"), g, E1).status_code == 200
    assert api.db.audits(tenant)[-1]["actor_roles"] == ["business_owner"]


def test_neg27_another_tenants_goal_is_an_unknown_goal(api: Api, tenant: uuid.UUID, own: str) -> None:
    g, other = api.create(own), api.db.tenant()
    own_b, before = api.token(other), api.db.everything(tenant)
    foreign, unknown = api.send(own_b, g, E1), api.send(own_b, uuid.uuid4(), E1)
    err(foreign, 404, "not_found")
    same(foreign, unknown, api.goal(own_b, g))
    assert api.db.everything(tenant) == before and api.db.audits(tenant) == []
    rows = api.db.audits(other)
    assert [r["refusal_reason"] for r in rows] == ["goal_not_found"] * 2 and rows[0]["from_status"] is None


def test_neg28_a_suspended_tenant_gets_no_stored_answer(api: Api, tenant: uuid.UUID, own: str) -> None:
    g, k = api.create(own), key()
    assert api.send(own, g, E1, k).status_code == 200
    api.db.set_status(tenant, "suspended")
    err(api.send(own, g, E1, k), 403, "forbidden")
    refused(api, tenant, "tenant_not_active", 2)  # an audit write for a suspended tenant succeeds
    err(api.events(own, g), 403, "forbidden")


def test_neg29_no_stored_resume_answer_without_the_right(api: Api, tenant: uuid.UUID, own: str) -> None:
    g, k = api.db.fixture_goal(tenant, "paused", interrupted="running"), key()
    assert api.send(own, g, command("resume", 5), k).status_code == 200
    err(api.send(api.token(tenant, "enterprise_supervisor"), g, command("resume", 5), k), 403, "forbidden")


def test_neg30_neg57_what_is_refused_before_step_4_is_not_audited(api: Api, tenant: uuid.UUID, own: str) -> None:
    g, ghost = api.create(own), uuid.uuid4()
    answers = [api.send(None, g, E1), api.send(own[:-8] + "AAAAAAAA", g, E1), api.send(api.token(ghost), g, E1)]
    for r in answers:
        err(r, 401, "unauthenticated")
    same(*answers)
    err(api.send(own, g, None, raw=b"x" * 65_537), 413, "payload_too_large")
    plain = [("Content-Type", "text/plain"), ("Authorization", f"Bearer {own}"), ("Idempotency-Key", key())]
    err(api.post(f"/v1/goals/{g}/commands", own, E1, headers=plain), 415, "unsupported_media_type")
    assert api.db.audits(tenant) == [] and api.db.audits(ghost) == []


def test_neg52_supervisor_resume_says_nothing_about_the_goal(api: Api, tenant: uuid.UUID, own: str) -> None:
    other = api.db.tenant()
    goals = [api.db.fixture_goal(tenant, "running"), uuid.uuid4(), api.create(api.token(other))]
    sup = api.token(tenant, "enterprise_supervisor")
    answers = [api.send(sup, g, command("resume", 5)) for g in goals]
    for r in answers:
        err(r, 403, "forbidden")
    same(*answers)
    refused(api, tenant, "step_up_unavailable", 3)
    assert api.db.audits(other) == []


# -- order (NEG-31 to NEG-35) -----------------------------------------------------------------------------------
def test_neg31_to_neg35_order(api: Api, tenant: uuid.UUID, own: str) -> None:
    g, used, sup = api.create(own), key(), api.token(tenant, "enterprise_supervisor")
    assert api.send(own, g, E1, used).status_code == 200
    raw = b'{"command":"resume","expected_row_version":1.0,"reason_code":"operator_request"}'
    err(api.send(sup, g, None, raw=raw), 422, "validation_failed")  # 31
    err(api.send(sup, g, command("resume", 2), used), 403, "forbidden")  # 32
    err(api.send(sup, g, {"command": "resume"}), 403, "forbidden")  # 33
    err(api.send(own, g, {**E1, "note": "x"}, used), 409, "idempotency_key_conflict")  # 34
    err(api.send(own, uuid.uuid4(), {**E1, "reason_code": "x"}), 422, "validation_failed")  # 35
    assert [a["refusal_reason"] for a in api.db.audits(tenant)[1:]] == [
        "body_invalid", "step_up_unavailable", "step_up_unavailable", "idempotency_key_conflict", "validation_failed"]


# -- faults: all or nothing (NEG-38, NEG-39), locks, limits ---------------------------------------------------------
@pytest.mark.parametrize("point", ["after_goal_update", "after_event_insert", "after_audit_insert"])
def test_neg38_a_fault_leaves_nothing(api: Api, tenant: uuid.UUID, own: str, point: str) -> None:
    g, k = api.create(own), key()
    before = api.db.everything(tenant)
    with api.another(REVENUEOS_FAULT_INJECT=point) as other:
        r = other.send(own, g, E1, k)
    err(r, 503, "dependency_unavailable")
    assert r.headers["retry-after"].isdigit()
    assert api.logs.of_request(r.headers["x-request-id"])["reason"] == "injected_db_fault"
    assert api.db.everything(tenant) == before and api.db.audits(tenant) == []
    assert api.send(own, g, E1, k).status_code == 200


def test_neg39_an_unrecorded_refusal_is_a_503(api: Api, tenant: uuid.UUID, own: str) -> None:
    g = api.create(own)
    with api.another(REVENUEOS_FAULT_INJECT="refusal_audit_write") as faulty:
        r = faulty.send(own, g, command("pause", 9))
        assert api.db.audits(tenant) == [] and api.db.goal(tenant, g)["row_version"] == 1
        fine = faulty.send(own, g, E1)  # an applied command has no refusal to record
    err(r, 503, "dependency_unavailable")
    rid = r.headers["x-request-id"]
    assert api.logs.of_request(rid)["reason"] == "command_audit_unavailable"
    metric = api.logs.of_request(rid, "metric.command_audit_write_failed")
    assert metric["count"] == 1 and metric["total"] >= 1
    assert fine.status_code == 200 and [a["outcome"] for a in api.db.audits(tenant)] == ["applied"]


def test_lock_timeout_is_503_and_writes_nothing(api: Api, tenant: uuid.UUID, own: str) -> None:
    g, k = api.create(own), key()
    before = api.db.everything(tenant)
    with api.another(REVENUEOS_DB_LOCK_TIMEOUT_MS="200") as impatient:
        with tenant_transaction(api.db.engine, tenant) as conn:
            conn.execute(text("SELECT id FROM goals WHERE id = :g FOR UPDATE"), {"g": g})
            r = impatient.send(own, g, E1, k)
        err(r, 503, "dependency_unavailable")
        assert r.headers["retry-after"].isdigit()
        assert api.logs.of_request(r.headers["x-request-id"])["reason"] == "lock_timeout"
        assert api.db.everything(tenant) == before and api.db.audits(tenant) == []
        assert impatient.send(own, g, E1, k).status_code == 200


def test_neg57_forced_429_has_exactly_one_record(api: Api, tenant: uuid.UUID, own: str) -> None:
    g = api.create(own)
    with api.another(REVENUEOS_FAULT_INJECT="rate_limited") as limited:
        err(limited.send(own, g, None, raw=b"not json"), 429, "rate_limited")
        err(limited.events(own, g, "?limit=0"), 429, "rate_limited")
    refused(api, tenant, "rate_limited")
    with api.another(REVENUEOS_FAULT_INJECT="spend_cap_reached") as other:  # for new goals only
        assert other.send(own, g, E1).status_code == 200


# -- nothing of the request leaks (NEG-40) ------------------------------------------------------------------------------
def test_neg40_no_marker_in_any_event_audit_record_or_log(api: Api, tenant: uuid.UUID) -> None:
    mark = "MARKER" + uuid.uuid4().hex
    tok = api.token_with(tenant, ["business_owner", mark])
    g = api.create(tok, mark, k=f"{mark}-goal")
    seen = len(api.logs.lines)
    answers = [
        api.send(tok, g, E1, f"{mark}-1"),
        api.send(tok, g, E1, f"{mark}-1"),
        api.send(tok, g, command("pause", 2), f"{mark}-2"),
        api.send(tok, g, command("cancel", 1), f"{mark}-3"),
        api.send(tok, g, {**E1, mark: mark, "reason_code": mark}, f"{mark}-4"),
        api.send(tok, g, None, f"{mark}-5", raw=f'{{"{mark}"'.encode()),
        api.send(tok, mark, E1, f"{mark}-6"),
        api.events(tok, g, f"?cursor={mark}&{mark}=1"),
        api.events(tok, g),
    ]
    assert [r.status_code for r in answers] == [200, 200, 200, 409, 422, 422, 422, 422, 200]
    api.logs.of_request(answers[-1].headers["x-request-id"])
    rows = str(api.db.events(tenant)) + str(api.db.events(tenant, "outbox_events")) + str(api.db.audits(tenant))
    seen_text = "".join(r.text for r in answers) + "".join(api.logs.lines[seen:]) + rows
    assert mark not in seen_text and tok not in seen_text


# -- agent and person in one token (D-47) --------------------------------------------------------------------------------
def test_neg60_to_neg63_neg66_mixed_token_on_every_route(api: Api, tenant: uuid.UUID, own: str) -> None:
    k_goal, k_command, stored_goal = key(), key(), goal_body()
    g = uuid.UUID(api.post("/v1/goals", own, stored_goal, k_goal).json()["goal_id"])
    assert api.send(own, g, E1, k_command).status_code == 200
    foreign, suspended = api.create(api.token(api.db.tenant())), api.db.tenant("suspended")
    cursor = api.events(own, g, "?limit=1").json()["next_cursor"]
    before, audits = api.db.everything(tenant), api.db.audits(tenant)
    mix = api.token(tenant, "business_owner", "agent")
    answers = [
        api.post("/v1/goals", mix, goal_body(), key()),
        api.post("/v1/goals", mix, stored_goal, k_goal),
        *(api.goal(mix, x) for x in (g, foreign, uuid.uuid4(), "not-a-uuid")),
        *(api.send(mix, x, command(c, 2)) for c in COMMANDS for x in (g, uuid.uuid4())),
        api.send(mix, g, E1, k_command),
        *(api.events(mix, g, q) for q in ("", f"?cursor={cursor}", "?cursor=%3D")),
        api.send(api.token(suspended, "agent", "platform_sre"), g, E1),
        api.send(mix, g, None, raw=b"not json"),
    ]
    for r in answers:
        err(r, 401, "unauthenticated")
        log = api.logs.of_request(r.headers["x-request-id"])
        assert log["auth_reason"] == "agent_with_human_role"
        assert "tenant_id" not in log and "principal_sub" not in log and "business_owner" not in json.dumps(log)
    same(api.goal(own[:-8] + "AAAAAAAA", g), *answers)  # the same answer as a bad signature
    assert api.db.everything(tenant) == before and api.db.audits(tenant) == audits
    assert api.db.audits(suspended) == []
    assert api.post("/v1/goals", own, stored_goal, k_goal).json()["goal_id"] == str(g)  # OWN still gets its replay
    # NEG-66: what comes before authentication still wins, and the token is not read.
    plain = [("Content-Type", "text/plain"), ("Authorization", f"Bearer {mix}")]
    early = [
        api.http.put(f"/v1/goals/{g}/commands", headers={"Authorization": f"Bearer {mix}"}),
        api.send(mix, g, None, raw=b"x" * 65_537),
        api.post(f"/v1/goals/{g}/commands", mix, E1, headers=plain),
    ]
    assert [r.status_code for r in early] == [405, 413, 415]
    assert all("auth_reason" not in api.logs.of_request(r.headers["x-request-id"]) for r in early)


# -- POST /v1/goals writes ledger and outbox (D-51) ---------------------------------------------------------------------------------
def test_goal_creation_writes_the_ledger_row_and_an_equal_outbox_row(api: Api, tenant: uuid.UUID, own: str) -> None:
    earlier = datetime.now(UTC)
    g = api.create(own)
    (event,) = api.db.events(tenant)
    assert [event] == api.db.events(tenant, "outbox_events")
    assert (event["event_type"], event["aggregate_id"], event["aggregate_version"]) == ("goal.created", g, 1)
    assert event["occurred_at"] >= earlier  # S01 behaviour kept: this host's clock (§5.3)
    assert api.db.audits(tenant) == []


def test_goal_creation_fault_leaves_no_ledger_row(api: Api, tenant: uuid.UUID, own: str) -> None:
    with api.another(REVENUEOS_FAULT_INJECT="after_goal_insert") as other:
        r = other.post("/v1/goals", own, goal_body(), key())
    err(r, 503, "dependency_unavailable")
    assert not any(api.db.everything(tenant).values())


# -- the API runs only as its own role (S02-SEC-19) -------------------------------------------------------------------------
def test_the_connected_role_must_be_the_apps_own(pg: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The server's ``current_user`` decides. The app role passes every other rule, so renaming the
    expected role shows this rule alone."""
    engine = create_app_engine(os.environ[APP_ENV], application_name="api-tests-role")
    try:
        for profile in ("test", "local", "staging", "production"):
            assert_db_role_check(engine, {"REVENUEOS_ENV": profile})
        monkeypatch.setattr(profile_safety, "APP_ROLE", "revenueos_other")
        for profile in ("test", "local", "staging", "production"):
            with pytest.raises(ProfileSafetyError) as info:
                assert_db_role_check(engine, {"REVENUEOS_ENV": profile})
            assert info.value.check == "db_role" and str(info.value).endswith("refused: not_the_app_role")
    finally:
        engine.dispose()


def test_the_api_does_not_start_as_the_owner(pg: Any) -> None:
    with pytest.raises(ProfileSafetyError) as info:
        build_runtime({"REVENUEOS_ENV": "test", APP_ENV: os.environ[OWNER_ENV]})
    assert info.value.check == "db_role"
    # Past the DSN check, the connected role is refused as well.
    engine = create_app_engine(os.environ[OWNER_ENV], application_name="api-tests-role", check_role=False)
    try:
        with pytest.raises(ProfileSafetyError) as info:
            assert_db_role_check(engine, {"REVENUEOS_ENV": "test"})
        assert info.value.check == "db_role"
    finally:
        engine.dispose()
