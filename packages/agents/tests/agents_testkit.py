"""A throwaway PostgreSQL with migration 0005, goals with open runs on it, and adapters that misbehave.

The stack is the repository's compose file plus the gate override (pinned image, data in memory), with its own project name,
a free loopback port and random passwords. ``call_model`` always connects as ``revenueos_agent``. The app role writes runs,
plans and tool calls, as the real activities do; the owner only makes what no runtime role can (another state, another time).
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import secrets
import subprocess
import sys
import uuid
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Final

from sqlalchemy import Engine, create_engine, event, pool, text
from temporalio.testing import ActivityEnvironment

from revenueos_agents import MOCK_MODEL_ID, PROMPTS, CallModel, ModelAgentAdapter, ModelAnswer, ModelRequest
from revenueos_contracts import ModelCallInput, RunAnswer, goal_workflow_id, parse_phase
from revenueos_persistence import create_app_engine, new_id, tenant_transaction
from revenueos_persistence.dsn import to_sqlalchemy_url

REPO = Path(__file__).resolve().parents[3]
LOCAL = REPO / "infra" / "local"
sys.path.append(str(LOCAL))
from free_test_port import free_test_ports  # noqa: E402  (shared with the scripts; path set just above)

TEST_DB = "revenueos_test"
PASSWORDS = {
    "bootstrap": "POSTGRES_SUPERUSER_PASSWORD", "owner": "REVENUEOS_OWNER_PASSWORD", "app": "REVENUEOS_APP_PASSWORD",
    "relay": "REVENUEOS_RELAY_PASSWORD", "purge": "REVENUEOS_PURGE_PASSWORD", "monitor": "REVENUEOS_MONITOR_PASSWORD",
    "agent": "REVENUEOS_AGENT_PASSWORD",
}  # fmt: skip
SPENDING_LIMIT: Final = 48_913  # a number that stands nowhere else
TEXT = "Find electronics makers near Chennai."
SPEC: dict[str, Any] = {
    "goal_type": "research_accounts",
    "industry_pack": "b2b_technology_services@0.1.0",
    "target": {"industry": "electronics_manufacturing", "region": "Tamil Nadu"},
    "success": {"qualified_accounts": 25, "verified_meetings": 3},
    "execution": {"outbound_enabled": False, "max_research_sources": 7_771, "max_model_spend_minor": SPENDING_LIMIT,
                  "currency": "INR", "deadline": "2026-12-31T00:00:00Z"},
}  # fmt: skip


def task(no: int, agent: str = "research", **over: Any) -> dict[str, Any]:
    tools = ["read_synthetic_accounts"] if agent == "research" else ["read_goal_summary"]
    return {
        "no": no,
        "agent": agent,
        "depends_on": [],
        "tools": tools,
        "max_calls": 3,
        "evidence": ["goal_summary"],
    } | over


PLAN: dict[str, Any] = {"kind": "plan", "tasks": [task(1), task(2, "qualification", depends_on=[1])]}


def clean_env() -> dict[str, str]:
    """The caller's environment without this project's settings, which may name another stack."""
    return {k: v for k, v in os.environ.items() if not k.startswith(("REVENUEOS_", "COMPOSE_", "POSTGRES_"))}


class Stack:
    def __init__(self, work: Path) -> None:
        self.port = free_test_ports(1)[0]
        self.project = f"revenueos-s04a6-{uuid.uuid4().hex[:10]}"
        self.pw = {name: secrets.token_hex(16) for name in PASSWORDS}
        self.env_file = work / "stack.env"
        lines = {
            "REVENUEOS_ENV": "local", "POSTGRES_HOST_PORT": "1", "REVENUEOS_GATE_PG_PORT": str(self.port),
            "POSTGRES_SUPERUSER": "s04a6_bootstrap", "REVENUEOS_OWNER_USER": "revenueos_owner",
            "REVENUEOS_APP_USER": "revenueos_app", "REVENUEOS_DB": "revenueos", "REVENUEOS_TEST_DB": TEST_DB,
        } | {PASSWORDS[name]: self.pw[name] for name in ("bootstrap", "owner", "app")}  # fmt: skip
        self.env_file.touch(mode=0o600)
        self.env_file.write_text("".join(f"{k}={v}\n" for k, v in lines.items()))
        self.owner = create_engine(to_sqlalchemy_url(self.dsn("owner")), poolclass=pool.NullPool)
        self.app = create_engine(to_sqlalchemy_url(self.dsn("app")), poolclass=pool.NullPool)

    def dsn(self, role: str) -> str:
        return f"postgresql://revenueos_{role}:{self.pw[role]}@127.0.0.1:{self.port}/{TEST_DB}"

    def compose(self, *args: str) -> None:
        files = ["-f", str(LOCAL / "docker-compose.yml"), "-f", str(LOCAL / "docker-compose.gate.yml")]
        r = subprocess.run(
            ["docker", "compose", "-p", self.project, *files, "--env-file", str(self.env_file), *args],
            env=clean_env(), capture_output=True, text=True, timeout=300, check=False,
        )  # fmt: skip
        assert r.returncode == 0, r.stderr[-600:]

    def up(self) -> None:
        self.compose("up", "-d", "--wait", "--wait-timeout", "180", "postgres")
        operator = clean_env() | {
            "REVENUEOS_ENV": "test", "COMPOSE_PROJECT_NAME": self.project,
            "REVENUEOS_COMPOSE_FILE": str(LOCAL / "docker-compose.yml"), "REVENUEOS_COMPOSE_ENV_FILE": str(self.env_file),
            "REVENUEOS_DB": "revenueos", "REVENUEOS_TEST_DB": TEST_DB, "REVENUEOS_OPERATOR_DB": TEST_DB,
        } | {PASSWORDS[name]: self.pw[name] for name in ("relay", "purge", "monitor", "agent")}  # fmt: skip
        migrate = clean_env() | {"REVENUEOS_ENV": "test", "REVENUEOS_MIGRATION_DATABASE_URL": self.dsn("owner")}
        steps = [
            ([str(LOCAL / f"{stage}-operator.sh"), "before-migration"], operator) for stage in ("s02", "s03", "s04")
        ]
        for command, env in [*steps, ([sys.executable, "-m", "revenueos_persistence.cli", "upgrade", "head"], migrate)]:
            r = subprocess.run(command, env=env, capture_output=True, text=True, timeout=120, check=False)
            assert r.returncode == 0, r.stderr[-600:]

    def down(self) -> None:
        self.owner.dispose()
        self.app.dispose()
        self.compose("down", "--remove-orphans")  # never --volumes: the compose file names the developer's own ones
        self.env_file.unlink(missing_ok=True)

    def agent_engine(self) -> Engine:
        """As the agent worker makes it: five connections at most, all of them as ``revenueos_agent``."""
        return create_app_engine(self.dsn("agent"), application_name="s04a6-tests", pool_size=5, check_role=False)

    # -- rows ------------------------------------------------------------------------------------
    def tenant(self) -> uuid.UUID:
        tenant = new_id()
        with tenant_transaction(self.owner, tenant) as c:
            c.execute(
                text(
                    "INSERT INTO tenants (id, legal_name, region, status) VALUES (:t, 'Synthetic', 'in-synthetic', 'active')"
                ),
                {"t": tenant},
            )
        return tenant

    def run(self, phase: str = "plan", run_no: int = 1, *, tenant: uuid.UUID | None = None, goal: uuid.UUID | None = None,
            goal_text: str = TEXT, spec: dict[str, Any] | None = None, plan: dict[str, Any] | None = PLAN,
            **run: Any) -> ModelCallInput:  # fmt: skip
        """An open run. Without ``goal``, of a new goal in ``planning``, or in ``running`` with its plan for a task."""
        tenant = tenant or self.tenant()
        is_plan = parse_phase(phase) is None
        if goal is None:
            goal = new_id()
            self.as_owner(
                tenant,
                "INSERT INTO goals (id, tenant_id, status, goal_type, industry_pack, requested_by, original_intent, goal_spec,"
                " max_model_spend_minor, currency, deadline, policy_version) VALUES (:g, :t, :status, 'research_accounts',"
                " 'b2b_technology_services@0.1.0', 'synthetic-requester', :text, CAST(:spec AS jsonb), :limit, 'INR',"
                " now() + interval '9 days 12 hours', 'policy@0.0.0-s01')",
                g=goal, status="planning" if is_plan else "running", text=goal_text, limit=SPENDING_LIMIT,
                spec=json.dumps(SPEC if spec is None else spec),
            )  # fmt: skip
            if not is_plan and plan is not None:
                self._insert(
                    tenant, "goal_plans", {"tenant_id": tenant, "goal_id": goal, "plan_no": 1, "plan": json.dumps(plan)}
                )
        call = ModelCallInput(tenant_id=tenant, goal_id=goal, phase=phase, run_no=run_no)
        agent = run.pop("agent", "revenue_director" if is_plan else "research")
        self._insert(tenant, "agent_runs", _key(call) | {
            "agent": agent, "agent_version": f"{agent}@0.1.0", "model_id": MOCK_MODEL_ID,
            "prompt_revision": PROMPTS[agent].revision, "release_hash": "0a" * 32, "rights": ["goal.read"],
            "estimate_minor": 410, "day_start": "2026-12-26T18:30:00Z", "month_start": "2026-11-30T18:30:00Z",
        } | run)  # fmt: skip
        return call

    def tool_call(self, call: ModelCallInput, tool: str, arguments: dict[str, Any], result: dict[str, Any]) -> None:
        """What the gateway did for an earlier run, which was settled long ago."""
        row = {"tool": tool, "arguments": json.dumps(arguments), "result": json.dumps(result)}
        self._insert(call.tenant_id, "tool_calls", _key(call) | row)

    def settle(self, call: ModelCallInput) -> None:
        """What ``settle_run`` does with a run that nobody claimed."""
        with tenant_transaction(self.app, call.tenant_id) as c:
            c.execute(text("INSERT INTO model_calls (tenant_id, goal_id, phase, run_no, claimed_by) VALUES"
                           " (:tenant_id, :goal_id, :phase, :run_no, 'settlement')"), _key(call))  # fmt: skip

    def _insert(self, tenant: uuid.UUID, table: str, row: dict[str, Any]) -> None:
        json_columns = {"plan", "arguments", "result"}
        values = ", ".join(f"CAST(:{c} AS jsonb)" if c in json_columns else f":{c}" for c in row)
        with tenant_transaction(self.app, tenant) as c:
            c.execute(text(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({values})"), row)

    def as_owner(self, tenant: uuid.UUID, sql: str, **params: Any) -> None:
        with tenant_transaction(self.owner, tenant) as c:
            c.execute(text(sql), {"t": tenant, **params})

    def change(self, call: ModelCallInput, what: str) -> None:
        """One of ``CHANGES``: something that forbids a call."""
        self.as_owner(call.tenant_id, CHANGES[what], g=call.goal_id)

    def stored(self, call: ModelCallInput) -> dict[str, Any] | None:
        """The row of the call, without its key; ``None`` if there is none."""
        with tenant_transaction(self.owner, call.tenant_id) as c:
            row = c.execute(text(
                "SELECT claimed_by, finished_at IS NOT NULL AS finished, outcome, refusal_code, tokens_in, tokens_out, answer"
                " FROM model_calls WHERE goal_id = :goal_id AND phase = :phase AND run_no = :run_no"), _key(call)).one_or_none()  # fmt: skip
        return None if row is None else dict(row._mapping)


CHANGES = {
    "pause": "UPDATE goals SET interrupted_status = status, status = 'paused' WHERE id = :g",
    "cancel": "UPDATE goals SET status = 'cancelled' WHERE id = :g",
    "suspension": "UPDATE tenants SET status = 'suspended' WHERE id = :t",
    "deadline": "UPDATE goals SET deadline = clock_timestamp() - interval '1 second' WHERE id = :g",
    "end time": "UPDATE agent_runs SET created_at = created_at - interval '451 seconds',"
                " expires_at = expires_at - interval '451 seconds' WHERE goal_id = :g",
    "limit of the call": "UPDATE model_calls SET started_at = started_at - interval '151 seconds' WHERE goal_id = :g",
}  # fmt: skip


def _key(call: ModelCallInput) -> dict[str, Any]:
    return {"tenant_id": call.tenant_id, "goal_id": call.goal_id, "phase": call.phase, "run_no": call.run_no}


Answer = Callable[[ModelRequest], Awaitable[Any]]


class Adapter:
    """Answers with ``answer`` and remembers every request. ``ended``: how its last call ended, also if it was cancelled."""

    model_id = MOCK_MODEL_ID

    def __init__(self, answer: Answer) -> None:
        self._answer = answer
        self.requests: list[ModelRequest] = []
        self.working = asyncio.Event()
        self.ended: str | None = None

    async def run(self, request: ModelRequest) -> ModelAnswer:
        self.requests.append(request)
        self.working.set()
        try:
            answer: ModelAnswer = await self._answer(request)
        except BaseException as error:
            self.ended = type(error).__name__
            raise
        self.ended = "answered"
        return answer


def says(output: bytes, tokens_in: Any = 100, tokens_out: Any = 10) -> Adapter:
    async def answer(request: ModelRequest) -> ModelAnswer:
        return ModelAnswer(output, tokens_in, tokens_out)

    return Adapter(answer)


def works_for(seconds: float, output: bytes = json.dumps(PLAN).encode()) -> Adapter:
    async def answer(request: ModelRequest) -> ModelAnswer:
        await asyncio.sleep(seconds)
        return ModelAnswer(output, 100, 10)

    return Adapter(answer)


class Call:
    """One activity attempt outside a worker, with its heartbeats."""

    def __init__(self, engine: Engine, adapter: ModelAgentAdapter, call: ModelCallInput, *, workflow_id: str | None = None,
                 **settings: Any) -> None:  # fmt: skip
        self.env = ActivityEnvironment()
        own_id = goal_workflow_id(call.tenant_id, call.goal_id)
        self.env.info = dataclasses.replace(self.env.info, workflow_id=workflow_id or own_id)
        self.heartbeats: list[tuple[Any, ...]] = []
        self.env.on_heartbeat = lambda *details: self.heartbeats.append(details)
        self._activity, self._call = CallModel(engine, adapter, **settings).call_model, call

    async def answer(self) -> RunAnswer:
        result = await self.env.run(self._activity, self._call)
        assert isinstance(result, RunAnswer)
        return result

    async def outcome(self) -> str:
        return str((await self.answer()).outcome)


@contextmanager
def refuses_connections(engine: Engine, when: Callable[[], bool]) -> Iterator[None]:
    """While ``when`` says so, ``engine`` gets no connection."""

    def checkout(*_: Any) -> None:
        if when():
            raise ConnectionError("no database: CANARY-DRIVER")

    event.listen(engine, "checkout", checkout)
    try:
        yield
    finally:
        event.remove(engine, "checkout", checkout)
