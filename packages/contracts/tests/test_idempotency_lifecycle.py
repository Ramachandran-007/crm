from __future__ import annotations

import itertools
from typing import Any

import pytest

from revenueos_contracts import (
    GOAL_TRANSITIONS,
    IDEMPOTENCY_RETENTION_DAYS,
    TERMINAL_GOAL_STATUSES,
    GoalStatus,
    InvalidIdempotencyKeyError,
    can_transition,
    is_valid_idempotency_key,
    validate_idempotency_key,
)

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
