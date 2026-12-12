from __future__ import annotations

import itertools
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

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
    can_exit_paused_budget,
    can_transition,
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
    (S.BLOCKED, S.PLANNING), (S.BLOCKED, S.RUNNING), (S.BLOCKED, S.PAUSED),
    (S.BLOCKED, S.FAILED), (S.BLOCKED, S.CANCELLED),
    # contract 0.3.0, Q-8: hard spend cap reached (restrictive)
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


# ---- paused_budget exits (owner Q-12, contract 0.3.1) -------------------------

T0 = datetime(2026, 12, 12, 7, 0, tzinfo=UTC)
JUST_BEFORE = T0 + PAUSED_BUDGET_AUTO_CANCEL_AFTER - timedelta(microseconds=1)
AT_7_DAYS = T0 + PAUSED_BUDGET_AUTO_CANCEL_AFTER


def test_auto_cancel_constant_is_seven_days() -> None:
    assert timedelta(days=7) == PAUSED_BUDGET_AUTO_CANCEL_AFTER
    assert isinstance(PAUSED_BUDGET_AUTO_CANCEL_AFTER, timedelta)
    assert frozenset({S.PLANNING, S.RUNNING}) == PAUSED_BUDGET_RESUMABLE_STATES


def test_static_table_has_no_other_exit_from_paused_budget() -> None:
    # Q-12: only resume (to planning / running) or cancel. Never failed/paused/blocked/completed.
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


def _exit(prev: Any, dst: Any, actor: Any, now: datetime = T0 + timedelta(hours=1)) -> bool:
    return can_exit_paused_budget(prev, dst, actor_type=actor, entered_at=T0, now=now)


@pytest.mark.parametrize("prev", [S.PLANNING, S.RUNNING])
def test_human_resumes_only_to_the_previous_state(prev: GoalStatus) -> None:
    other = S.RUNNING if prev is S.PLANNING else S.PLANNING
    assert _exit(prev, prev, ActorType.HUMAN)
    assert _exit(prev.value, prev.value, "human")
    assert not _exit(prev, other, ActorType.HUMAN)  # never the other phase
    # the static table alone would allow it: that is why can_exit_paused_budget exists
    assert can_transition(S.PAUSED_BUDGET, other)


@pytest.mark.parametrize("prev", [S.PLANNING, S.RUNNING])
def test_no_auto_resume(prev: GoalStatus) -> None:
    for actor in (ActorType.SYSTEM, ActorType.AGENT):
        for now in (T0, JUST_BEFORE, AT_7_DAYS, AT_7_DAYS + timedelta(days=30)):
            assert not _exit(prev, prev, actor, now)


@pytest.mark.parametrize("prev", [S.PLANNING, S.RUNNING])
def test_cancel_rules(prev: GoalStatus) -> None:
    # human: any time
    assert _exit(prev, S.CANCELLED, ActorType.HUMAN, T0)
    # system: only the auto-cancel, once 7 days have elapsed
    assert not _exit(prev, S.CANCELLED, ActorType.SYSTEM, T0)
    assert not _exit(prev, S.CANCELLED, ActorType.SYSTEM, JUST_BEFORE)
    assert _exit(prev, S.CANCELLED, ActorType.SYSTEM, AT_7_DAYS)
    assert _exit(prev, S.CANCELLED, ActorType.SYSTEM, AT_7_DAYS + timedelta(days=1))
    # agent: never
    assert not _exit(prev, S.CANCELLED, ActorType.AGENT, AT_7_DAYS)


@pytest.mark.parametrize(
    "dst",
    [S.ACCEPTED, S.AWAITING_APPROVAL, S.PAUSED, S.PAUSED_BUDGET, S.BLOCKED, S.COMPLETED, S.FAILED,
     "CANCELLED", "cancel", "bogus", None],
)
@pytest.mark.parametrize("actor", [ActorType.HUMAN, ActorType.SYSTEM, ActorType.AGENT])
def test_no_other_exit_for_any_actor(dst: Any, actor: ActorType) -> None:
    for prev in (S.PLANNING, S.RUNNING):
        assert not _exit(prev, dst, actor, AT_7_DAYS)


@pytest.mark.parametrize("prev", [S.ACCEPTED, S.PAUSED, S.BLOCKED, S.PAUSED_BUDGET, "bogus", None])
def test_exit_requires_a_legal_previous_state(prev: Any) -> None:
    # An impossible previous state means corrupted data: deny even a cancel.
    for dst in (S.PLANNING, S.RUNNING, S.CANCELLED):
        assert not _exit(prev, dst, ActorType.HUMAN)
        assert not _exit(prev, dst, ActorType.SYSTEM, AT_7_DAYS)


@pytest.mark.parametrize("actor", ["HUMAN", "Human", "user", "owner", "", None, 1])
def test_unknown_actor_types_denied(actor: Any) -> None:
    assert not _exit(S.RUNNING, S.RUNNING, actor)
    assert not _exit(S.RUNNING, S.CANCELLED, actor, AT_7_DAYS)


def test_actor_literals_match_event_actor_type() -> None:
    assert lifecycle_module._HUMAN == ActorType.HUMAN.value
    assert lifecycle_module._SYSTEM == ActorType.SYSTEM.value


def test_auto_cancel_due_boundaries() -> None:
    assert not paused_budget_auto_cancel_due(T0, T0)
    assert not paused_budget_auto_cancel_due(T0, JUST_BEFORE)
    assert paused_budget_auto_cancel_due(T0, AT_7_DAYS)
    assert not paused_budget_auto_cancel_due(T0, T0 - timedelta(days=30))  # clock behind: never due
    # Offsets do not matter: the same instants in IST give the same answer.
    ist = timezone(timedelta(hours=5, minutes=30))
    assert paused_budget_auto_cancel_due(T0.astimezone(ist), AT_7_DAYS)
    assert not paused_budget_auto_cancel_due(T0, JUST_BEFORE.astimezone(ist))


@pytest.mark.parametrize(
    ("entered", "now"),
    [(datetime(2026, 12, 12), T0), (T0, datetime(2026, 12, 20)), ("2026-12-12T07:00:00Z", T0), (T0, 0)],
)
def test_auto_cancel_rejects_naive_or_non_datetimes(entered: Any, now: Any) -> None:
    with pytest.raises(ValueError):
        paused_budget_auto_cancel_due(entered, now)
    with pytest.raises(ValueError):
        can_exit_paused_budget(S.RUNNING, S.CANCELLED, actor_type="human", entered_at=entered, now=now)
