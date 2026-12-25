"""Numeric and structural limits shared by the JSON layer and the models.

Pure module: stdlib only, no package imports (it sits below ``_base`` and
``jcs`` to avoid an import cycle).
"""

from __future__ import annotations

from typing import Final

__all__ = ["MAX_JSON_DEPTH", "MAX_SAFE_INTEGER"]

# D-08: maximum nesting depth of any JSON value.
MAX_JSON_DEPTH: Final = 32

# 2**53 - 1: the largest integer an IEEE 754 double represents exactly
# (ECMAScript Number.MAX_SAFE_INTEGER). Contract-wide number rule (S01-ratified
# §8.2): every JSON number is an integer within ±MAX_SAFE_INTEGER. Also the
# money upper bound (D-22).
MAX_SAFE_INTEGER: Final = 9_007_199_254_740_991
