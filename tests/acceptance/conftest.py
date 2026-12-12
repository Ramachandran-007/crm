"""Fixtures shared by tests/acceptance (black-box HTTP + read-only DB)."""

from __future__ import annotations

import pytest

from revenueos_testlib import Api, CreatedGoal, Db, create_goal


@pytest.fixture
def goal_a(api_a: Api, db: Db) -> CreatedGoal:
    return create_goal(api_a, db)


@pytest.fixture
def goal_b(api_b: Api, db: Db) -> CreatedGoal:
    return create_goal(api_b, db)
