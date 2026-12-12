"""Hard spend caps (owner ruling Q-8, 2026-12-12; S01-ratified §8).

Contract surface ONLY: these constants are documented here so every component
reads one value. **Enforcement ships with the first provider call (S04)**:

- the cost is **reserved before each provider call and reconciled after**;
- caps are **hard and fail closed**: a reservation that would exceed any cap is
  refused, the goal moves to ``GoalStatus.PAUSED_BUDGET``, and new goals get
  ``429 spend_cap_reached`` with ``Retry-After``;
- **changing a cap is an audited owner action**, never a config edit by an
  agent or a model.

All values are integer paise (INR minor units) under the D-22 money rule.
Day / month boundaries (time zone) are an open question for S04 (README Q-13).

Pure module: stdlib only. No I/O.
"""

from __future__ import annotations

from typing import Final

__all__ = [
    "SPEND_CAP_CURRENCY",
    "SPEND_CAP_GLOBAL_MONTH_MINOR",
    "SPEND_CAP_PER_GOAL_MINOR",
    "SPEND_CAP_PER_TENANT_DAY_MINOR",
]

SPEND_CAP_CURRENCY: Final = "INR"

# ₹500 per goal, over the goal's whole life.
SPEND_CAP_PER_GOAL_MINOR: Final = 50_000
# ₹2,000 per tenant per day, across all of the tenant's goals.
SPEND_CAP_PER_TENANT_DAY_MINOR: Final = 200_000
# ₹25,000 per month, across all tenants (global).
SPEND_CAP_GLOBAL_MONTH_MINOR: Final = 2_500_000
