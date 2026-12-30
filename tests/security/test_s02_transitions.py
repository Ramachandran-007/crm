"""S02-SEC-30 ... S02-SEC-34: the state table, versions, races and client authority (D-28, D-34, D-45, D-46). GATE.
Rows 30 and 31 as re-issued for D-55 in S03_SECURITY_TEST_LIST.md section 5.1.

The states an API client can reach (accepted, paused, cancelled) are tested end to end. The other seven need
fixture goals (``_fixture_goals.py``, approved in S02_SECURITY_REVIEW section 13): "integration on a fixture
goal", never evidence that a product path reaches the state. Not here, by review section 13.3: corrupt stored
statuses (NEG-19, NEG-22) and the moved host clock. The schema refuses such rows, so they are tested on databases
of their own, in tests/failure_injection/test_s02_processes.py.
"""

from __future__ import annotations

import json
import os
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit, urlunsplit

import pytest

from revenueos_e2e import MINT_ENV, TENANT_A_B_ENV, assert_one_error
from revenueos_testlib import ConnectionRoleError

from ._fixture_goals import VERSION, WrongDatabaseError, fixture_goal
from ._s02 import ALL_REASONS, REASONS, ApiLog, Cast, applied, command_body, watch

pytestmark = [pytest.mark.security, pytest.mark.needs_impl, pytest.mark.requires_env(*MINT_ENV, *TENANT_A_B_ENV)]
COMMANDS = ("pause", "resume", "cancel")

# Contract section 2.1 and 6.3, written out. "+x": applied, new status x. "=": no change. Else the refusal reason.
_OPEN = {"pause": "+paused", "resume": "goal_not_paused", "cancel": "+cancelled"}
_CLOSED = dict.fromkeys(COMMANDS, "goal_closed")
TABLE = {
    "accepted": _OPEN, "planning": _OPEN, "running": _OPEN, "awaiting_approval": _OPEN, "blocked": _OPEN,
    "paused": {"pause": "=", "resume": "+accepted", "cancel": "+cancelled"},
    # S04-P3 lets an owner resume with budget (S04-SPEND-04). A fixture goal has a limit of 0, so here there is none
    "paused_budget": {"pause": "paused_budget_pause_refused", "resume": "budget_not_available", "cancel": "+cancelled"},
    "completed": _CLOSED, "failed": _CLOSED, "cancelled": _CLOSED | {"cancel": "="},
}
REACHABLE = ("accepted", "paused", "cancelled")
FIXTURE_ONLY = tuple(s for s in TABLE if s not in REACHABLE)
FROZEN = "SELECT status, interrupted_status, row_version FROM goals WHERE id = %s"


def sec(n: int):
    return getattr(pytest.mark, f"S02_SEC_{n:02d}")


def reach(cast: Cast, status: str) -> tuple[str, int]:
    goal = cast.goal()
    if status == "accepted":
        return goal, 1
    applied(cast.own.send(goal, command_body("pause")), status="paused", version=2)
    if status == "paused":
        return goal, 2
    applied(cast.own.send(goal, command_body("cancel", 2)), status="cancelled", version=3)
    return goal, 3


def check_cell(cast: Cast, inspector, tenant, goal: str, version: int, status: str, command: str) -> None:
    """One cell: too low, too high, then the current version."""
    own, expected = cast.own, TABLE[status][command]
    stale = [v for v in (version - 1, version + 1) if v >= 1]
    with watch(inspector, goal) as w:
        refused = [own.send(goal, command_body(command, v)) for v in stale]
    for r in refused:
        assert_one_error(r, 409, "version_conflict")
    w.unchanged()
    for record in w.audit(*[(tenant, "version_conflict")] * len(stale)):
        assert (record["from_status"], record["to_status"], record["row_version"]) == (status, None, version)

    with watch(inspector, goal) as w:
        r = own.send(goal, command_body(command, version))
    if expected.startswith("+"):
        data = applied(r, status=expected[1:], version=version + 1)
        (record,) = w.new_audit()
        assert (record["outcome"], record["from_status"], record["to_status"], record["row_version"], record["event_id"]) == (
            "applied", status, expected[1:], version + 1, data["event_id"])
        assert (w.new_rows("domain_events"), w.new_rows("outbox_events"), w.new_rows("goal_requests")) == (1, 1, 1)
        interrupted = status if command == "pause" else None
        assert inspector.query(FROZEN, (uuid.UUID(goal),)) == [(expected[1:], interrupted, version + 1)]
    elif expected == "=":
        assert r.status_code == 200, r.text[:300]
        data = r.json()
        assert (data["event_id"], data["status"], data["row_version"]) == (None, status, version)
        assert w.after["goals"] == w.before["goals"], "no change, but the goal row differs"
        assert (w.new_rows("domain_events"), w.new_rows("outbox_events"), w.new_rows("goal_requests")) == (0, 0, 1)
        (record,) = w.new_audit()
        assert (record["outcome"], record["event_id"], record["row_version"]) == ("no_change", None, version)
    else:
        assert_one_error(r, 409, "invalid_transition")
        assert expected not in r.text, "the refusal reason is shown to the client"
        w.unchanged()
        (record,) = w.audit((tenant, expected))
        assert (record["from_status"], record["row_version"], record["alert"]) == (status, version, None)


@sec(30)
def test_the_table_has_30_cells() -> None:
    """Guard of the table above. ``paused`` x ``resume`` is a goal paused in ``accepted`` (D-55)."""
    kinds = Counter(v[0] if v[0] in "+=" else "refused" for row in TABLE.values() for v in row.values())
    assert kinds == {"+": 13, "=": 2, "refused": 15}


@sec(30)
def test_fixture_goals_refuse_any_other_database(env, monkeypatch) -> None:
    """Condition of review section 13.2. The suite's own identity check (A-13) refuses first. With the development
    database named as the test database that check is satisfied, and the check inside ``fixture_goal`` must refuse.
    The tenant id is random, so a missing check would end in a foreign key error and never in a written row."""
    parts = urlsplit(env.app_database_url)
    other = os.environ.get("REVENUEOS_DB") or "revenueos"
    assert parts.path == "/revenueos_test" and other != "revenueos_test"
    dsn = urlunsplit(parts._replace(path=f"/{other}"))
    with pytest.raises(ConnectionRoleError):
        fixture_goal(dsn, uuid.uuid4(), "running")
    monkeypatch.setenv("REVENUEOS_TEST_DB", other)
    with pytest.raises(WrongDatabaseError, match="not to " + other):
        fixture_goal(dsn, uuid.uuid4(), "running")


@sec(30)
@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("status", REACHABLE)
def test_state_table_reachable(cast: Cast, inspector, tenants, status, command) -> None:
    """S02-SEC-30 (D-34, NEG-15, NEG-16), end to end."""
    goal, version = reach(cast, status)
    check_cell(cast, inspector, tenants.a, goal, version, status, command)


@sec(30)
@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("status", FIXTURE_ONLY)
def test_state_table_fixture_goals(env, cast: Cast, inspector, tenants, status, command) -> None:
    """S02-SEC-30 (D-46), integration on fixture goals; no product path writes these states."""
    goal = fixture_goal(env.app_database_url, tenants.a, status, "running" if status in ("paused_budget", "blocked") else None)
    check_cell(cast, inspector, tenants.a, goal, VERSION, status, command)


@sec(31)
def test_resume_after_pausing_an_accepted_goal(cast: Cast, inspector, tenants) -> None:
    """S02-SEC-31 (D-55, NEG-17): applied once, back to ``accepted``, for a person who may resume. The second pause before it
    does not touch the stored status, a second resume after it is refused, and cancel still works."""
    own, goal = cast.own, cast.goal()
    applied(own.send(goal, command_body("pause")), status="paused", version=2)
    with watch(inspector, goal) as w:
        again = own.send(goal, command_body("pause", 2))
        supervisor = cast.sup.send(goal, command_body("resume", 2))
    assert again.status_code == 200 and again.json()["event_id"] is None
    assert_one_error(supervisor, 403, "forbidden")
    assert w.after["goals"] == w.before["goals"]
    assert sorted(r["refusal_reason"] or r["outcome"] for r in w.new_audit()) == ["no_change", "step_up_unavailable"]
    assert inspector.query(FROZEN, (uuid.UUID(goal),)) == [("paused", "accepted", 2)]

    with watch(inspector, goal) as w:
        data = applied(own.send(goal, command_body("resume", 2)), status="accepted", version=3)
    assert inspector.query(FROZEN, (uuid.UUID(goal),)) == [("accepted", None, 3)]
    assert (w.new_rows("domain_events"), w.new_rows("outbox_events")) == (1, 1)
    (record,) = w.new_audit()
    assert (record["outcome"], record["from_status"], record["to_status"], record["event_id"]) == (
        "applied", "paused", "accepted", data["event_id"])
    events = inspector.query("SELECT event_type, actor_type::text, payload->>'from_status', payload->>'to_status' FROM domain_events "
                             "WHERE id = %s", (uuid.UUID(data["event_id"]),))
    assert events == [("goal.resumed", "human", "paused", "accepted")]

    with watch(inspector, goal) as w:
        assert_one_error(own.send(goal, command_body("resume", 3)), 409, "invalid_transition")
    w.unchanged()
    w.audit((tenants.a, "goal_not_paused"))
    applied(own.send(goal, command_body("cancel", 3)), status="cancelled", version=4)
    assert inspector.query(FROZEN, (uuid.UUID(goal),)) == [("cancelled", None, 4)]


@sec(31)
@pytest.mark.parametrize(("interrupted", "ok"), [("planning", True), ("running", True), ("awaiting_approval", False), ("blocked", False)])
def test_resume_follows_the_interrupted_status(env, cast: Cast, inspector, tenants, interrupted, ok) -> None:
    """S02-SEC-31 (D-45, NEG-18, NEG-20) on fixture goals. D-55 changes nothing here: a pause in ``awaiting_approval``
    or ``blocked`` stays refused."""
    goal, own = fixture_goal(env.app_database_url, tenants.a, "paused", interrupted), cast.own
    again = own.send(goal, command_body("pause", VERSION))
    assert again.status_code == 200 and (again.json()["event_id"], again.json()["row_version"]) == (None, VERSION)
    with watch(inspector, goal) as w:
        r = own.send(goal, command_body("resume", VERSION))
    if ok:
        applied(r, status=interrupted, version=VERSION + 1)
        assert inspector.query(FROZEN, (uuid.UUID(goal),)) == [(interrupted, None, VERSION + 1)]
        return
    assert_one_error(r, 409, "invalid_transition")
    w.unchanged()
    w.audit((tenants.a, "interrupted_status_not_resumable"))
    applied(own.send(goal, command_body("cancel", VERSION)), status="cancelled", version=VERSION + 1)


@sec(32)
@pytest.mark.parametrize(("days", "resume_reason"), [(1, "budget_not_available"), (7.01, "auto_cancel_due"), (8, "auto_cancel_due")])
def test_paused_budget_exits(env, cast: Cast, inspector, tenants, days, resume_reason) -> None:
    """S02-SEC-32 (S01-ratified section 8.5, NEG-21, NEG-22) on fixture goals. The corrupt stored status and the moved
    host clock: see the module text."""
    goal, own = fixture_goal(env.app_database_url, tenants.a, "paused_budget", "running", entered_days_ago=days), cast.own
    with watch(inspector, goal) as w:
        for command in ("pause", "resume"):
            assert_one_error(own.send(goal, command_body(command, VERSION)), 409, "invalid_transition")
    w.unchanged()
    w.audit((tenants.a, "paused_budget_pause_refused"), (tenants.a, resume_reason))
    applied(own.send(goal, command_body("cancel", VERSION)), status="cancelled", version=VERSION + 1)


@sec(33)
@pytest.mark.parametrize("race", ["twenty-pauses", "pause-and-cancel"])
def test_concurrent_commands_have_one_winner(cast: Cast, inspector, tenants, race) -> None:
    """S02-SEC-33 (D-34, NEG-23, NEG-24): different keys, all at version 1."""
    own, goal = cast.own, cast.goal()
    commands = ["pause"] * 20 if race == "twenty-pauses" else ["pause", "cancel"]
    with watch(inspector, goal) as w, ThreadPoolExecutor(len(commands)) as pool:
        got = list(pool.map(lambda c: own.send(goal, command_body(c)), commands))
    assert Counter(r.status_code for r in got) == {200: 1, 409: len(commands) - 1}, [r.text[:120] for r in got]
    for r in got:
        if r.status_code == 409:
            assert_one_error(r, 409, "version_conflict")
    winner = next(r for r in got if r.status_code == 200).json()
    assert inspector.query("SELECT status, row_version FROM goals WHERE id = %s", (uuid.UUID(goal),)) == [(winner["status"], 2)]
    w.one_event(goal, 2)
    assert w.new_rows("goal_requests") == 1
    assert Counter(r["refusal_reason"] for r in w.new_audit()) == {None: 1, "version_conflict": len(commands) - 1}


# ---------------------------------------------------------------------------
# S02-SEC-34: client authority
# ---------------------------------------------------------------------------
SENTENCE = "Please stop, the customer Example Person called."
BAD_BODIES: dict[str, tuple[dict | bytes, str]] = {
    **{f"extra-{f}": (command_body(**{f: v}), "validation_failed") for f, v in {
        "tenant_id": "0b6f5d3c-1111-4aaa-9bbb-0000000000ff", "status": "sec-status-value", "actor_type": "sec-actor-value",
        "previous_state": "sec-previous-value", "note": "sec-note-value"}.items()},
    **{f"command-{v!r}": (command_body() | {"command": v}, "validation_failed") for v in ("Pause", "stop", 1, None)},
    **{f"version-{v!r}": (command_body(version=v), "validation_failed") for v in (0, -1, "1", True, 2147483648, None)},
    **{f"raw-version-{v}": (f'{{"command":"pause","expected_row_version":{v},"reason_code":"operator_request"}}'.encode(), "body_invalid")
       for v in ("1.0", "1e0", "-0")},
    **{f"missing-{f}": ({k: v for k, v in command_body().items() if k != f}, "validation_failed")
       for f in ("command", "expected_row_version", "reason_code")},
    "reason-unknown": (command_body(reason="sec-reason-value"), "validation_failed"),
    "reason-sentence": (command_body(reason=SENTENCE), "validation_failed"),
    **{f"reason-{c}-{r}": (command_body(c, reason=r), "validation_failed")
       for c in COMMANDS for r in ALL_REASONS if r not in REASONS[c]},
}


@sec(34)
@pytest.mark.requires_env("REVENUEOS_API_LOG_FILE")
@pytest.mark.parametrize("case", BAD_BODIES)
def test_client_authority_is_ignored(cast: Cast, inspector, tenants, case) -> None:
    """S02-SEC-34 (D-34, NEG-01 ... NEG-05): 422, UNCHANGED, and the sent value is kept nowhere."""
    body, reason = BAD_BODIES[case]
    goal, log = cast.goal(), ApiLog()
    with watch(inspector, goal) as w:
        r = cast.own.send(goal, body)
    assert_one_error(r, 422, "validation_failed")
    w.unchanged()
    (record,) = w.audit((tenants.a, reason))
    assert (record["expected_row_version"], record["reason_code"], record["event_id"]) == (None, None, None)
    if isinstance(body, dict):
        values = [v for v in body.values() if isinstance(v, str) and (v.startswith("sec-") or v == SENTENCE or v.endswith("ff"))]
        if case.startswith("extra-"):
            field = case.removeprefix("extra-")
            assert values and field not in r.text, "the unknown field's name is repeated"
            if field in ("note", "previous_state"):  # the others are member names of the audit record or the log itself
                values.append(f'"{field}"')
        kept = r.text + json.dumps(record) + log.text()
        assert [v for v in values if v in kept] == [], "a refused value is in the response, the audit record or the log"


@sec(34)
def test_applied_commands_name_a_human_actor(cast: Cast, inspector) -> None:
    """S02-SEC-34, control: every reason of the list is accepted with its command; the actor is ``human``."""
    for command in ("pause", "cancel"):
        for reason in REASONS[command]:
            goal = cast.goal()
            with watch(inspector, goal) as w:
                r = cast.own.send(goal, command_body(command, reason=reason))
            applied(r, status={"pause": "paused", "cancel": "cancelled"}[command], version=2)
            (record,) = w.new_audit()
            assert (record["actor_type"], record["actor_id"], record["reason_code"]) == ("human", "sec-s02-own", reason)
            types = inspector.query("SELECT DISTINCT actor_type::text, actor_id::text FROM domain_events WHERE aggregate_id = %s",
                                    (uuid.UUID(goal),))
            assert types == [("human", "sec-s02-own")]
