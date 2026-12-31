"""What a call is charged, without a database; and that no float can get into the ledger."""

from __future__ import annotations

import ast
import random
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from usage_testkit import EST

from revenueos_contracts import (
    MAX_PLAUSIBLE_TOKENS_IN,
    MAX_PLAUSIBLE_TOKENS_OUT,
    MODEL_CALL_ESTIMATE_MINOR,
)
from revenueos_usage import ledger

IN, OUT = MAX_PLAUSIBLE_TOKENS_IN, MAX_PLAUSIBLE_TOKENS_OUT


@pytest.mark.parametrize(
    ("finished", "outcome", "tokens", "expected"),
    [
        # nobody knows what it cost: the full estimate
        (False, None, (None, None), ("unknown", EST)),
        (True, "valid", (None, None), ("unknown", EST)),
        (True, "valid", (None, 5), ("unknown", EST)),
        (True, "valid", (5, None), ("unknown", EST)),
        (True, "valid", (-1, 5), ("unknown", EST)),
        (True, "valid", (5, 1.0), ("unknown", EST)),
        (True, "valid", (True, 5), ("unknown", EST)),
        (True, "valid", (IN + 1, 0), ("unknown", EST)),
        (True, "valid", (0, OUT + 1), ("unknown", EST)),
        (True, "invalid", (2**53 - 1, 2**53 - 1), ("unknown", EST)),
        # stopped: the full estimate, whatever was counted
        (True, "stopped", (None, None), ("stopped", EST)),
        (True, "stopped", (0, 0), ("stopped", EST)),
        (True, "stopped", (IN, OUT), ("stopped", EST)),
        # measured, rounded up
        (True, "valid", (IN, OUT), ("measured", EST)),
        (True, "valid", (1, 0), ("measured", 1)),
        (True, "valid", (100, 100), ("measured", 5)),
        (True, "valid", (100, 101), ("measured", 6)),
        (True, "invalid", (0, 0), ("measured", 0)),
    ],
)
def test_charge(finished: bool, outcome: str | None, tokens: tuple[Any, Any], expected: tuple[str, int]) -> None:
    call = SimpleNamespace(finished=finished, outcome=outcome, tokens_in=tokens[0], tokens_out=tokens[1])
    found, charged = ledger._charge(call, EST)
    assert (found.value, charged, type(charged)) == (*expected, int)


def test_more_than_was_reserved_is_charged_in_full() -> None:
    """Cannot happen while the largest counts cost the estimate. It guards a change of prices or bounds."""
    call = SimpleNamespace(finished=True, outcome="valid", tokens_in=IN, tokens_out=OUT)
    assert ledger._charge(call, EST) == ("measured", EST)
    assert ledger._charge(call, EST - 1) == ("overrun", EST)


def test_no_reported_count_costs_more_than_the_reservation() -> None:
    """SR-143. The corners, every step of one count at the highest other one, and 20,000 random pairs."""
    dice = random.Random(143)
    edges = [None, -1, 0, 1, IN - 1, IN, IN + 1, OUT - 1, OUT, OUT + 1, 4096, 4097, 16_384, 2**31, 2**53 - 1, 2**53, 2**63]
    pairs = [(i, o) for i in edges for o in edges]
    pairs += [(IN, o) for o in range(OUT + 50)] + [(i, OUT) for i in range(IN + 50)]
    pairs += [(dice.randrange(IN * 2), dice.randrange(OUT * 2)) for _ in range(20_000)]
    highest = 0
    for tokens_in, tokens_out in pairs:
        call = SimpleNamespace(finished=True, outcome="valid", tokens_in=tokens_in, tokens_out=tokens_out)
        outcome, charged = ledger._charge(call, MODEL_CALL_ESTIMATE_MINOR)
        assert 0 <= charged <= MODEL_CALL_ESTIMATE_MINOR, (tokens_in, tokens_out)
        assert outcome in ("measured", "unknown")
        highest = max(highest, charged if outcome == "measured" else 0)
    assert highest == MODEL_CALL_ESTIMATE_MINOR  # the largest plausible call costs exactly the estimate


def test_the_estimate_of_the_tests_is_the_real_one() -> None:
    assert MODEL_CALL_ESTIMATE_MINOR == EST


def test_no_float_in_the_source() -> None:
    """No float literal, no ``/`` and no name of a number type that is not exact."""
    files = sorted(Path(ledger.__file__).parent.glob("*.py"))
    assert len(files) >= 2
    for file in files:
        for node in ast.walk(ast.parse(file.read_text())):
            assert not (isinstance(node, ast.Constant) and isinstance(node.value, float)), (file, node.lineno)
            assert not isinstance(node, ast.Div), file
            assert not (isinstance(node, ast.Name) and node.id in {"float", "Decimal", "round"}), (file, node.lineno)
