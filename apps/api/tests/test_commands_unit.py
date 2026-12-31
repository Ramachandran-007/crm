"""S02-T4 unit layer, no database: roles, D-47, the relay/purge guard, fault points, and the HTTP edge
of the two S02 routes with a fake store. Case numbers: S02_COMMAND_CONTRACT.md §10. PostgreSQL
evidence is in test_commands_db.py and test_events_db.py.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from api_testkit import TENANT_A, TENANT_S, claims
from fastapi.testclient import TestClient
from test_app_unit import BAD_JSON, BIG, FakeStore, ForcedLimit, err, strip

from revenueos_api import capabilities as caps
from revenueos_api import metrics
from revenueos_api.app import Runtime, create_app
from revenueos_api.audit import CommandAttempt, Refusal, audit_record, audit_row
from revenueos_api.config import SUPPORTED_FAULT_POINTS
from revenueos_api.fault_inject import InjectedFault, build_fault_hook
from revenueos_api.jsonlog import JsonFormatter
from revenueos_api.profile_safety import ProfileSafetyError, assert_env_profile_safety
from revenueos_api.store import (
    CommandDone,
    CommandReplayed,
    Conflict,
    DependencyUnavailable,
    EventSlice,
    StoredRequest,
    TenantNotActive,
    TenantUnknown,
    decide_existing,
    decide_existing_command,
)
from revenueos_api.tokens import AuthenticationError, Principal, verify_synthetic_token
from revenueos_contracts import (
    AUDIT_LOG_COLUMN_MAP,
    COMMAND_CHECK_ORDER,
    CommandOutcome,
    CommandRefusalReason,
    ErrorCode,
    GoalAcceptedV1,
    GoalCommandResultV1,
    GoalStatus,
    PausedBudgetAlert,
    encode_event_cursor,
)

GOAL = uuid.UUID("019b1a00-5eed-7000-8000-000000000001")
R = CommandRefusalReason
OWN, SUP, SEC, SRE, AGENT = (
    "business_owner", "enterprise_supervisor", "security_compliance", "platform_sre", "agent")
PAUSE = {"command": "pause", "expected_row_version": 1, "reason_code": "operator_request"}
RESUME = {**PAUSE, "command": "resume"}


def _verify(verifier: Any, token: str) -> Principal:
    return verify_synthetic_token(token, now=int(time.time()), config=verifier)


# -- roles (NEG-67) and D-47 in the token (NEG-64, NEG-65) ---------------------------------------------------
def test_neg67_every_role_is_human_or_agent_and_never_both() -> None:
    assert caps.role_classification_problems(caps.ROLE_CAPABILITIES) == []
    assert caps.HUMAN_ROLES | caps.AGENT_ROLES == set(caps.ROLE_CAPABILITIES)
    # The check itself works: a role nobody classified is named.
    assert caps.role_classification_problems([*caps.ROLE_CAPABILITIES, "partner_admin"]) == ["partner_admin"]


@pytest.mark.parametrize(("roles", "expected"), [
    ([OWN], "p"), ([OWN, "superadmin"], "p"), ([OWN, "superadmin", "Agent"], "p"), ([], "p"), (["superadmin"], "p"),
    ([AGENT], "p"), ([AGENT, "superadmin"], "p"), ([AGENT, "Business_Owner"], "p"),
    ([AGENT, OWN], "401"), ([OWN, AGENT], "401"), ([AGENT, SUP], "401"), ([AGENT, SEC], "401"), ([AGENT, SRE], "401"),
    ([AGENT, AGENT, OWN], "401"), ([AGENT, SRE, "superadmin"], "401"), ([OWN, SUP, SEC, SRE, AGENT], "401"),
])
def test_d47_agent_with_a_human_role_is_not_a_principal(sign, verifier, roles: list[str], expected: str) -> None:
    token = sign(claims(roles=roles))
    if expected == "p":
        assert _verify(verifier, token).roles == frozenset(roles)
        return
    with pytest.raises(AuthenticationError) as info:
        _verify(verifier, token)
    assert info.value.reason == "agent_with_human_role"


def test_d47_is_the_last_check_of_the_token(sign, verifier) -> None:
    """An expired or malformed mixed token is refused for its own reason: the roles are not judged."""
    for changes in ({"exp": 1}, {"aud": "example-other"}, {"tenant_id": "not-a-uuid"}):
        with pytest.raises(AuthenticationError) as info:
            _verify(verifier, sign(claims(roles=[AGENT, OWN], **changes)))
        assert info.value.reason != "agent_with_human_role"


@pytest.mark.parametrize(("roles", "step4", "step6a"), [
    ([OWN], None, None),
    ([SUP], None, R.STEP_UP_UNAVAILABLE),
    ([OWN, SUP], None, R.STEP_UP_UNAVAILABLE),  # a second role never bypasses D-35
    ([SEC], None, R.COMMAND_NOT_PERMITTED),
    ([OWN, SEC], None, None),
    ([SRE], R.CAPABILITY_MISSING, R.COMMAND_NOT_PERMITTED),
    ([], R.CAPABILITY_MISSING, R.COMMAND_NOT_PERMITTED),
    (["superadmin"], R.CAPABILITY_MISSING, R.COMMAND_NOT_PERMITTED),
    ([AGENT], R.AGENT_NOT_PERMITTED, R.COMMAND_NOT_PERMITTED),
    ([AGENT, "superadmin"], R.AGENT_NOT_PERMITTED, R.COMMAND_NOT_PERMITTED),
])
def test_who_may_send_what(roles: list[str], step4: Any, step6a: Any) -> None:
    held = frozenset(roles)
    assert (caps.command_route_refusal(held), caps.resume_refusal(held)) == (step4, step6a)


def test_s01_capabilities_are_unchanged() -> None:
    s01 = {role: held & {caps.GOAL_CREATE, caps.GOAL_READ} for role, held in caps.ROLE_CAPABILITIES.items()}
    both = {caps.GOAL_CREATE, caps.GOAL_READ}
    assert s01 == {OWN: both, SUP: both, SEC: {caps.GOAL_READ}, SRE: set(), AGENT: set()}


# -- start-up guard ---------------------------------------------------------------------------------------------
MARKER = "SECRET-MARKER"
# Built from parts, so that no line of this file looks like a connection string with a password.
FOREIGN_DSN = "postgresql://" + ":".join(("example_other", MARKER)) + "@127.0.0.1/example_db"
FOREIGN_VARS = ("REVENUEOS_RELAY_DATABASE_URL", "REVENUEOS_PURGE_DATABASE_URL", "REVENUEOS_MONITOR_DATABASE_URL",
                "REVENUEOS_AGENT_DATABASE_URL")


@pytest.mark.parametrize("value", ["", FOREIGN_DSN], ids=["empty", "set"])
@pytest.mark.parametrize("var", FOREIGN_VARS)
@pytest.mark.parametrize("profile", ["local", "test", "staging", "pilot", "production", None])
def test_strings_of_other_processes_are_refused_in_every_profile(profile: str | None, var: str, value: str) -> None:
    env = {var: value} if profile is None else {"REVENUEOS_ENV": profile, var: value}
    with pytest.raises(ProfileSafetyError) as info:
        assert_env_profile_safety(env)
    assert info.value.check == "relay_or_purge_url"
    assert var in str(info.value) and MARKER not in str(info.value)


def test_guard_order_around_the_new_check() -> None:
    relay = {"REVENUEOS_RELAY_DATABASE_URL": "x"}
    for env, check in (
        ({"REVENUEOS_ENV": "nowhere", **relay}, "unknown_profile"),
        ({"REVENUEOS_ENV": "staging", "REVENUEOS_INSPECTOR_DATABASE_URL": "", **relay}, "inspector_url"),
        ({"REVENUEOS_ENV": "local", "REVENUEOS_FAULT_INJECT": "x", **relay}, "relay_or_purge_url"),
    ):
        with pytest.raises(ProfileSafetyError) as info:
            assert_env_profile_safety(env)
        assert info.value.check == check


@pytest.mark.parametrize("var", FOREIGN_VARS)
def test_the_process_exits_with_3_before_it_listens(var: str) -> None:
    out = subprocess.run(
        [sys.executable, "-m", "revenueos_api.cli"], capture_output=True, text=True, timeout=60, check=False,
        env={"REVENUEOS_ENV": "test", var: FOREIGN_DSN},
    )
    assert out.returncode == 3, out.stderr
    assert "relay_or_purge_url" in out.stdout + out.stderr and MARKER not in out.stdout + out.stderr


# -- fault points ---------------------------------------------------------------------------------------------------
DB_POINTS = {"after_goal_insert", "after_goal_update", "after_event_insert", "after_audit_insert",
             "refusal_audit_write"}


@pytest.mark.parametrize("point", sorted(SUPPORTED_FAULT_POINTS))
def test_each_point_raises_only_at_itself(monkeypatch: pytest.MonkeyPatch, point: str) -> None:
    monkeypatch.setenv("REVENUEOS_ENV", "test")
    hook = build_fault_hook(point)
    raised = set()
    for name in SUPPORTED_FAULT_POINTS:
        try:
            hook.at(name)
        except InjectedFault:
            raised.add(name)
    assert raised == ({point} & DB_POINTS)
    assert SUPPORTED_FAULT_POINTS >= DB_POINTS


# -- compare before parse (M1, NEG-13) --------------------------------------------------------------------------------
ACCEPTED = GoalAcceptedV1.build(goal_id=GOAL, event_id=uuid.uuid4()).model_dump(mode="json")
RESULT = {"goal_id": str(GOAL), "command": "pause", "status": "paused", "row_version": 2, "event_id": str(uuid.uuid4())}


@pytest.mark.parametrize("decide", [decide_existing, decide_existing_command])
def test_neg13_a_foreign_stored_answer_is_never_parsed(decide: Any) -> None:
    unreadable = {"not": ["an", "answer"]}
    for stored in (StoredRequest("p", "a" * 64, 200, unreadable), StoredRequest("p", "a" * 64, 202, unreadable)):
        assert decide(stored, principal_sub="p", fingerprint="b" * 64) == Conflict()
        assert decide(stored, principal_sub="q", fingerprint="a" * 64) == Conflict()


def test_same_request_with_the_other_status_is_corrupt_data() -> None:
    same = {"principal_sub": "p", "fingerprint": "a" * 64}
    with pytest.raises(RuntimeError):
        decide_existing(StoredRequest("p", "a" * 64, 200, RESULT), **same)
    with pytest.raises(RuntimeError):
        decide_existing_command(StoredRequest("p", "a" * 64, 202, ACCEPTED), **same)
    replayed = decide_existing_command(StoredRequest("p", "a" * 64, 200, RESULT), **same)
    assert isinstance(replayed, CommandReplayed) and replayed.result.model_dump(mode="json") == RESULT


# -- audit record ------------------------------------------------------------------------------------------------------------
def test_audit_row_has_exactly_the_mapped_columns(sign, verifier) -> None:
    principal = _verify(verifier, sign(claims(roles=[OWN, "superadmin"])))
    attempt = CommandAttempt(principal, "req-1", uuid.uuid4(), None)
    row = audit_row(audit_record(attempt, audit_id=uuid.uuid4(), db_now=datetime.now(UTC),
                                 outcome=CommandOutcome.REFUSED, refusal=Refusal(R.BODY_INVALID)))
    assert set(row) == set(AUDIT_LOG_COLUMN_MAP.values())
    assert row["actor_roles"] == [OWN] and type(row["outcome"]) is str and row["goal_id"] is None


# -- HTTP edge with a fake store ----------------------------------------------------------------------------------------------
class CommandStore(FakeStore):
    def __init__(self) -> None:
        super().__init__()
        self.outcome: Any = CommandDone(GoalCommandResultV1.model_validate(RESULT))
        self.refusals: list[tuple[CommandAttempt, Refusal]] = []
        self.audit_error: Exception | None = None
        self.slice: EventSlice | None = None

    def execute_command(self, attempt: CommandAttempt, *, idempotency_key: str, fingerprint: str) -> Any:
        self.calls.append("execute")
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome

    def record_refusal(self, attempt: CommandAttempt, refusal: Refusal) -> None:
        self.calls.append("audit")
        if self.audit_error is not None:
            raise self.audit_error
        self.refusals.append((attempt, refusal))

    def read_events(self, *, tenant_id: uuid.UUID, goal_id: uuid.UUID, limit: int, after: int) -> EventSlice | None:
        self.calls.append(f"events:{limit}:{after}")
        return self.slice


class Edge:
    def __init__(self, sign: Any, verifier: Any) -> None:
        self.store, self.limit, self._sign = CommandStore(), ForcedLimit(None), sign
        self.client = TestClient(create_app(Runtime(store=self.store, verifier=verifier, limit_hook=self.limit)),
                                 raise_server_exceptions=False)

    def send(self, roles: list[str] | None = None, body: Any = PAUSE, *, goal: Any = GOAL, raw: bytes | None = None,
             key: str | None = "unit-key-0001", ctype: str = "application/json", tenant: uuid.UUID = TENANT_A,
             tok: str | None = None) -> Any:
        tok = tok or self._sign(claims(roles=roles or [OWN], tenant_id=str(tenant)))
        headers = {"Content-Type": ctype, "Authorization": f"Bearer {tok}"}
        if key is not None:
            headers["Idempotency-Key"] = key
        return self.client.post(f"/v1/goals/{goal}/commands", headers=headers,
                                content=json.dumps(body).encode() if raw is None else raw)

    def events(self, roles: list[str] | None = None, *, goal: Any = GOAL, query: str = "") -> Any:
        tok = self._sign(claims(roles=roles or [OWN]))
        return self.client.get(f"/v1/goals/{goal}/events{query}", headers={"Authorization": f"Bearer {tok}"})


@pytest.fixture
def edge(sign, verifier) -> Edge:
    return Edge(sign, verifier)


def test_every_step_beats_the_next_one(edge: Edge) -> None:
    """One request that is wrong in every way; each repair uncovers exactly the next step of the order."""
    stored = StoredRequest("somebody-else", "0" * 64, 200, RESULT)
    edge.store.records[(TENANT_A, "unit-key-0001")] = stored
    edge.limit.point = "rate_limited"
    invalid = {**RESUME, "note": "x"}
    seen = [
        err(edge.send([SRE], raw=BIG, ctype="text/plain", tok="x"), 413, "payload_too_large"),
        err(edge.send([SRE], raw=BAD_JSON, ctype="text/plain", tok="x"), 415, "unsupported_media_type"),
        err(edge.send([SRE], raw=BAD_JSON, tok="x"), 401, "unauthenticated"),
        err(edge.send([SRE], raw=BAD_JSON), 403, "forbidden"),
        err(edge.send([SUP], raw=BAD_JSON), 429, "rate_limited"),
    ]
    edge.limit.point = None
    seen += [
        err(edge.send([SUP], raw=BAD_JSON, key=None), 422, "validation_failed"),  # 6: body
        err(edge.send([SUP], invalid, key=None), 422, "validation_failed"),  # 6: key, still before 6a
        err(edge.send([SUP], invalid), 403, "forbidden"),  # 6a, before the lookup
    ]
    assert "lookup" not in edge.store.calls
    seen.append(err(edge.send([OWN], invalid), 409, "idempotency_key_conflict"))  # 7
    edge.store.records.clear()
    seen.append(err(edge.send([OWN], invalid), 422, "validation_failed"))  # 8
    assert "execute" not in edge.store.calls
    for reason, status, code in (
        (R.GOAL_NOT_FOUND, 404, "not_found"), (R.VERSION_CONFLICT, 409, "version_conflict"),
        (R.GOAL_CLOSED, 409, "invalid_transition"),
    ):  # 9 to 11 are decided in the transaction
        edge.store.outcome = Refusal(reason)
        seen.append(err(edge.send([OWN]), status, code))
    assert [r.reason for _, r in edge.store.refusals] == [
        R.CAPABILITY_MISSING, R.RATE_LIMITED, R.BODY_INVALID, R.IDEMPOTENCY_KEY_INVALID, R.STEP_UP_UNAVAILABLE,
        R.IDEMPOTENCY_KEY_CONFLICT, R.VALIDATION_FAILED, R.GOAL_NOT_FOUND, R.VERSION_CONFLICT, R.GOAL_CLOSED]
    order = [c.codes[0] for c in COMMAND_CHECK_ORDER if c.step not in ("route", "method")]
    assert [d["code"] for d in seen if d is not seen[6]] == order  # step 6 was looked at twice
    assert len(edge.store.refusals) == len({a.correlation_id for a, _ in edge.store.refusals})


def test_what_each_refusal_records(edge: Edge) -> None:
    edge.send([SRE])
    edge.send([SUP], {**RESUME, "reason_code": "MARKER"})
    edge.send([OWN], {**PAUSE, "command": "MARKER"})
    edge.store.outcome = Refusal(R.VERSION_CONFLICT, GoalStatus.PAUSED, 2)
    edge.send([OWN])
    edge.send([OWN], goal="not-a-uuid")
    a = [attempt for attempt, _ in edge.store.refusals]
    assert [x.command for x in a] == [None, "resume", None, "pause", "pause"]
    assert [x.request is not None for x in a] == [False, False, False, True, False]
    assert [x.goal_id for x in a] == [GOAL, GOAL, GOAL, GOAL, None]
    assert "MARKER" not in repr(a)


@pytest.mark.parametrize("body", [
    {**RESUME, "command": ["resume"]}, {**RESUME, "command": "Resume"}, {**RESUME, "command": "resume "},
    {**RESUME, "command": {"command": "resume"}}, {k: v for k, v in RESUME.items() if k != "command"},
])
def test_step_6a_looks_only_for_the_exact_string(edge: Edge, body: dict[str, Any]) -> None:
    err(edge.send([SUP], body), 422, "validation_failed")
    assert edge.store.refusals[0][1].reason is R.VALIDATION_FAILED


@pytest.mark.parametrize("error", [RuntimeError("SECRET-MARKER"), ValueError("SECRET-MARKER"), TenantNotActive()])
def test_neg39_any_failure_of_the_refusal_record_is_a_503(edge: Edge, caplog, error: Exception) -> None:
    edge.store.audit_error = error
    before = metrics.total(metrics.COMMAND_AUDIT_WRITE_FAILED)
    with caplog.at_level(logging.INFO, logger="revenueos_api"):
        r = edge.send([SRE])
    err(r, 503, "dependency_unavailable")
    assert r.headers["retry-after"].isdigit()
    assert metrics.total(metrics.COMMAND_AUDIT_WRITE_FAILED) == before + 1
    lines = [JsonFormatter().format(x) for x in caplog.records if x.name.startswith("revenueos_api")]
    assert any("command_audit_unavailable" in x and type(error).__name__ in x for x in lines)
    assert "SECRET-MARKER" not in "".join(lines) + r.text


def test_errors_of_the_server_are_not_refusals(edge: Edge) -> None:
    """500 and 503 say nothing about the command, so nothing is recorded (§6.4)."""
    for outcome, status, code in ((DependencyUnavailable("lock_timeout"), 503, "dependency_unavailable"),
                                  (RuntimeError("SECRET-MARKER"), 500, "internal_error"),
                                  (TenantUnknown(), 401, "unauthenticated")):
        edge.store.outcome = outcome
        assert "SECRET-MARKER" not in str(err(edge.send(), status, code))
    assert edge.store.refusals == []


def test_suspended_in_the_transaction_is_the_403_of_step_4(edge: Edge) -> None:
    at_step_4 = edge.send(tenant=TENANT_S)
    edge.store.outcome = TenantNotActive()
    later = edge.send()
    err(later, 403, "forbidden")
    assert strip(later) == strip(at_step_4)
    assert [r.reason for _, r in edge.store.refusals] == [R.TENANT_NOT_ACTIVE] * 2


@pytest.mark.parametrize("outcome", [
    CommandDone(GoalCommandResultV1.model_validate({**RESULT, "command": "cancel", "status": "cancelled"}),
                PausedBudgetAlert.INVALID_PREVIOUS_STATE),
    Refusal(R.INVALID_PREVIOUS_STATE, GoalStatus.PAUSED, 1, PausedBudgetAlert.INVALID_PREVIOUS_STATE),
    Refusal(R.VERSION_CONFLICT, GoalStatus.PAUSED, 2, PausedBudgetAlert.INVALID_PREVIOUS_STATE),
])
def test_neg19_the_alert_is_logged_whatever_the_outcome(edge: Edge, caplog, outcome: Any) -> None:
    edge.store.outcome = outcome
    with caplog.at_level(logging.INFO, logger="revenueos_api"):
        edge.send()
    (line,) = [json.loads(JsonFormatter().format(x)) for x in caplog.records
               if getattr(x, "event", "") == "goal_command_alert"]
    assert line["alert"] == "invalid_previous_state" and line["goal_id"] == str(GOAL)


def test_neg37_and_events_order(edge: Edge) -> None:
    for method in ("get", "put", "delete", "patch"):
        r = getattr(edge.client, method)(f"/v1/goals/{GOAL}/commands")
        err(r, 405, "method_not_allowed")
        assert r.headers["allow"] == "POST"
    r = edge.client.post(f"/v1/goals/{GOAL}/events")
    err(r, 405, "method_not_allowed")
    assert r.headers["allow"] == "GET"
    # events: 403, 429, 422, 404, 422 beyond the end, 200
    edge.limit.point = "rate_limited"
    err(edge.events([SRE], goal="x", query="?limit=0"), 403, "forbidden")
    err(edge.events(goal="x", query="?limit=0"), 429, "rate_limited")
    edge.limit.point = None
    err(edge.events(goal="x", query="?limit=0"), 422, "validation_failed")
    cursor = f"?cursor={encode_event_cursor(GOAL, 7)}"
    assert not any(c.startswith("events") for c in edge.store.calls)
    err(edge.events(query=cursor), 404, "not_found")
    edge.store.slice = EventSlice((), False, beyond_end=True)
    beyond = edge.events(query=cursor)
    err(beyond, 422, "validation_failed")
    assert strip(beyond) == strip(edge.events(query="?cursor=garbage"))
    edge.store.slice = EventSlice((), False)
    ok = edge.events(query=cursor + "&limit=5")
    assert ok.status_code == 200 and ok.json()["events"] == [] and edge.store.calls[-1] == "events:5:7"
    assert edge.store.refusals == []


def test_error_codes_of_all_refusals_are_the_contract_ones(edge: Edge) -> None:
    for reason in (R.GOAL_NOT_PAUSED, R.AUTO_CANCEL_DUE, R.PAUSED_BUDGET_RESUME_UNAVAILABLE):
        edge.store.outcome = Refusal(reason)
        r = edge.send()
        data = err(r, 409, ErrorCode.INVALID_TRANSITION.value)
        assert reason.value not in r.text and data["details"] is None
