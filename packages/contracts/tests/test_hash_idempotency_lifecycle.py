from __future__ import annotations

import itertools
import json
import random
from typing import Any

import pytest

from revenueos_contracts import (
    GOAL_TRANSITIONS,
    TERMINAL_GOAL_STATUSES,
    GoalStatus,
    InvalidIdempotencyKeyError,
    can_transition,
    canonical_json,
    canonical_request_hash,
    is_valid_idempotency_key,
    validate_idempotency_key,
)

# ---- canonical_request_hash -------------------------------------------------

# Golden vectors computed independently with: printf '%s' '<json>' | sha256sum
GOLDEN = [
    ({"b": 1, "a": "é"}, '{"a":"é","b":1}',
     "aa58fba8483623bed37c1b02edfccbdd9a53123837c20bfa4cb4049993a2872e"),
    ({"c": {"d": "ü"}, "b": [True, None, "x"], "a": 1}, '{"a":1,"b":[true,null,"x"],"c":{"d":"ü"}}',
     "2e26b01d7e1f4258d7acaf1adaae008cad1d4b5556aa7693c87e467b8d070f04"),
]


@pytest.mark.parametrize(("body", "text", "digest"), GOLDEN)
def test_golden_vectors(body: dict[str, Any], text: str, digest: str) -> None:
    assert canonical_json(body) == text
    assert canonical_request_hash(body) == digest


def _shuffled(value: Any, rng: random.Random) -> Any:
    if isinstance(value, dict):
        items = list(value.items())
        rng.shuffle(items)
        return {k: _shuffled(v, rng) for k, v in items}
    if isinstance(value, list):
        return [_shuffled(v, rng) for v in value]
    return value


def test_key_order_independence(valid_goal: dict[str, Any]) -> None:
    expected = canonical_request_hash(valid_goal)
    rng = random.Random(1234)
    for _ in range(50):
        assert canonical_request_hash(_shuffled(valid_goal, rng)) == expected


def test_whitespace_in_raw_json_does_not_matter(valid_goal: dict[str, Any]) -> None:
    compact = json.loads(json.dumps(valid_goal, separators=(",", ":")))
    pretty = json.loads(json.dumps(valid_goal, indent=4))
    assert canonical_request_hash(compact) == canonical_request_hash(pretty)


def test_hash_is_deterministic_and_hex(valid_goal: dict[str, Any]) -> None:
    digests = {canonical_request_hash(valid_goal) for _ in range(10)}
    assert len(digests) == 1
    (digest,) = digests
    assert len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.__setitem__("intent", d["intent"] + " "),
        lambda d: d["execution"].__setitem__("max_research_sources", 101),
        lambda d: d["execution"].__setitem__("deadline", "2026-12-31T13:00:00+00:00"),  # same instant, different text
        lambda d: d["success"].__setitem__("verified_meetings", 5.0),  # int vs float differ
        lambda d: d["target"].__setitem__("region", "Tamil Nadu, India".upper()),
        lambda d: d.__setitem__("extra", None),
    ],
)
def test_any_body_change_changes_hash(valid_goal: dict[str, Any], mutate: Any) -> None:
    before = canonical_request_hash(valid_goal)
    mutate(valid_goal)
    assert canonical_request_hash(valid_goal) != before


def test_list_order_is_significant() -> None:
    assert canonical_request_hash({"a": [1, 2]}) != canonical_request_hash({"a": [2, 1]})


def test_non_ascii_is_utf8_not_escaped() -> None:
    assert canonical_json({"k": "தமிழ்"}) == '{"k":"தமிழ்"}'


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_nan_and_infinity_rejected(bad: float) -> None:
    with pytest.raises(ValueError):
        canonical_request_hash({"x": bad})


@pytest.mark.parametrize("bad", [[1, 2], "string", None, 5])
def test_non_object_rejected(bad: Any) -> None:
    with pytest.raises(TypeError):
        canonical_request_hash(bad)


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
}


def test_status_values_match_ddl_check_constraint() -> None:
    assert [s.value for s in GoalStatus] == [
        "accepted", "planning", "running", "awaiting_approval",
        "paused", "blocked", "completed", "failed", "cancelled",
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
