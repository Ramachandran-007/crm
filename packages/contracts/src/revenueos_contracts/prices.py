"""Price of a model call (contract 0.6.0; ``S04_PLANNER_DESIGN.md`` §5.2, §5.4; D-22).

Rates are decimal strings, amounts are whole paise, rounded **up**. No float is involved.
Only the mock's prices exist (D-62). ``MODEL_CALL_ESTIMATE_MINOR`` is what every call reserves.
It comes from the bounds of ``agent_limits``, never from a request or a model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Final

from ._limits import MAX_SAFE_INTEGER
from .agent_limits import MAX_PLAUSIBLE_TOKENS_IN, MAX_PLAUSIBLE_TOKENS_OUT

__all__ = ["MOCK_PRICES", "MODEL_CALL_ESTIMATE_MINOR", "PriceTable", "model_cost_minor"]

_RATE = re.compile(r"(0|[1-9][0-9]{0,8})(\.[0-9]{1,9})?")


@dataclass(frozen=True, slots=True)
class PriceTable:
    """Paise per 1,000 tokens, as decimal strings above zero."""

    version: str
    input_per_1000_price: str
    output_per_1000_price: str

    def __post_init__(self) -> None:
        for rate in (self.input_per_1000_price, self.output_per_1000_price):
            if not isinstance(rate, str) or _RATE.fullmatch(rate) is None or Fraction(rate) == 0:
                raise ValueError("a rate must be a decimal string above zero")

    def cost_minor(self, tokens_in: int | None, tokens_out: int | None) -> int | None:
        """The cost in paise, rounded up. ``None`` if a count is missing or not a whole number from 0."""
        for count in (tokens_in, tokens_out):
            if type(count) is not int or not 0 <= count <= MAX_SAFE_INTEGER:
                return None
        assert tokens_in is not None and tokens_out is not None  # noqa: S101 - for the type checker
        exact = tokens_in * Fraction(self.input_per_1000_price) + tokens_out * Fraction(self.output_per_1000_price)
        return -int(-exact // 1000)


MOCK_PRICES: Final = PriceTable("mock-prices@0.1.0", input_per_1000_price="10", output_per_1000_price="40")


def model_cost_minor(tokens_in: int | None, tokens_out: int | None) -> int | None:
    """What a finished call costs. ``None``: charge the full estimate, outcome ``unknown`` (§5.4).

    A count that no call can have is ``None`` as well (SR-143). So the result is never above the estimate,
    and a false number of the agent process cannot charge more than was reserved.
    """
    for count, highest in ((tokens_in, MAX_PLAUSIBLE_TOKENS_IN), (tokens_out, MAX_PLAUSIBLE_TOKENS_OUT)):
        if type(count) is int and count > highest:
            return None
    return MOCK_PRICES.cost_minor(tokens_in, tokens_out)


def _estimate() -> int:
    # A token of the mock is one byte, so the bytes are the largest possible number of tokens.
    cost = model_cost_minor(MAX_PLAUSIBLE_TOKENS_IN, MAX_PLAUSIBLE_TOKENS_OUT)
    if cost is None:
        raise ValueError("the bounds of a call have no price")
    return cost


# The same for every agent type in S04, because the bounds are the same: 410 paise.
MODEL_CALL_ESTIMATE_MINOR: Final = _estimate()
