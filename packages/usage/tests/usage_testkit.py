"""A throwaway PostgreSQL at the current migration, and goals, calls and counters for the tests of the ledger.

The stack is the repository's compose file plus the gate override (pinned image, data in memory), with its own project
name, a free loopback port and random passwords. The code under test connects as the app role. The agent role claims and
finishes calls, as in the real system. The owner role only makes tenants and moves stored times into the past.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import threading
import uuid
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

from sqlalchemy import Connection, create_engine, pool, text

from revenueos_contracts import SPEND_WINDOW_TZ, GoalRef, SpendWindow, window_start_utc
from revenueos_persistence import new_id, tenant_transaction
from revenueos_persistence.dsn import to_sqlalchemy_url
from revenueos_persistence.effect_guard import LockedGoal, lock_goal_for_effect
from revenueos_persistence.goal_writes import change_status
from revenueos_usage import RunContract, reserve, settle

REPO = Path(__file__).resolve().parents[3]
LOCAL = REPO / "infra" / "local"
sys.path.append(str(LOCAL))
from free_test_port import free_test_ports  # noqa: E402  (shared with the scripts; path set just above)
TEST_DB = "revenueos_test"
ROLES = {"owner": "revenueos_owner", "app": "revenueos_app", "agent": "revenueos_agent"}
SECRETS = {
    "bootstrap": "POSTGRES_SUPERUSER_PASSWORD", "owner": "REVENUEOS_OWNER_PASSWORD", "app": "REVENUEOS_APP_PASSWORD",
    "relay": "REVENUEOS_RELAY_PASSWORD", "purge": "REVENUEOS_PURGE_PASSWORD", "monitor": "REVENUEOS_MONITOR_PASSWORD",
    "agent": "REVENUEOS_AGENT_PASSWORD",
}  # fmt: skip

TZ = SPEND_WINDOW_TZ


class Limited(NamedTuple):
    """What ``remaining`` needs of a goal."""

    tenant_id: uuid.UUID
    goal_id: uuid.UUID
    max_model_spend_minor: int


EST = 410
HIGH = 2**53 - 1  # a customer's limit that limits nothing
PLAN = RunContract("revenue_director", "director@1", "mock-1", "prompt@1", "0a" * 32, ("goal.read",))
TASK = RunContract("research", "research@1", "mock-1", "prompt@1", "0a" * 32, ("goal.read", "evidence.read"))
NOON = datetime(2026, 12, 27, 6, 30, tzinfo=UTC)  # 12:00 in India


def clean_env() -> dict[str, str]:
    """The caller's environment without this project's settings, which may name another stack."""
    return {k: v for k, v in os.environ.items() if not k.startswith(("REVENUEOS_", "COMPOSE_", "POSTGRES_"))}


def day_of(now: datetime) -> datetime:
    return window_start_utc(now, TZ, SpendWindow.DAY)


def month_of(now: datetime) -> datetime:
    return window_start_utc(now, TZ, SpendWindow.MONTH)


class Stack:
    def __init__(self, work: Path) -> None:
        (self.port,) = free_test_ports(1)
        self.project = f"revenueos-s04a4-{uuid.uuid4().hex[:10]}"
        self.pw = {name: secrets.token_hex(16) for name in SECRETS}
        self.agent_slots = threading.Semaphore(4)  # the role may have 5 connections (S04-ratified §2.1)
        self.env_file = work / "stack.env"
        lines = {
            "REVENUEOS_ENV": "local", "POSTGRES_HOST_PORT": "1", "REVENUEOS_GATE_PG_PORT": str(self.port),
            "POSTGRES_SUPERUSER": "s04a4_bootstrap", "REVENUEOS_OWNER_USER": ROLES["owner"],
            "REVENUEOS_APP_USER": ROLES["app"], "REVENUEOS_DB": "revenueos", "REVENUEOS_TEST_DB": TEST_DB,
        } | {SECRETS[name]: self.pw[name] for name in ("bootstrap", "owner", "app")}  # fmt: skip
        self.env_file.touch(mode=0o600)
        self.env_file.write_text("".join(f"{k}={v}\n" for k, v in lines.items()))
        self.owner, self.app, self.agent = (
            create_engine(to_sqlalchemy_url(self.dsn(name)), poolclass=pool.NullPool) for name in ROLES
        )

    def dsn(self, name: str) -> str:
        return f"postgresql://{ROLES[name]}:{self.pw[name]}@127.0.0.1:{self.port}/{TEST_DB}"

    def compose(self, *args: str) -> None:
        files = ("-f", str(LOCAL / "docker-compose.yml"), "-f", str(LOCAL / "docker-compose.gate.yml"))
        r = subprocess.run(
            ["docker", "compose", "-p", self.project, *files, "--env-file", str(self.env_file), *args],
            env=clean_env(), capture_output=True, text=True, timeout=300, check=False,
        )  # fmt: skip
        assert r.returncode == 0, r.stderr[-600:]

    def up(self) -> None:
        self.compose("up", "-d", "--wait", "--wait-timeout", "180", "postgres")
        operator = clean_env() | {
            "REVENUEOS_ENV": "test", "COMPOSE_PROJECT_NAME": self.project,
            "REVENUEOS_COMPOSE_FILE": str(LOCAL / "docker-compose.yml"),
            "REVENUEOS_COMPOSE_ENV_FILE": str(self.env_file), "REVENUEOS_DB": "revenueos",
            "REVENUEOS_TEST_DB": TEST_DB, "REVENUEOS_OPERATOR_DB": TEST_DB,
        } | {SECRETS[name]: self.pw[name] for name in ("relay", "purge", "monitor", "agent")}  # fmt: skip
        migrate = clean_env() | {"REVENUEOS_ENV": "test", "REVENUEOS_MIGRATION_DATABASE_URL": self.dsn("owner")}
        for command, env in (
            *(([str(LOCAL / f"{s}-operator.sh"), "before-migration"], operator) for s in ("s02", "s03", "s04")),
            ([sys.executable, "-m", "revenueos_persistence.cli", "upgrade", "head"], migrate),
        ):
            r = subprocess.run(command, env=env, capture_output=True, text=True, timeout=120, check=False)
            assert r.returncode == 0, r.stderr[-600:]

    def down(self) -> None:
        for engine in (self.owner, self.app, self.agent):
            engine.dispose()
        self.compose("down", "--remove-orphans")  # never --volumes: the compose file names the developer's own ones
        self.env_file.unlink(missing_ok=True)

    # -- making things -----------------------------------------------------------------------------
    def tenant(self) -> uuid.UUID:
        tenant = new_id()
        with tenant_transaction(self.owner, tenant) as c:
            c.execute(
                text("INSERT INTO tenants (id, legal_name, region, status) VALUES (:t, 'Synthetic', 'in-synthetic', 'active')"),
                {"t": tenant},
            )
        return tenant

    def goal(self, tenant: uuid.UUID | None = None, *, limit: int = HIGH) -> GoalRef:
        goal = GoalRef(tenant_id=tenant or self.tenant(), goal_id=new_id())
        with tenant_transaction(self.app, goal.tenant_id) as c:
            c.execute(
                text(
                    "INSERT INTO goals (id, tenant_id, status, goal_type, industry_pack, requested_by, original_intent,"
                    " goal_spec, max_model_spend_minor, currency, deadline, policy_version) VALUES (:g, :t, 'planning',"
                    " 'research_accounts', 'b2b_technology_services@0.1.0', 'synthetic-1', 'synthetic goal', '{}', :m,"
                    " 'INR', now() + interval '30 days', 'policy@0.0.0-s01')"
                ),
                ids(goal) | {"m": limit},
            )
        return goal

    def set_counters(self, tenant: uuid.UUID, *, day: int | None = None, month: int | None = None, now: datetime = NOON) -> None:
        """What was used so far, as the app role. The tests that count on the month set it first."""
        with tenant_transaction(self.app, tenant) as c:
            if day is not None:
                key = {"t": tenant, "w": day_of(now)}
                c.execute(text("INSERT INTO spend_days (tenant_id, window_start) VALUES (:t, :w) ON CONFLICT DO NOTHING"), key)
                c.execute(text("UPDATE spend_days SET used_minor = :u WHERE tenant_id = :t AND window_start = :w"), key | {"u": day})
            if month is not None:
                key = {"w": month_of(now)}
                c.execute(text("INSERT INTO spend_months (window_start) VALUES (:w) ON CONFLICT DO NOTHING"), key)
                c.execute(text("UPDATE spend_months SET used_minor = :u WHERE window_start = :w"), key | {"u": month})

    def use(self, goal: GoalRef, amount: int) -> None:
        """An old, settled call of another phase that cost ``amount``. The counters are not changed."""
        with tenant_transaction(self.app, goal.tenant_id) as c:
            for sql in (
                "INSERT INTO agent_runs (tenant_id, goal_id, phase, run_no, agent, agent_version, model_id, prompt_revision,"
                " release_hash, rights, estimate_minor, day_start, month_start) SELECT :t, :g, 'task:12:3',"
                " 1, 'research', 'r@1', 'mock-1', 'p@1',"
                " repeat('0a', 32), '{}', :u, :d, :m",
                "INSERT INTO model_calls (tenant_id, goal_id, phase, run_no, claimed_by)"
                " SELECT :t, :g, 'task:12:3', max(run_no), 'settlement' FROM agent_runs WHERE goal_id = :g",
                "INSERT INTO usage_settlements (tenant_id, goal_id, phase, run_no, outcome, reserved_minor, charged_minor)"
                " SELECT :t, :g, 'task:12:3', max(run_no), 'measured', :u, :u FROM agent_runs WHERE goal_id = :g",
            ):
                c.execute(text(sql), ids(goal) | {"u": amount, "d": day_of(NOON), "m": month_of(NOON)})

    # -- the code under test, each in a transaction of its own ---------------------------------------
    def reserve(self, goal: GoalRef, phase: str = "plan", estimate: Any = EST) -> Any:
        """As the activity does it: first the locks of ``effect_guard``."""
        with tenant_transaction(self.app, goal.tenant_id) as c:
            return reserve_on(c, goal, phase, estimate)

    def settle(self, goal: GoalRef) -> Any:
        with tenant_transaction(self.app, goal.tenant_id) as c:
            return settle(c, goal)

    # -- the call, as the agent role -------------------------------------------------------------------
    def claim(self, goal: GoalRef, phase: str = "plan", no: int = 1) -> None:
        with self.agent_slots, tenant_transaction(self.agent, goal.tenant_id) as c:
            c.execute(text(CLAIM), ids(goal) | {"p": phase, "n": no})

    def finish(self, goal: GoalRef, tokens: tuple[int | None, int | None] = (100, 100), outcome: str = "valid",
               phase: str = "plan", no: int = 1) -> int:  # fmt: skip
        with self.agent_slots, tenant_transaction(self.agent, goal.tenant_id) as c:
            return finish_on(c, goal, tokens, outcome, phase, no)

    def age(self, goal: GoalRef, seconds: int) -> None:
        """Moves the goal's state, its runs and its open call into the past, as the owner. The limits stay as they are."""
        with tenant_transaction(self.owner, goal.tenant_id) as c:
            for sql in (
                "UPDATE goals SET status_entered_at = status_entered_at - make_interval(secs => :s) WHERE id = :g",
                "UPDATE agent_runs SET created_at = created_at - make_interval(secs => :s),"
                " expires_at = expires_at - make_interval(secs => :s) WHERE goal_id = :g",
                "UPDATE model_calls SET started_at = started_at - make_interval(secs => :s)"
                " WHERE goal_id = :g AND finished_at IS NULL",
            ):
                c.execute(text(sql), {"g": goal.goal_id, "s": seconds})

    def pause_and_resume(self, goal: GoalRef) -> None:
        """As the command of a person does it: the only writer of a goal, in two transactions."""
        for step in (("planning", "paused", "planning"), ("paused", "planning", None)):
            with tenant_transaction(self.app, goal.tenant_id) as c:
                version = c.execute(text("SELECT row_version FROM goals WHERE id = :g"), ids(goal)).scalar_one()
                assert change_status(c, goal.tenant_id, goal.goal_id, step[0], step[1], version, step[2])

    # -- reading -----------------------------------------------------------------------------------------
    def rows(self, tenant: uuid.UUID, sql: str, **params: Any) -> list[Any]:
        with tenant_transaction(self.app, tenant) as c:
            return [tuple(r) for r in c.execute(text(sql), {"t": tenant} | params)]

    def day(self, tenant: uuid.UUID, now: datetime = NOON) -> int:
        rows = self.rows(tenant, "SELECT used_minor FROM spend_days WHERE window_start = :w", w=day_of(now))
        return int(rows[0][0]) if rows else 0

    def month(self, now: datetime = NOON) -> int:
        rows = self.rows(new_id(), "SELECT used_minor FROM spend_months WHERE window_start = :w", w=month_of(now))
        return int(rows[0][0]) if rows else 0

    def ledger(self, tenant: uuid.UUID, now: datetime = NOON, window: str = "day") -> int:
        """The sum of the ledger: the settled amount of each run, or its estimate."""
        start = day_of(now) if window == "day" else month_of(now)
        ((used,),) = self.rows(
            tenant,
            "SELECT CAST(coalesce(sum(coalesce(charged_minor, estimate_minor)), 0) AS bigint) FROM agent_runs"
            " LEFT JOIN usage_settlements USING (tenant_id, goal_id, phase, run_no)"
            f" WHERE {window}_start = :w",
            w=start,
        )
        return int(used)

    def settlements(self, goal: GoalRef) -> list[tuple[str, int, str, int]]:
        return self.rows(
            goal.tenant_id,
            "SELECT phase, run_no, outcome, charged_minor FROM usage_settlements WHERE goal_id = :g ORDER BY phase, run_no",
            g=goal.goal_id,
        )

    def image(self, goal: GoalRef) -> list[Any]:
        """Everything that the ledger could change for this goal, and the goal itself."""
        tables = ("goals", "agent_runs", "model_calls", "usage_settlements", "domain_events", "spend_days")
        found = [self.rows(goal.tenant_id, f"SELECT x::text FROM {t} x ORDER BY 1") for t in tables]
        return [*found, self.month()]


CLAIM = "INSERT INTO model_calls (tenant_id, goal_id, phase, run_no, claimed_by) VALUES (:t, :g, :p, :n, 'agent')"


def ids(goal: GoalRef) -> dict[str, Any]:
    return {"t": goal.tenant_id, "g": goal.goal_id}


def reserve_on(c: Connection, goal: GoalRef, phase: str = "plan", estimate: Any = EST, tz: str = TZ) -> Any:
    locked = lock_goal_for_effect(c, goal.tenant_id, goal.goal_id)
    assert isinstance(locked, LockedGoal)
    return reserve(c, locked, phase, estimate, contract=PLAN if phase == "plan" else TASK, tz=tz)


def finish_on(c: Connection, goal: GoalRef, tokens: tuple[int | None, int | None], outcome: str, phase: str, no: int) -> int:
    sql = (
        "UPDATE model_calls SET finished_at = clock_timestamp(), outcome = :o, refusal_code = :r, tokens_in = :i,"
        " tokens_out = :x, answer = CAST(:a AS jsonb) WHERE tenant_id = :t AND goal_id = :g AND phase = :p AND run_no = :n"
    )
    extra = {"r": "schema" if outcome == "invalid" else None, "a": "{}" if outcome == "valid" else None}
    found = c.execute(text(sql), ids(goal) | {"p": phase, "n": no, "o": outcome, "i": tokens[0], "x": tokens[1]} | extra)
    return int(found.rowcount)


def together(jobs: Sequence[Callable[[], Any]]) -> list[Any]:
    """All jobs at once, each in a thread, behind one barrier. An exception is an answer too."""
    barrier = threading.Barrier(len(jobs))

    def run(job: Callable[[], Any]) -> Any:
        barrier.wait(30)
        try:
            return job()
        except Exception as e:  # noqa: BLE001 - the test looks at it
            return e

    with ThreadPoolExecutor(len(jobs)) as threads:
        return list(threads.map(run, jobs))
