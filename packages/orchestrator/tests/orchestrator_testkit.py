"""A throwaway PostgreSQL and a real Temporal dev server for the tests of this package, and goals to run on them.

The stack is the repository's compose file plus the gate override (pinned images, data in memory), with its own project
name, free loopback ports and random passwords. Every client has one of the fixed identities, because the histories that
``record_histories.py`` makes here are published.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import subprocess
import sys
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, create_engine, pool, text
from temporalio.client import Client, WorkflowHandle, WorkflowHistory
from temporalio.runtime import Runtime, TelemetryConfig
from temporalio.service import RPCError, RPCStatusCode
from temporalio.testing import ActivityEnvironment
from temporalio.worker import Worker

from revenueos_contracts import (
    GOAL_CHANGED_SIGNAL,
    GOAL_STATE_QUERY,
    GOAL_TASK_QUEUE,
    GOAL_WORKFLOW_TYPE,
    SPEND_WINDOW_TZ,
    ActorType,
    EventEnvelopeV1,
    GoalRef,
    GoalTransitionInput,
    GoalWorkflowState,
    SyntheticStepInput,
    envelope_row,
    goal_workflow_id,
)
from revenueos_orchestrator.activities import GoalActivities
from revenueos_orchestrator.failures import DATA_CONVERTER, FixedErrorInterceptor
from revenueos_orchestrator.goal_workflow import GoalWorkflow
from revenueos_persistence import new_id, tenant_transaction
from revenueos_persistence.dsn import to_sqlalchemy_url
from revenueos_persistence.goal_writes import change_status, write_event
from revenueos_policy import load_release

REPO = Path(__file__).resolve().parents[3]
LOCAL = REPO / "infra" / "local"
sys.path.append(str(LOCAL))
from free_test_port import free_test_ports  # noqa: E402  (shared with the scripts; path set just above)
TEST_DB = "revenueos_test"
OWNER, APP, AGENT = "revenueos_owner", "revenueos_app", "revenueos_agent"
PASSWORDS = {OWNER: "REVENUEOS_OWNER_PASSWORD", APP: "REVENUEOS_APP_PASSWORD", AGENT: "REVENUEOS_AGENT_PASSWORD"}
RELEASE = load_release()
SPEC = {
    "goal_type": "research_accounts", "target": {"industry": "electronics_manufacturing", "region": "Synthetic State"},
    "success": {"qualified_accounts": 5, "verified_meetings": 0},
}  # fmt: skip
SECRETS = ("POSTGRES_SUPERUSER_PASSWORD", "REVENUEOS_OWNER_PASSWORD", "REVENUEOS_APP_PASSWORD", "REVENUEOS_RELAY_PASSWORD",
           "REVENUEOS_PURGE_PASSWORD", "REVENUEOS_MONITOR_PASSWORD", "REVENUEOS_AGENT_PASSWORD")  # fmt: skip
S04_TABLES = ("agent_runs", "model_calls", "usage_settlements", "goal_plans", "tool_calls", "policy_decisions")
# The server suggests to continue as new after so many events (its default is 4096), so that a test can get there.
SUGGEST_AFTER = 200
ENDED = (RPCStatusCode.NOT_FOUND, "workflow execution already completed")
RUNTIME = Runtime(telemetry=TelemetryConfig(logging=None), worker_heartbeat_interval=None, disable_environment_info=True)


def clean_env() -> dict[str, str]:
    """The caller's environment without this project's settings, which may name another stack."""
    return {k: v for k, v in os.environ.items() if not k.startswith(("REVENUEOS_", "COMPOSE_", "POSTGRES_"))}


def not_at_midnight() -> None:
    """The day and the month of the budget end at midnight in India. For a test that sets a counter and then acts on it: if less than
    a minute is left, wait for the new day."""
    now = datetime.now(ZoneInfo(SPEND_WINDOW_TZ))
    left = 86_400 - (now.hour * 3_600 + now.minute * 60 + now.second)
    if left < 60:
        time.sleep(left + 1)


class NoFaults:
    def at(self, point: str, subject: uuid.UUID | None = None) -> None:
        pass


def activities_of(engine: Engine, faults: Any = None, tz: str = SPEND_WINDOW_TZ) -> GoalActivities:
    return GoalActivities(engine, faults or NoFaults(), release=RELEASE, tz=tz)


class Stack:
    def __init__(self, work: Path, suggest_after: int = SUGGEST_AFTER) -> None:
        self.port, temporal_port = free_test_ports(2)
        self.temporal_address = f"127.0.0.1:{temporal_port}"
        self.project = f"revenueos-s03t4-{uuid.uuid4().hex[:10]}"
        self.pw = {name: secrets.token_hex(16) for name in SECRETS}
        self.env_file, self.override = work / "stack.env", work / "temporal.yml"
        lines = {
            "REVENUEOS_ENV": "local",
            "POSTGRES_HOST_PORT": "1",
            "REVENUEOS_GATE_PG_PORT": str(self.port),
            "REVENUEOS_GATE_TEMPORAL_PORT": str(temporal_port),
            "POSTGRES_SUPERUSER": "s03t4_bootstrap",
            "REVENUEOS_OWNER_USER": OWNER,
            "REVENUEOS_APP_USER": APP,
            "REVENUEOS_DB": "revenueos",
            "REVENUEOS_TEST_DB": TEST_DB,
        } | {k: self.pw[k] for k in SECRETS[:3]}
        self.env_file.touch(mode=0o600)
        self.env_file.write_text("".join(f"{k}={v}\n" for k, v in lines.items()))
        # The data in a volume of this project, because the crash tests need it after a stop.
        self.volume = f"{self.project}_data"
        self.started: set[str] = set()
        self.override.write_text(f"""
services:
  temporal:
    command: [server, start-dev, --headless, --ip, 0.0.0.0, --db-filename, /home/temporal/temporal.db, --namespace, default,
              --dynamic-config-value, limit.historyCount.suggestContinueAsNew={suggest_after}]
    tmpfs: !reset []
    volumes: !override ["t4_data:/home/temporal"]
volumes:
  t4_data:
    name: {self.volume}
""")
        self.owner = create_engine(to_sqlalchemy_url(self.dsn(OWNER)), poolclass=pool.NullPool)
        self.app = create_engine(to_sqlalchemy_url(self.dsn(APP)), pool_size=5, max_overflow=0, pool_pre_ping=True)
        self.agent = create_engine(to_sqlalchemy_url(self.dsn(AGENT)), pool_size=4, max_overflow=0, pool_pre_ping=True)

    def wide_engine(self, size: int) -> Engine:
        """For many transactions at once, with every connection open already. The caller disposes of it."""
        wide = create_engine(to_sqlalchemy_url(self.dsn(APP)), pool_size=size, max_overflow=0)
        for connection in [wide.connect() for _ in range(size)]:
            connection.close()
        return wide

    def dsn(self, role: str) -> str:
        return f"postgresql://{role}:{self.pw[PASSWORDS[role]]}@127.0.0.1:{self.port}/{TEST_DB}"

    def compose(self, *args: str) -> str:
        files = [LOCAL / "docker-compose.yml", LOCAL / "docker-compose.gate.yml", self.override]
        r = subprocess.run(
            ["docker", "compose", "-p", self.project, "--profile", "workflow",
             *(a for f in files for a in ("-f", str(f))), "--env-file", str(self.env_file), *args],
            env=clean_env(), capture_output=True, text=True, timeout=300, check=False,
        )  # fmt: skip
        assert r.returncode == 0, r.stderr[-600:]
        return r.stdout

    def up(self) -> None:
        self.compose("up", "-d", "--wait", "--wait-timeout", "180", "postgres", "temporal")
        env = clean_env() | {
            "REVENUEOS_ENV": "test",
            "COMPOSE_PROJECT_NAME": self.project,
            "REVENUEOS_COMPOSE_FILE": str(LOCAL / "docker-compose.yml"),
            "REVENUEOS_COMPOSE_ENV_FILE": str(self.env_file),
            "REVENUEOS_DB": "revenueos",
            "REVENUEOS_TEST_DB": TEST_DB,
            "REVENUEOS_OPERATOR_DB": TEST_DB,
        } | {k: self.pw[k] for k in SECRETS[3:]}
        migrate = clean_env() | {"REVENUEOS_ENV": "test", "REVENUEOS_MIGRATION_DATABASE_URL": self.dsn(OWNER)}
        for command, environment in (
            ([str(LOCAL / "s02-operator.sh"), "before-migration"], env),
            ([str(LOCAL / "s03-operator.sh"), "before-migration"], env),
            ([str(LOCAL / "s04-operator.sh"), "before-migration"], env),
            ([sys.executable, "-m", "revenueos_persistence.cli", "upgrade", "head"], migrate),
        ):
            r = subprocess.run(command, env=environment, capture_output=True, text=True, timeout=120, check=False)
            assert r.returncode == 0, r.stderr[-600:]

    def down(self) -> None:
        self.owner.dispose()
        self.app.dispose()
        self.agent.dispose()
        self.compose("down", "--remove-orphans")  # never --volumes: the compose file names the developer's own ones
        self.remove_volume()
        self.env_file.unlink(missing_ok=True)

    def remove_volume(self) -> None:
        subprocess.run(["docker", "volume", "rm", "--force", self.volume], check=True, capture_output=True, timeout=60)

    # -- goals -----------------------------------------------------------------------------------
    def tenant(self, status: str = "active") -> uuid.UUID:
        tenant = new_id()
        with tenant_transaction(self.owner, tenant) as c:
            c.execute(
                text("INSERT INTO tenants (id, legal_name, region, status) VALUES (:i, 'Synthetic', 'in-synthetic', :s)"),
                {"i": tenant, "s": status},
            )
        return tenant

    def set_tenant(self, tenant: uuid.UUID, status: str) -> None:
        with tenant_transaction(self.owner, tenant) as c:
            c.execute(text("UPDATE tenants SET status = :s WHERE id = :i"), {"i": tenant, "s": status})

    def goal(
        self, tenant: uuid.UUID | None = None, *, deadline: str = "30 days", intent: str = "synthetic goal", limit: int = 50_000,
        roles: list[str] | None = None,
    ) -> GoalRef:
        """A goal in ``accepted`` with its ``goal.created``, as the API writes them. ``deadline`` counts from now."""
        goal = GoalRef(tenant_id=tenant or self.tenant(), goal_id=new_id())
        with tenant_transaction(self.app, goal.tenant_id) as c:
            c.execute(
                text(
                    "INSERT INTO goals (id, tenant_id, status, goal_type, industry_pack, requested_by, original_intent,"
                    " goal_spec, max_model_spend_minor, currency, deadline, policy_version, requested_roles) VALUES (:g, :t,"
                    " 'accepted', 'research_accounts', 'b2b_technology_services@0.1.0', 'synthetic-1', :i, CAST(:s AS jsonb), :m,"
                    " 'INR', now() + CAST(:d AS interval), 'policy@0.0.0-s01', :r)"
                ),
                {"g": goal.goal_id, "t": goal.tenant_id, "i": intent, "d": deadline, "s": json.dumps(SPEC), "m": limit, "r": roles},
            )
            payload = {"goal_type": "research_accounts", "industry_pack": "b2b_technology_services@0.1.0",
                       "status": "accepted", "outbound_enabled": False}  # fmt: skip
            self._event(c, goal, "goal.created", 1, payload)
        return goal

    def _event(self, c: Any, goal: GoalRef, event_type: str, version: int, payload: dict[str, Any]) -> None:
        event = EventEnvelopeV1(
            event_id=new_id(), event_type=event_type, event_version=1, tenant_id=goal.tenant_id, aggregate_type="goal",
            aggregate_id=goal.goal_id, aggregate_version=version, occurred_at_utc=c.execute(text("SELECT now()")).scalar_one(),
            correlation_id=new_id(), actor_type=ActorType.HUMAN, actor_id="synthetic-1",
            payload={"goal_id": str(goal.goal_id), **payload},
        )  # fmt: skip
        write_event(c, envelope_row(event))

    def command(self, goal: GoalRef, name: str) -> None:
        """Pause, resume or cancel, as the API does it: no lock before the UPDATE, and no signal."""
        with tenant_transaction(self.app, goal.tenant_id) as c:
            row = c.execute(
                text("SELECT status, row_version, interrupted_status FROM goals WHERE id = :g"), {"g": goal.goal_id}
            ).one()
            to = {"pause": "paused", "resume": row.interrupted_status, "cancel": "cancelled"}[name]
            changed = change_status(
                c, goal.tenant_id, goal.goal_id, row.status, to, row.row_version, row.status if name == "pause" else None
            )
            assert changed
            event_type = {"pause": "goal.paused", "resume": "goal.resumed", "cancel": "goal.cancelled"}[name]
            payload = {"from_status": row.status, "to_status": to, "reason_code": "operator_request"}
            self._event(c, goal, event_type, row.row_version + 1, payload)

    def force(self, goal: GoalRef, status: str) -> None:
        """A state that this goal cannot reach by itself. Written by the owner."""
        with tenant_transaction(self.owner, goal.tenant_id) as c:
            c.execute(
                text("UPDATE goals SET status = :s, interrupted_status = :i WHERE id = :g"),
                {"s": status, "g": goal.goal_id, "i": "planning" if status in ("paused", "paused_budget", "blocked") else None},
            )

    def quarantine(self, goal: GoalRef) -> None:
        with tenant_transaction(self.owner, goal.tenant_id) as c:
            sql = """UPDATE outbox_events SET quarantined_at = now(), quarantine_reason = 'rejected'
                      WHERE aggregate_id = :g AND aggregate_version = 1"""
            assert c.execute(text(sql), {"g": goal.goal_id}).rowcount == 1

    def set_goal(self, goal: GoalRef, sql: str, **values: Any) -> None:
        """What an operator or a moved clock would do. ``sql`` is the list after SET."""
        with tenant_transaction(self.owner, goal.tenant_id) as c:
            c.execute(text(f"UPDATE goals SET {sql} WHERE id = :g"), {"g": goal.goal_id, **values})

    # -- reading ---------------------------------------------------------------------------------
    def rows(self, goal: GoalRef, sql: str) -> list[Any]:
        """``sql`` with ``:t`` and ``:g``, in the goal's tenant."""
        with tenant_transaction(self.owner, goal.tenant_id) as c:
            return list(c.execute(text(sql), {"t": goal.tenant_id, "g": goal.goal_id}).all())

    def status(self, goal: GoalRef) -> tuple[str, int]:
        ((status, version),) = self.rows(goal, "SELECT status, row_version FROM goals WHERE id = :g")
        return status, version

    def operations(self, goal: GoalRef) -> list[str]:
        sql = "SELECT operation_key FROM goal_operations WHERE goal_id = :g ORDER BY operation_key COLLATE \"C\""
        return [r.operation_key for r in self.rows(goal, sql)]

    def events(self, goal: GoalRef) -> list[str]:
        """From the ledger. The outbox must say the same."""
        both = [
            [f"{r.aggregate_version}:{r.event_type}" for r in self.rows(goal, f"""
                SELECT aggregate_version, event_type FROM {table} WHERE aggregate_id = :g ORDER BY aggregate_version""")]
            for table in ("domain_events", "outbox_events")
        ]  # fmt: skip
        assert both[0] == both[1]
        return both[0]

    def image(self, goal: GoalRef) -> list[Any]:
        """Everything an effect could change (NOEFFECT of the security test list)."""
        tables = ("goals WHERE id", "goal_operations WHERE goal_id", "domain_events WHERE aggregate_id",
                  "outbox_events WHERE aggregate_id", "audit_log WHERE goal_id", *(f"{t} WHERE goal_id" for t in S04_TABLES))  # fmt: skip
        return [self.rows(goal, f"SELECT x::text FROM {t} = :g ORDER BY 1".replace(" WHERE", " x WHERE")) for t in tables]

    # -- Temporal --------------------------------------------------------------------------------
    async def client(self, process: str = "revenueos-relay") -> Client:
        return await Client.connect(self.temporal_address, identity=process, data_converter=DATA_CONVERTER, runtime=RUNTIME)

    async def start(self, goal: GoalRef, *, workflow_id: str | None = None) -> WorkflowHandle[Any, Any]:
        """As the relay does it: signal with start."""
        workflow_id = workflow_id or goal_workflow_id(goal.tenant_id, goal.goal_id)
        self.started.add(workflow_id)
        return await (await self.client()).start_workflow(
            GOAL_WORKFLOW_TYPE,
            goal,
            id=workflow_id,
            task_queue=GOAL_TASK_QUEUE,
            start_signal=GOAL_CHANGED_SIGNAL,
            start_signal_args=[1],
        )

    async def end_workflows(self) -> None:
        """After each test: the workers of the next one must find no work of this one (review N29-1)."""
        client = await self.client()
        while self.started:
            try:
                await client.get_workflow_handle(self.started.pop()).terminate()
            except RPCError as e:
                if (e.status, e.message) != ENDED:
                    raise

    @asynccontextmanager
    async def workers(
        self, *, engine: Engine | None = None, faults: Any = None, activities: list[Callable[..., Any]] | None = None
    ) -> AsyncIterator[None]:
        """The two workers, as the processes build them. ``activities`` replaces the real ones."""
        async with self.workflow_worker(), self.activity_worker(engine=engine, faults=faults, activities=activities):
            yield

    @asynccontextmanager
    async def workflow_worker(self, workflow: type = GoalWorkflow) -> AsyncIterator[None]:
        """``workflow`` may also be that of S03 (``s03_workflow.py``)."""
        async with Worker(await self.client("revenueos-workflow-worker"), task_queue=GOAL_TASK_QUEUE, workflows=[workflow]):
            yield

    @asynccontextmanager
    async def activity_worker(
        self, *, engine: Engine | None = None, faults: Any = None, activities: list[Callable[..., Any]] | None = None
    ) -> AsyncIterator[None]:
        real = activities_of(engine or self.app, faults).all()
        with ThreadPoolExecutor(5) as threads:
            async with Worker(
                await self.client("revenueos-activity-worker"),
                task_queue=GOAL_TASK_QUEUE,
                activities=real if activities is None else activities,
                activity_executor=threads,
                max_concurrent_activities=5,
                interceptors=[FixedErrorInterceptor()],
            ):
                yield


def run_activity(
    stack: Stack, name: str, goal: GoalRef, *, workflow_id: str | None = None, faults: Any = None, engine: Engine | None = None,
    tz: str = SPEND_WINDOW_TZ, **more: int,
) -> Any:
    """One activity inside the workflow of ``goal``. ``more``: ``row_version`` or ``step``."""
    env = ActivityEnvironment()
    info = ActivityEnvironment.default_info()
    env.info = replace(info, workflow_id=workflow_id or goal_workflow_id(goal.tenant_id, goal.goal_id), activity_type=name)
    argument = {"row_version": GoalTransitionInput, "step": SyntheticStepInput}[next(iter(more))] if more else GoalRef
    return env.run(getattr(activities_of(engine or stack.app, faults, tz), name), argument(**goal.model_dump(), **more))


async def until(condition: Callable[[], Any], seconds: float = 30) -> None:
    """``condition`` may return an awaitable."""
    for _ in range(int(seconds / 0.05)):
        value = condition()
        if await value if isinstance(value, Awaitable) else value:
            return
        await asyncio.sleep(0.05)
    raise AssertionError("condition not reached")


async def signal_the_end(handle: WorkflowHandle[Any, Any], version: int) -> None:
    """``goal_changed`` after a change that ends the goal. A read that was due anyway may have seen the change already, and then the
    workflow has ended in the right way before the signal. Only this answer is accepted; the caller still checks the end."""
    try:
        await handle.signal(GOAL_CHANGED_SIGNAL, version)
    except RPCError as e:
        if (e.status, e.message) != ENDED:
            raise


async def state(handle: WorkflowHandle[Any, Any]) -> GoalWorkflowState:
    return await handle.query(GOAL_STATE_QUERY, result_type=GoalWorkflowState)


def names(history: WorkflowHistory) -> list[str]:
    """The activities that a history asked for, in order."""
    return [
        e.activity_task_scheduled_event_attributes.activity_type.name
        for e in history.events
        if e.HasField("activity_task_scheduled_event_attributes")
    ]


async def scheduled(handle: WorkflowHandle[Any, Any]) -> list[str]:
    """The names of the activities in the history of the handle's run, in order."""
    return names(await handle.fetch_history())


async def chain(stack: Stack, handle: WorkflowHandle[Any, Any], run_id: str) -> list[WorkflowHistory]:
    """The histories from ``run_id`` on: one goes on where the one before continued as new."""
    client, found = await stack.client(), []
    while run_id:
        found.append(await client.get_workflow_handle(handle.id, run_id=run_id).fetch_history())
        run_id = found[-1].events[-1].workflow_execution_continued_as_new_event_attributes.new_execution_run_id
    return found
