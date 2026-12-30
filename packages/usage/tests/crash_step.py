"""One step of the ledger in a process that kills itself (``test_ledger_db.crash``)."""

from __future__ import annotations

import os
import signal
import sys
from uuid import UUID

from sqlalchemy import create_engine
from usage_testkit import reserve_on

from revenueos_contracts import GoalRef
from revenueos_persistence import tenant_transaction
from revenueos_persistence.dsn import to_sqlalchemy_url
from revenueos_usage import settle


def die() -> None:
    print("at the point", flush=True)
    os.kill(os.getpid(), signal.SIGKILL)


step, when, tenant, goal_id = sys.argv[1:]
goal = GoalRef(tenant_id=UUID(tenant), goal_id=UUID(goal_id))
with tenant_transaction(create_engine(to_sqlalchemy_url(os.environ["CRASH_DSN"])), goal.tenant_id) as conn:
    reserve_on(conn, goal) if step == "reserve" else settle(conn, goal)
    if when == "before_commit":
        die()
die()
