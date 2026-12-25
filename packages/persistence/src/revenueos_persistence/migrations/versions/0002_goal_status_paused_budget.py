"""Q-70 (Q-8): add ``paused_budget`` to the goals.status CHECK (contracts v0.3.0 ``GoalStatus``).

Revision ID: 0002_paused_budget
Revises: 0001_a07
Create Date: 2026-12-12

Only the CHECK constraint ``goals_status_check`` changes. Tables, row level security,
policies, owners and privileges are untouched (no DDL on them), so A-07 holds as in 0001.

Reversible: ``downgrade`` restores the 0001 nine-value CHECK. PostgreSQL validates the
restored constraint against existing rows, so a downgrade with any ``paused_budget`` goal
present fails and the whole migration transaction rolls back (fail closed, no data change).

Frozen snapshot: does not import revenueos_contracts. ``tests/test_schema_contract.py``
asserts ``GOAL_STATUSES`` equals the contract enum.
"""

from __future__ import annotations

from alembic import op

revision = "0002_paused_budget"
down_revision = "0001_a07"
branch_labels = None
depends_on = None

CONSTRAINT = "goals_status_check"

# 0001 values (frozen copy) and the 0002 set (contracts v0.3.0, 10 values).
GOAL_STATUSES_0001 = (
    "accepted",
    "planning",
    "running",
    "awaiting_approval",
    "paused",
    "blocked",
    "completed",
    "failed",
    "cancelled",
)
GOAL_STATUSES = (
    "accepted",
    "planning",
    "running",
    "awaiting_approval",
    "paused",
    "paused_budget",
    "blocked",
    "completed",
    "failed",
    "cancelled",
)


def _in_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def _replace_check(values: tuple[str, ...]) -> None:
    op.execute(f"ALTER TABLE goals DROP CONSTRAINT {CONSTRAINT}")
    op.execute(f"ALTER TABLE goals ADD CONSTRAINT {CONSTRAINT} CHECK (status IN ({_in_list(values)}))")


def upgrade() -> None:
    _replace_check(GOAL_STATUSES)


def downgrade() -> None:
    _replace_check(GOAL_STATUSES_0001)
