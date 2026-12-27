from __future__ import annotations

import inspect
import itertools
import random
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from revenueos_contracts import (
    GOAL_TRANSITIONS,
    IDEMPOTENCY_RETENTION_DAYS,
    PAUSED_BUDGET_AUTO_CANCEL_AFTER,
    PAUSED_BUDGET_RESUMABLE_STATES,
    TERMINAL_GOAL_STATUSES,
    ActorType,
    GoalStatus,
    InvalidIdempotencyKeyError,
    PausedBudgetAlert,
    PausedBudgetExitDecision,
    PausedBudgetExitReason,
    can_exit_paused_budget,
    can_transition,
    decide_paused_budget_exit,
    is_valid_idempotency_key,
    paused_budget_auto_cancel_due,
    resume_target,
    validate_idempotency_key,
)
from revenueos_contracts import lifecycle as lifecycle_module

# Canonical JSON / request hash / fingerprint tests live in test_jcs_hashing.py (D-08).


# ---- Idempotency-Key --------------------------------------------------------

@pytest.mark.parametrize(
    "key",
    [
        "abcdefgh",  # exactly 8
        "A" * 128,  # exactly 128
        "b5ba7c1e-2f3a-4d5e-9f00-112233445566",
        "client_key-01_XYZ",
    ],
)
def test_valid_idempotency_keys(key: str) -> None:
    assert validate_idempotency_key(key) == key
    assert is_valid_idempotency_key(key)


@pytest.mark.parametrize(
    "key",
    [
        "",
        "abcdefg",  # 7
        "A" * 129,
        "has space1",
        "abcdefgh\n",
        "\nabcdefgh",
        "abcd.efgh",
        "abcd/efgh",
        "abcd:efgh",
        "abcdéfgh",
        "ａｂｃｄｅｆｇｈ",  # fullwidth
        "abcdefgh\x00",
        "' OR 1=1 --",
        None,
        12345678,
        b"abcdefgh",
    ],
)
def test_invalid_idempotency_keys(key: Any) -> None:
    assert not is_valid_idempotency_key(key)
    with pytest.raises(InvalidIdempotencyKeyError):
        validate_idempotency_key(key)
    with pytest.raises(ValueError):  # subclass contract
        validate_idempotency_key(key)


def test_idempotency_retention_is_seven_days() -> None:
    assert IDEMPOTENCY_RETENTION_DAYS == 7  # D-23 supersedes the 24 h first proposed in D-01


def test_idempotency_error_does_not_echo_value() -> None:
    with pytest.raises(InvalidIdempotencyKeyError) as exc:
        validate_idempotency_key("secret value!")
    assert "secret value!" not in str(exc.value)


# ---- goal lifecycle ---------------------------------------------------------

S = GoalStatus

ALLOWED = {
    (S.ACCEPTED, S.PLANNING), (S.ACCEPTED, S.PAUSED), (S.ACCEPTED, S.BLOCKED),
    (S.ACCEPTED, S.FAILED), (S.ACCEPTED, S.CANCELLED),
    (S.PLANNING, S.RUNNING), (S.PLANNING, S.PAUSED), (S.PLANNING, S.BLOCKED),
    (S.PLANNING, S.FAILED), (S.PLANNING, S.CANCELLED),
    (S.RUNNING, S.AWAITING_APPROVAL), (S.RUNNING, S.PAUSED), (S.RUNNING, S.BLOCKED),
    (S.RUNNING, S.COMPLETED), (S.RUNNING, S.FAILED), (S.RUNNING, S.CANCELLED),
    (S.AWAITING_APPROVAL, S.RUNNING), (S.AWAITING_APPROVAL, S.PAUSED),
    (S.AWAITING_APPROVAL, S.BLOCKED), (S.AWAITING_APPROVAL, S.FAILED),
    (S.AWAITING_APPROVAL, S.CANCELLED),
    (S.PAUSED, S.PLANNING), (S.PAUSED, S.RUNNING), (S.PAUSED, S.BLOCKED),
    (S.PAUSED, S.FAILED), (S.PAUSED, S.CANCELLED),
    (S.PAUSED, S.ACCEPTED),  # contract 0.5.0, D-55
    (S.BLOCKED, S.PLANNING), (S.BLOCKED, S.RUNNING), (S.BLOCKED, S.PAUSED),
    (S.BLOCKED, S.FAILED), (S.BLOCKED, S.CANCELLED),
    # contract 0.3.0, Q-70 (Q-8): hard spend cap reached (restrictive)
    (S.PLANNING, S.PAUSED_BUDGET), (S.RUNNING, S.PAUSED_BUDGET),
    (S.PAUSED_BUDGET, S.PLANNING), (S.PAUSED_BUDGET, S.RUNNING), (S.PAUSED_BUDGET, S.CANCELLED),
}


def test_status_values_match_ddl_check_constraint() -> None:
    assert [s.value for s in GoalStatus] == [
        "accepted", "planning", "running", "awaiting_approval",
        "paused", "paused_budget", "blocked", "completed", "failed", "cancelled",
    ]


@pytest.mark.parametrize(("src", "dst"), list(itertools.product(GoalStatus, GoalStatus)))
def test_full_transition_matrix(src: GoalStatus, dst: GoalStatus) -> None:
    assert can_transition(src, dst) is ((src, dst) in ALLOWED)
    assert can_transition(src.value, dst.value) is ((src, dst) in ALLOWED)


def test_table_matches_documented_matrix() -> None:
    table = {(a, b) for a, targets in GOAL_TRANSITIONS.items() for b in targets}
    assert table == ALLOWED
    assert set(GOAL_TRANSITIONS) == set(GoalStatus)


def test_terminal_states_are_absorbing() -> None:
    for terminal in TERMINAL_GOAL_STATUSES:
        assert not GOAL_TRANSITIONS[terminal]


def test_no_self_transitions() -> None:
    assert not any(can_transition(s, s) for s in GoalStatus)


@pytest.mark.parametrize(
    ("src", "dst"),
    [
        (S.ACCEPTED, S.RUNNING),  # cannot skip planning
        (S.ACCEPTED, S.COMPLETED),
        (S.AWAITING_APPROVAL, S.COMPLETED),  # restrictive interpretation
        (S.PAUSED, S.COMPLETED),
        (S.BLOCKED, S.COMPLETED),
        (S.COMPLETED, S.RUNNING),
        (S.CANCELLED, S.ACCEPTED),
        (S.FAILED, S.PLANNING),
        # paused_budget: never straight to completed; only planning/running enter it
        (S.PAUSED_BUDGET, S.COMPLETED),
        (S.PAUSED_BUDGET, S.FAILED),
        (S.PAUSED_BUDGET, S.PAUSED),
        (S.PAUSED_BUDGET, S.BLOCKED),
        (S.PAUSED_BUDGET, S.AWAITING_APPROVAL),
        (S.PAUSED_BUDGET, S.ACCEPTED),
        (S.ACCEPTED, S.PAUSED_BUDGET),
        (S.AWAITING_APPROVAL, S.PAUSED_BUDGET),
        (S.PAUSED, S.PAUSED_BUDGET),
        (S.BLOCKED, S.PAUSED_BUDGET),
        (S.COMPLETED, S.PAUSED_BUDGET),
        (S.CANCELLED, S.PAUSED_BUDGET),
    ],
)
def test_forbidden_examples(src: GoalStatus, dst: GoalStatus) -> None:
    assert not can_transition(src, dst)


@pytest.mark.parametrize(
    ("src", "dst"),
    [("accepted", "bogus"), ("bogus", "planning"), ("ACCEPTED", "planning"), (None, "planning"), (1, 2)],
)
def test_unknown_states_denied(src: Any, dst: Any) -> None:
    assert can_transition(src, dst) is False


def test_transition_table_is_immutable() -> None:
    with pytest.raises(TypeError):
        GOAL_TRANSITIONS[S.COMPLETED] = frozenset({S.RUNNING})  # type: ignore[index]


def test_paused_budget_rules() -> None:
    assert S.PAUSED_BUDGET.value == "paused_budget"
    assert S.PAUSED_BUDGET not in TERMINAL_GOAL_STATUSES
    entries = {src for src, targets in GOAL_TRANSITIONS.items() if S.PAUSED_BUDGET in targets}
    assert entries == {S.PLANNING, S.RUNNING}
    assert GOAL_TRANSITIONS[S.PAUSED_BUDGET] == frozenset({S.PLANNING, S.RUNNING, S.CANCELLED})
    # completed is still reachable only from running
    assert {src for src, targets in GOAL_TRANSITIONS.items() if S.COMPLETED in targets} == {S.RUNNING}


@pytest.mark.parametrize("value", ["PAUSED_BUDGET", "paused-budget", "paused_budget ", "budget_paused"])
def test_paused_budget_spelling_is_exact(value: str) -> None:
    assert not can_transition("running", value)
    assert not can_transition(value, "running")


# ---- paused_budget exits (owner Q-86 (Q-12) 0.3.1; §8.5 / SR-16 / SR-17, 0.3.2) --------------

T0 = datetime(2026, 12, 12, 7, 0, tzinfo=UTC)
JUST_BEFORE = T0 + PAUSED_BUDGET_AUTO_CANCEL_AFTER - timedelta(microseconds=1)
AT_7_DAYS = T0 + PAUSED_BUDGET_AUTO_CANCEL_AFTER
R = PausedBudgetExitReason
INVALID = PausedBudgetAlert.INVALID_PREVIOUS_STATE


def test_auto_cancel_constant_is_seven_days() -> None:
    assert timedelta(days=7) == PAUSED_BUDGET_AUTO_CANCEL_AFTER
    assert isinstance(PAUSED_BUDGET_AUTO_CANCEL_AFTER, timedelta)
    assert frozenset({S.PLANNING, S.RUNNING}) == PAUSED_BUDGET_RESUMABLE_STATES


def test_static_table_has_no_other_exit_from_paused_budget() -> None:
    # Q-86 (Q-12): only resume (to planning / running) or cancel. Never failed/paused/blocked/completed.
    assert GOAL_TRANSITIONS[S.PAUSED_BUDGET] == PAUSED_BUDGET_RESUMABLE_STATES | {S.CANCELLED}
    # The entries into paused_budget are exactly the resumable states, so
    # resume_target is total over every legal previous state.
    entries = {src for src, targets in GOAL_TRANSITIONS.items() if S.PAUSED_BUDGET in targets}
    assert entries == PAUSED_BUDGET_RESUMABLE_STATES


@pytest.mark.parametrize("prev", [S.PLANNING, S.RUNNING, "planning", "running"])
def test_resume_target_is_the_previous_state(prev: Any) -> None:
    assert resume_target(prev) is GoalStatus(prev)


@pytest.mark.parametrize(
    "prev",
    [S.ACCEPTED, S.AWAITING_APPROVAL, S.PAUSED, S.PAUSED_BUDGET, S.BLOCKED, S.COMPLETED, S.FAILED,
     S.CANCELLED, "RUNNING", "Planning", "running ", "", "bogus", None, 1, b"running"],
)
def test_resume_target_rejects_anything_else(prev: Any) -> None:
    with pytest.raises(ValueError):
        resume_target(prev)


def _decide(prev: Any, dst: Any, actor: Any, db_now: datetime = T0 + timedelta(hours=1),
            entered_at: datetime = T0) -> PausedBudgetExitDecision:
    decision = decide_paused_budget_exit(prev, dst, actor_type=actor, entered_at=entered_at, db_now=db_now)
    # the bool wrapper always agrees with the structured decision
    assert can_exit_paused_budget(prev, dst, actor_type=actor, entered_at=entered_at, db_now=db_now) is (
        decision.allowed
    )
    return decision


def _exit(prev: Any, dst: Any, actor: Any, db_now: datetime = T0 + timedelta(hours=1)) -> bool:
    return _decide(prev, dst, actor, db_now).allowed


@pytest.mark.parametrize("prev", [S.PLANNING, S.RUNNING])
def test_human_resumes_only_to_the_previous_state(prev: GoalStatus) -> None:
    other = S.RUNNING if prev is S.PLANNING else S.PLANNING
    d = _decide(prev, prev, ActorType.HUMAN)
    assert (d.allowed, d.reason, d.alert) == (True, R.HUMAN_RESUME, None)
    assert _exit(prev.value, prev.value, "human")
    d = _decide(prev, other, ActorType.HUMAN)
    assert (d.allowed, d.reason, d.alert) == (False, R.NOT_PREVIOUS_STATE, None)  # never the other phase
    # the static table alone would allow it: that is why the decision function exists
    assert can_transition(S.PAUSED_BUDGET, other)


@pytest.mark.parametrize("prev", [S.PLANNING, S.RUNNING])
def test_no_auto_resume(prev: GoalStatus) -> None:
    for db_now in (T0, JUST_BEFORE, AT_7_DAYS, AT_7_DAYS + timedelta(days=30)):
        d = _decide(prev, prev, ActorType.SYSTEM, db_now)
        assert (d.allowed, d.reason) == (False, R.NO_AUTO_RESUME)
        d = _decide(prev, prev, ActorType.AGENT, db_now)
        assert (d.allowed, d.reason) == (False, R.AGENT_NEVER_EXITS)


@pytest.mark.parametrize("prev", [S.PLANNING, S.RUNNING])
def test_cancel_rules(prev: GoalStatus) -> None:
    # human: any time, also long after the auto-cancel is due
    for db_now in (T0, JUST_BEFORE, AT_7_DAYS, AT_7_DAYS + timedelta(days=365)):
        d = _decide(prev, S.CANCELLED, ActorType.HUMAN, db_now)
        assert (d.allowed, d.reason, d.alert) == (True, R.HUMAN_CANCEL, None)
    # system: only the auto-cancel, once 7 x 24 h have elapsed
    assert _decide(prev, S.CANCELLED, ActorType.SYSTEM, T0).reason is R.AUTO_CANCEL_NOT_DUE
    assert not _exit(prev, S.CANCELLED, ActorType.SYSTEM, JUST_BEFORE)
    d = _decide(prev, S.CANCELLED, ActorType.SYSTEM, AT_7_DAYS)
    assert (d.allowed, d.reason, d.alert) == (True, R.SYSTEM_AUTO_CANCEL, None)
    assert _exit(prev, S.CANCELLED, ActorType.SYSTEM, AT_7_DAYS + timedelta(days=1))
    # agent: never
    assert _decide(prev, S.CANCELLED, ActorType.AGENT, AT_7_DAYS).reason is R.AGENT_NEVER_EXITS


# ---- SR-17 (owner §8.5): once the auto-cancel is due, cancel is the only exit -----------

@pytest.mark.parametrize("prev", [S.PLANNING, S.RUNNING])
def test_sr17_resume_refused_once_auto_cancel_is_due(prev: GoalStatus) -> None:
    assert _exit(prev, prev, ActorType.HUMAN, JUST_BEFORE)  # 1 µs before due: resume still allowed
    for db_now in (AT_7_DAYS, AT_7_DAYS + timedelta(microseconds=1), T0 + timedelta(days=30)):
        d = _decide(prev, prev, ActorType.HUMAN, db_now)
        assert (d.allowed, d.reason, d.alert) == (False, R.AUTO_CANCEL_DUE, None)
        # ... and both cancels stay open
        assert _exit(prev, S.CANCELLED, ActorType.HUMAN, db_now)
        assert _exit(prev, S.CANCELLED, ActorType.SYSTEM, db_now)


def test_sr17_due_is_judged_on_db_now_only() -> None:
    # The authoritative time is keyword-only and named db_now; the 0.3.1 ``now=`` is gone,
    # so a call site cannot pass an unnamed (app or caller) clock by position.
    for fn in (decide_paused_budget_exit, can_exit_paused_budget):
        params = inspect.signature(fn).parameters
        assert params["db_now"].kind is inspect.Parameter.KEYWORD_ONLY
        assert "now" not in params
        with pytest.raises(TypeError):
            fn(S.RUNNING, S.RUNNING, actor_type="human", entered_at=T0, now=AT_7_DAYS)  # type: ignore[call-arg]
    params = inspect.signature(paused_budget_auto_cancel_due).parameters
    assert params["db_now"].kind is inspect.Parameter.KEYWORD_ONLY
    assert "now" not in params
    with pytest.raises(TypeError):
        paused_budget_auto_cancel_due(T0, AT_7_DAYS)  # type: ignore[misc]


# ---- Q-86 (Q-12) change (owner §8.5): invalid stored previous state ------------------------------

INVALID_PREVIOUS = [S.ACCEPTED, S.AWAITING_APPROVAL, S.PAUSED, S.PAUSED_BUDGET, S.BLOCKED, S.COMPLETED,
                    S.FAILED, S.CANCELLED, "RUNNING", "Planning", "running ", "", "bogus", None, 1, b"running"]


@pytest.mark.parametrize("prev", INVALID_PREVIOUS)
def test_invalid_previous_state_refuses_resume_allows_cancel_and_alerts(prev: Any) -> None:
    for db_now in (T0, JUST_BEFORE, AT_7_DAYS, AT_7_DAYS + timedelta(days=30)):
        for dst in (S.PLANNING, S.RUNNING):
            d = _decide(prev, dst, ActorType.HUMAN, db_now)
            assert (d.allowed, d.reason, d.alert) == (False, R.INVALID_PREVIOUS_STATE, INVALID)
        # human cancel: at any time
        d = _decide(prev, S.CANCELLED, ActorType.HUMAN, db_now)
        assert (d.allowed, d.reason, d.alert) == (True, R.HUMAN_CANCEL, INVALID)
    # system auto-cancel: once due, exactly as for a valid previous state
    d = _decide(prev, S.CANCELLED, ActorType.SYSTEM, JUST_BEFORE)
    assert (d.allowed, d.reason, d.alert) == (False, R.AUTO_CANCEL_NOT_DUE, INVALID)
    d = _decide(prev, S.CANCELLED, ActorType.SYSTEM, AT_7_DAYS)
    assert (d.allowed, d.reason, d.alert) == (True, R.SYSTEM_AUTO_CANCEL, INVALID)
    # the alert is raised for every actor and target, allowed or not
    for actor in (ActorType.AGENT, ActorType.SYSTEM, "bogus"):
        for dst in (S.PLANNING, S.COMPLETED, "bogus"):
            assert _decide(prev, dst, actor, AT_7_DAYS).alert is INVALID


@pytest.mark.parametrize(
    "dst",
    [S.ACCEPTED, S.AWAITING_APPROVAL, S.PAUSED, S.PAUSED_BUDGET, S.BLOCKED, S.COMPLETED, S.FAILED,
     "CANCELLED", "cancel", "bogus", None],
)
@pytest.mark.parametrize("actor", [ActorType.HUMAN, ActorType.SYSTEM, ActorType.AGENT])
def test_no_other_exit_for_any_actor(dst: Any, actor: ActorType) -> None:
    for prev in (S.PLANNING, S.RUNNING, None):
        d = _decide(prev, dst, actor, AT_7_DAYS)
        assert not d.allowed
        assert d.reason in (R.UNKNOWN_TARGET, R.NOT_AN_EXIT)


class _EqualsEverything(str):
    def __eq__(self, other: object) -> bool:
        return True

    __hash__ = str.__hash__


@pytest.mark.parametrize("actor", ["HUMAN", "Human", "user", "owner", "", None, 1, " human", "system\x00",
                                   _EqualsEverything("x")])
def test_unknown_actor_types_denied(actor: Any) -> None:
    assert _decide(S.RUNNING, S.RUNNING, actor).reason is R.UNKNOWN_ACTOR
    assert _decide(S.RUNNING, S.CANCELLED, actor, AT_7_DAYS).reason is R.UNKNOWN_ACTOR


def test_actor_literals_match_event_actor_type() -> None:
    assert lifecycle_module._HUMAN == ActorType.HUMAN.value
    assert lifecycle_module._SYSTEM == ActorType.SYSTEM.value
    assert lifecycle_module._AGENT == ActorType.AGENT.value
    assert {a.value for a in ActorType} == {"human", "system", "agent"}


# ---- the decision object --------------------------------------------------------------------

def test_decision_has_no_truth_value() -> None:
    # ``if decision:`` would always be true for a plain dataclass, i.e. fail open. It raises instead.
    d = _decide(S.RUNNING, S.COMPLETED, ActorType.HUMAN)
    assert d.allowed is False
    with pytest.raises(TypeError):
        bool(d)
    with pytest.raises(TypeError):
        if d:  # exercising __bool__
            pass


def test_decision_is_frozen_and_consistent() -> None:
    d = _decide(S.RUNNING, S.CANCELLED, ActorType.HUMAN)
    with pytest.raises(AttributeError):
        d.allowed = False  # type: ignore[misc]
    with pytest.raises(ValueError):
        PausedBudgetExitDecision(allowed=True, reason=R.AUTO_CANCEL_DUE)
    with pytest.raises(ValueError):
        PausedBudgetExitDecision(allowed=False, reason=R.HUMAN_CANCEL)
    with pytest.raises(TypeError):
        PausedBudgetExitDecision(allowed=1, reason=R.HUMAN_CANCEL)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        PausedBudgetExitDecision(allowed=True, reason="human_cancel")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        PausedBudgetExitDecision(allowed=True, reason=R.HUMAN_CANCEL, alert="invalid_previous_state")  # type: ignore[arg-type]


def test_reason_and_alert_vocabulary() -> None:
    assert {r.value for r in R} == {
        "human_resume", "human_cancel", "system_auto_cancel", "unknown_target", "not_an_exit",
        "unknown_actor", "agent_never_exits", "no_auto_resume", "auto_cancel_not_due",
        "invalid_previous_state", "auto_cancel_due", "not_previous_state",
    }
    assert [a.value for a in PausedBudgetAlert] == ["invalid_previous_state"]


# ---- invariant (owner §8.5): a goal in paused_budget is never permanently stuck ----------

ALL_PREVIOUS: list[Any] = [*GoalStatus, "RUNNING", "Planning", "", "bogus", None, 1]
ZONES = [UTC, ZoneInfo("America/New_York"), ZoneInfo("Asia/Kolkata"), ZoneInfo("Pacific/Chatham"),
         ZoneInfo("Europe/London"), timezone(timedelta(hours=-11, minutes=-30))]
OFFSETS = [timedelta(days=-30), timedelta(microseconds=-1), timedelta(0), timedelta(hours=1),
           PAUSED_BUDGET_AUTO_CANCEL_AFTER - timedelta(microseconds=1), PAUSED_BUDGET_AUTO_CANCEL_AFTER,
           PAUSED_BUDGET_AUTO_CANCEL_AFTER + timedelta(microseconds=1), timedelta(days=400)]


def _time_grid() -> list[tuple[datetime, datetime]]:
    rng = random.Random(20261212)  # fixed seed: reproducible
    entries = [datetime(2026, 3, 5, 12, tzinfo=UTC), datetime(2026, 10, 28, 16, tzinfo=UTC), T0]
    pairs = [(e, e + off) for e in entries for off in OFFSETS]
    for _ in range(300):
        e = datetime(2025, 1, 1, tzinfo=UTC) + timedelta(seconds=rng.randrange(0, 3 * 365 * 86_400))
        pairs.append((e, e + timedelta(seconds=rng.randrange(-40 * 86_400, 40 * 86_400),
                                       microseconds=rng.randrange(0, 1_000_000))))
    # every instant also expressed in a non-UTC zone (including DST zones)
    return [(e.astimezone(rng.choice(ZONES)), n.astimezone(rng.choice(ZONES))) for e, n in pairs]


TIME_GRID = _time_grid()


@pytest.mark.parametrize("prev", ALL_PREVIOUS, ids=repr)
def test_invariant_never_permanently_stuck(prev: Any) -> None:
    for entered_at, db_now in TIME_GRID:
        due = db_now.astimezone(UTC) - entered_at.astimezone(UTC) >= PAUSED_BUDGET_AUTO_CANCEL_AFTER
        assert paused_budget_auto_cancel_due(entered_at, db_now=db_now) is due

        def d(dst: Any, actor: Any, entered_at: datetime = entered_at, db_now: datetime = db_now) -> Any:
            return decide_paused_budget_exit(prev, dst, actor_type=actor, entered_at=entered_at, db_now=db_now)

        # Some exit is always reachable: a human cancel, at any time, whatever the stored state.
        assert d(S.CANCELLED, ActorType.HUMAN).allowed
        # The unattended exit: the system auto-cancel is allowed exactly when due.
        assert d(S.CANCELLED, ActorType.SYSTEM).allowed is due
        # Agents can never exit; there is never an auto-resume.
        for dst in (S.PLANNING, S.RUNNING, S.CANCELLED):
            assert not d(dst, ActorType.AGENT).allowed
            if dst is not S.CANCELLED:
                assert not d(dst, ActorType.SYSTEM).allowed
                # Human resume only to the valid stored state, and only before due (SR-17).
                expected = (not due) and prev in PAUSED_BUDGET_RESUMABLE_STATES and GoalStatus(prev) is dst
                assert d(dst, ActorType.HUMAN).allowed is expected
        # The alert depends only on the stored previous state.
        alert = None if prev in PAUSED_BUDGET_RESUMABLE_STATES and isinstance(prev, str) else INVALID
        assert d(S.CANCELLED, ActorType.HUMAN).alert is alert
        assert d(S.RUNNING, ActorType.AGENT).alert is alert


# ---- SR-16: elapsed time is measured between UTC instants -----------------------------------

NY = ZoneInfo("America/New_York")


def test_sr16_new_york_fall_back_7d_30m_is_due() -> None:
    # Reviewer's case: DST ends 2026-11-01 02:00 EDT -> 01:00 EST. Both values share one tzinfo,
    # so plain subtraction gives the wall-clock 6 d 23 h 30 m. The true elapsed time is 7 d 0 h 30 m.
    entered = datetime(2026, 10, 28, 12, 0, tzinfo=NY)  # 16:00Z (EDT, UTC-4)
    db_now = datetime(2026, 11, 4, 11, 30, tzinfo=NY)  # 16:30Z (EST, UTC-5)
    assert db_now - entered == timedelta(days=6, hours=23, minutes=30)  # the wall-clock trap
    assert db_now.astimezone(UTC) - entered.astimezone(UTC) == timedelta(days=7, minutes=30)
    assert paused_budget_auto_cancel_due(entered, db_now=db_now)
    assert paused_budget_auto_cancel_due(entered.astimezone(UTC), db_now=db_now.astimezone(UTC))
    assert _exit_at(S.RUNNING, S.CANCELLED, ActorType.SYSTEM, entered, db_now)
    assert not _exit_at(S.RUNNING, S.RUNNING, ActorType.HUMAN, entered, db_now)  # SR-17
    # exactly 7 x 24 h after entry, in NY wall-clock terms 11:00 EST
    assert paused_budget_auto_cancel_due(entered, db_now=datetime(2026, 11, 4, 11, 0, tzinfo=NY))
    assert not paused_budget_auto_cancel_due(
        entered, db_now=datetime(2026, 11, 4, 11, 0, tzinfo=NY) - timedelta(microseconds=1)
    )


def test_sr16_new_york_spring_forward_is_not_due_early() -> None:
    # DST starts 2026-03-08 02:00 EST -> 03:00 EDT. Wall-clock says 7 d 0 h 30 m, but only
    # 6 d 23 h 30 m have elapsed: the old code would cancel an hour early (fail open).
    entered = datetime(2026, 3, 5, 12, 0, tzinfo=NY)  # 17:00Z
    db_now = datetime(2026, 3, 12, 12, 30, tzinfo=NY)  # 16:30Z
    assert db_now - entered == timedelta(days=7, minutes=30)  # the wall-clock trap
    assert not paused_budget_auto_cancel_due(entered, db_now=db_now)
    assert not _exit_at(S.RUNNING, S.CANCELLED, ActorType.SYSTEM, entered, db_now)
    assert _exit_at(S.RUNNING, S.RUNNING, ActorType.HUMAN, entered, db_now)


def _exit_at(prev: Any, dst: Any, actor: Any, entered_at: datetime, db_now: datetime) -> bool:
    return _decide(prev, dst, actor, db_now, entered_at).allowed


def test_auto_cancel_due_boundaries() -> None:
    assert not paused_budget_auto_cancel_due(T0, db_now=T0)
    assert not paused_budget_auto_cancel_due(T0, db_now=JUST_BEFORE)
    assert paused_budget_auto_cancel_due(T0, db_now=AT_7_DAYS)
    assert not paused_budget_auto_cancel_due(T0, db_now=T0 - timedelta(days=30))  # clock behind: never due
    # Offsets do not matter: the same instants in IST give the same answer.
    ist = timezone(timedelta(hours=5, minutes=30))
    assert paused_budget_auto_cancel_due(T0.astimezone(ist), db_now=AT_7_DAYS)
    assert not paused_budget_auto_cancel_due(T0, db_now=JUST_BEFORE.astimezone(ist))


@pytest.mark.parametrize(
    ("entered", "db_now"),
    [(datetime(2026, 12, 12), T0), (T0, datetime(2026, 12, 20)), ("2026-12-12T07:00:00Z", T0), (T0, 0),
     (T0, None), (T0, date(2026, 12, 20)), (T0.timestamp(), T0)],
)
def test_auto_cancel_rejects_naive_or_non_datetimes(entered: Any, db_now: Any) -> None:
    with pytest.raises(ValueError):
        paused_budget_auto_cancel_due(entered, db_now=db_now)
    for fn in (decide_paused_budget_exit, can_exit_paused_budget):
        with pytest.raises(ValueError):
            fn(S.RUNNING, S.CANCELLED, actor_type="human", entered_at=entered, db_now=db_now)
