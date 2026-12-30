"""A throwaway stack (PostgreSQL and a real Temporal dev server), and helpers to write events and to run the real commands.

The stack is the repository's compose file plus the gate override (pinned image, data in memory),
with its own project name, free loopback ports and random passwords. It is removed at the end. The
superuser is used only by the operator scripts, over the container's Unix socket.
"""

from __future__ import annotations

import asyncio
import threading
import contextlib
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, pool, text
from temporalio.client import Client, WorkflowHandle

from revenueos_contracts import OUTBOX_COLUMN_MAP, EventEnvelopeV1
from revenueos_contracts.columns import WORKFLOW_STARTER_CONSUMER
from revenueos_contracts.workflow import goal_workflow_id
from revenueos_persistence import new_id, tenant_transaction
from revenueos_persistence.dsn import to_sqlalchemy_url
from revenueos_persistence.role_catalog import AGENT_ROLE, APP_ROLE, MONITOR_ROLE, PURGE_ROLE, RELAY_ROLE
from revenueos_workers.config import provider_setting
from revenueos_workers.consumer import DeliveredEvent, parse_event
from revenueos_workers.jsonlog import LOG_KEYS

REPO = Path(__file__).resolve().parents[3]
LOCAL = REPO / "infra" / "local"
sys.path.append(str(LOCAL))
from free_test_port import free_test_ports  # noqa: E402  (shared with the scripts; path set just above)
SRC = Path(__file__).resolve().parents[1] / "src"
ROLES = {
    "owner": "revenueos_owner",
    "app": APP_ROLE,
    "relay": RELAY_ROLE,
    "purge": PURGE_ROLE,
    "inspector": "revenueos_qa_inspector",
    "monitor": MONITOR_ROLE,
    "agent": AGENT_ROLE,
}
# Role -> variable that carries its password. Every value is generated in ``Stack.__init__``.
PASSWORD_VARS = {
    "bootstrap": "POSTGRES_SUPERUSER_PASSWORD",
    "owner": "REVENUEOS_OWNER_PASSWORD",
    "app": "REVENUEOS_APP_PASSWORD",
    "relay": "REVENUEOS_RELAY_PASSWORD",
    "purge": "REVENUEOS_PURGE_PASSWORD",
    "inspector": "REVENUEOS_INSPECTOR_PASSWORD",
    "monitor": "REVENUEOS_MONITOR_PASSWORD",
    "agent": "REVENUEOS_AGENT_PASSWORD",
}
TEST_DB, OTHER_DB = "revenueos_test", "revenueos"
SPEC = {
    "goal_type": "research_accounts", "target": {"industry": "electronics_manufacturing", "region": "Synthetic State"},
    "success": {"qualified_accounts": 5, "verified_meetings": 0},
}  # fmt: skip
STAGES = ("s02", "s03", "s04")  # of the operator scripts
S04_TABLES = ("agent_runs", "model_calls", "usage_settlements", "goal_plans", "tool_calls", "policy_decisions", "spend_days",
              "spend_months")  # fmt: skip
TABLES = ", ".join(("tenants", "goals", "goal_requests", "outbox_events", "domain_events", "consumer_inbox", "audit_log",
                    "goal_operations", *S04_TABLES))  # fmt: skip


def clean_env() -> dict[str, str]:
    """The caller's environment without this project's settings, which may name another stack, and without settings of a
    developer's own AI tools, which every worker refuses."""
    mine = {k: v for k, v in os.environ.items() if not k.startswith(("REVENUEOS_", "COMPOSE_", "POSTGRES_"))}
    return {k: v for k, v in mine.items() if provider_setting({k: v}) is None}


class Silent:
    """A consumer without an effect, for the parts of the dispatcher that are not about Temporal."""

    name = WORKFLOW_STARTER_CONSUMER

    def validate(self, event: DeliveredEvent, on_dropped_fields: Callable[[int], None]) -> EventEnvelopeV1:
        return parse_event(event, on_dropped_fields)

    def tell(self, event: EventEnvelopeV1, timeout_seconds: float) -> None:
        pass


class FakeTemporal:
    """Speaks just enough HTTP/2 and gRPC to give the relay each status. A real server cannot be made to.

    The first request of a connection (GetSystemInfo) succeeds. Each later one takes the next of ``answers``
    (a gRPC status number, ``hang`` or ``drop``), and 0 when there are none left.
    """

    def __init__(self, *answers: int | str) -> None:
        self.answers, self.calls = list(answers), 0
        self._server = socket.create_server(("127.0.0.1", 0))
        self.address = f"127.0.0.1:{self._server.getsockname()[1]}"

    def __enter__(self) -> FakeTemporal:
        threading.Thread(target=self._accept, daemon=True).start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.close()

    def _accept(self) -> None:
        with contextlib.suppress(OSError):
            while True:
                threading.Thread(target=self._serve, args=(self._server.accept()[0],), daemon=True).start()

    def _serve(self, conn: socket.socket) -> None:
        def frame(kind: int, flags: int, stream: int, body: bytes = b"") -> None:
            conn.sendall(len(body).to_bytes(3) + bytes([kind, flags]) + stream.to_bytes(4) + body)

        def header(name: bytes, value: bytes) -> bytes:  # HPACK literal, not indexed
            return bytes([0, len(name)]) + name + bytes([len(value)]) + value

        with contextlib.suppress(OSError), conn, conn.makefile("rb") as f:
            f.read(24)  # the HTTP/2 preface
            frame(4, 0, 0)
            known = False
            while head := f.read(9):
                body, kind, flags, stream = f.read(int.from_bytes(head[:3])), head[3], head[4], int.from_bytes(head[5:9])
                if kind in (4, 6) and not flags & 1:  # SETTINGS, PING
                    frame(kind, 1, 0, body if kind == 6 else b"")
                if kind not in (0, 1) or not flags & 1:  # not the end of a request
                    continue
                status: int | str = 0
                if known:
                    self.calls += 1
                    status = self.answers.pop(0) if self.answers else 0
                known = True
                if status == "drop":
                    return
                if status == "hang":
                    continue
                first = b"\x88" + header(b"content-type", b"application/grpc")  # 0x88: ``:status 200``
                trailer = header(b"grpc-status", str(status).encode())
                if status:
                    frame(1, 5, stream, first + trailer)
                else:
                    frame(1, 4, stream, first)
                    frame(0, 0, stream, bytes(5))  # an empty message
                    frame(1, 5, stream, trailer)


class Run:
    """A finished command. Every output is checked: allowlisted keys, no password, no string."""

    def __init__(self, code: int, out: str, err: str, secrets_: list[str]) -> None:
        self.code, self.out, self.err = code, out, err
        assert not any(s in out + err for s in [*secrets_, "postgresql"]), "a secret was printed"
        self.records = [json.loads(line) for line in out.splitlines()]
        for r in self.records:
            assert set(r) <= LOG_KEYS, r

    def outcomes(self) -> list[str]:
        return [r["outcome"] for r in self.records if r["event"] == "delivery"]

    def of(self, event: str) -> list[dict[str, Any]]:
        return [r for r in self.records if r["event"] == event]


class Stack:
    def __init__(self, work: Path) -> None:
        self.port, self.temporal_port = free_test_ports(2)
        self.project = f"revenueos-s02t5-{uuid.uuid4().hex[:10]}"
        self.pw = {name: secrets.token_hex(16) for name in PASSWORD_VARS}
        self.temporal_address = f"127.0.0.1:{self.temporal_port}"
        self.env_file = work / "stack.env"
        lines = {
            "REVENUEOS_ENV": "local",
            "POSTGRES_HOST_PORT": "1",
            "REVENUEOS_GATE_PG_PORT": str(self.port),
            "REVENUEOS_GATE_TEMPORAL_PORT": str(self.temporal_port),
            "POSTGRES_SUPERUSER": "s02t5_bootstrap",
            "REVENUEOS_OWNER_USER": ROLES["owner"],
            "REVENUEOS_APP_USER": ROLES["app"],
            "REVENUEOS_DB": OTHER_DB,
            "REVENUEOS_TEST_DB": TEST_DB,
        }
        lines |= self.passwords("bootstrap", "owner", "app")
        self.env_file.touch(mode=0o600)
        self.env_file.write_text("".join(f"{k}={v}\n" for k, v in lines.items()))
        self.engines: dict[str, Engine] = {
            name: create_engine(to_sqlalchemy_url(self.dsn(name)), poolclass=pool.NullPool) for name in ROLES
        }

    def passwords(self, *names: str) -> dict[str, str]:
        return {PASSWORD_VARS[name]: self.pw[name] for name in names}

    def dsn(self, name: str, database: str = TEST_DB) -> str:
        return f"postgresql://{ROLES[name]}:{self.pw[name]}@127.0.0.1:{self.port}/{database}"

    # -- the stack -----------------------------------------------------------------------------
    def compose(self, *args: str) -> None:
        files = ["-f", str(LOCAL / "docker-compose.yml"), "-f", str(LOCAL / "docker-compose.gate.yml")]
        r = subprocess.run(
            ["docker", "compose", "-p", self.project, "--profile", "workflow", *files, "--env-file", str(self.env_file), *args],
            env=clean_env(), capture_output=True, text=True, timeout=300, check=False,
        )  # fmt: skip
        assert r.returncode == 0, r.stderr[-600:]

    def script(self, path: Path, *args: str, database: str = TEST_DB) -> subprocess.CompletedProcess[str]:
        env = clean_env() | {
            "REVENUEOS_ENV": "test",
            "COMPOSE_PROJECT_NAME": self.project,
            "REVENUEOS_COMPOSE_FILE": str(LOCAL / "docker-compose.yml"),
            "REVENUEOS_COMPOSE_ENV_FILE": str(self.env_file),
            "REVENUEOS_DB": OTHER_DB,
            "REVENUEOS_TEST_DB": TEST_DB,
            "REVENUEOS_OPERATOR_DB": database,
            **self.passwords("relay", "purge", "inspector", "monitor", "agent"),
        }
        return subprocess.run([str(path), *args], env=env, capture_output=True, text=True, timeout=120, check=False)

    def prepare(self) -> None:
        """The operator steps, every migration and the operator checks in both databases, then the inspector."""
        steps = [self.script(LOCAL / f"{stage}-operator.sh", "before-migration") for stage in STAGES]
        for database in (TEST_DB, OTHER_DB):
            env = clean_env() | {"REVENUEOS_ENV": "test"}
            env["REVENUEOS_MIGRATION_DATABASE_URL"] = self.dsn("owner", database)
            command = [sys.executable, "-m", "revenueos_persistence.cli", "upgrade", "head"]
            steps.append(subprocess.run(command, env=env, capture_output=True, text=True, timeout=120, check=False))
            steps += [
                self.script(LOCAL / f"{stage}-operator.sh", "after-migration", database=database)
                for stage in STAGES
            ]
        steps.append(self.script(REPO / "tests" / "fixtures" / "create_inspector_role.sh"))
        for r in steps:
            assert r.returncode == 0, r.stderr[-600:]

    def empty(self) -> None:
        with self.engines["owner"].begin() as c:
            c.execute(text(f"TRUNCATE {TABLES}"))

    # -- writing -------------------------------------------------------------------------------
    def tenant(self, status: str = "active") -> uuid.UUID:
        tid = new_id()
        with tenant_transaction(self.engines["owner"], tid) as c:
            c.execute(
                text("INSERT INTO tenants (id, legal_name, region, status) VALUES (:i, 'Synthetic', 'in-synthetic', :s)"),
                {"i": tid, "s": status},
            )
        return tid

    def goal(self, tenant: uuid.UUID, intent: str = "synthetic goal", *, limit: int = 50_000) -> uuid.UUID:
        """``limit``: the goal's own cap in paise. One model call reserves 410."""
        gid = new_id()
        with tenant_transaction(self.engines["app"], tenant) as c:
            c.execute(
                text(
                    "INSERT INTO goals (id, tenant_id, status, goal_type, industry_pack, requested_by, original_intent,"
                    " goal_spec, max_model_spend_minor, currency, deadline, policy_version) VALUES (:g, :t, 'accepted',"
                    " 'research_accounts', 'b2b_technology_services@0.1.0', 'synthetic-1', :i, CAST(:s AS jsonb), :m, 'INR',"
                    " now() + interval '30 days', 'policy@0.0.0-s01')"
                ),
                {"g": gid, "t": tenant, "i": intent, "s": json.dumps(SPEC), "m": limit},
            )
        return gid

    def event(
        self, tenant: uuid.UUID, goal: uuid.UUID, version: int = 1, extra: dict[str, Any] | None = None, **columns: Any
    ) -> uuid.UUID:
        """One valid event in ledger and outbox, as the API writes it. ``extra`` goes into the payload."""
        payload: dict[str, Any] = {"goal_id": str(goal)}
        if version == 1:
            payload |= {
                "goal_type": "research_accounts",
                "industry_pack": "b2b_technology_services@0.1.0",
                "status": "accepted",
                "outbound_enabled": False,
            }
        else:
            pause = version % 2 == 0
            payload |= {
                "from_status": "accepted" if pause else "paused",
                "to_status": "paused" if pause else "planning",
                "reason_code": "operator_request",
            }
        row = {
            "id": new_id(),
            "tenant_id": tenant,
            "event_type": "goal.created" if version == 1 else ("goal.paused" if version % 2 == 0 else "goal.resumed"),
            "event_version": 1,
            "aggregate_type": "goal",
            "aggregate_id": goal,
            "aggregate_version": version,
            "occurred_at": datetime.now(UTC),
            "correlation_id": new_id(),
            "causation_id": None,
            "actor_type": "human",
            "actor_id": "synthetic-1",
            "trace_id": None,
            "payload": json.dumps(payload | (extra or {})),
        } | columns
        names = list(OUTBOX_COLUMN_MAP.values())
        values = ", ".join("CAST(:payload AS jsonb)" if n == "payload" else f":{n}" for n in names)
        with tenant_transaction(self.engines["app"], tenant) as c:
            for table in ("domain_events", "outbox_events"):
                c.execute(text(f"INSERT INTO {table} ({', '.join(names)}) VALUES ({values})"), row)
        return row["id"]

    def new_event(self, tenant: uuid.UUID | None = None, **kw: Any) -> uuid.UUID:
        tenant = tenant or self.tenant()
        return self.event(tenant, self.goal(tenant), **kw)

    def key(self, tenant: uuid.UUID, goal: uuid.UUID, expires_in: str) -> uuid.UUID:
        kid = new_id()
        with tenant_transaction(self.engines["app"], tenant) as c:
            c.execute(
                text(
                    "INSERT INTO goal_requests (id, tenant_id, idempotency_key, principal_id, request_fingerprint, goal_id,"
                    " response_status, response_summary, created_at, expires_at) VALUES (:i, :t, :k, 'synthetic-1', :f, :g,"
                    " 202, '{}', now() + CAST(:e AS interval) - interval '7 days', now() + CAST(:e AS interval))"
                ),
                {"i": kid, "t": tenant, "k": "key-" + kid.hex, "f": "0" * 64, "g": goal, "e": expires_in},
            )
        return kid

    # -- reading, through the inspector ----------------------------------------------------------
    def rows(self, sql: str, **params: Any) -> list[Any]:
        with self.engines["inspector"].connect() as c:
            return list(c.execute(text(sql), params).all())

    def row(self, event: uuid.UUID) -> Any:
        (row,) = self.rows("SELECT * FROM outbox_events WHERE id = :e", e=event)
        return row

    def inbox(self) -> list[uuid.UUID]:
        return [r.event_id for r in self.rows("SELECT event_id FROM consumer_inbox ORDER BY processed_at")]

    def end_leases(self) -> None:
        """As the relay role, what design 3.6 allows a test to do."""
        with self.engines["relay"].begin() as c:
            c.execute(text("UPDATE outbox_events SET claimed_until = now() WHERE claim_token IS NOT NULL"))

    def skip_waits(self) -> None:
        with self.engines["relay"].begin() as c:
            c.execute(text("UPDATE outbox_events SET next_attempt_at = now() WHERE quarantined_at IS NULL"))

    # -- Temporal ------------------------------------------------------------------------------
    def temporal[T](self, work: Callable[[Client], Awaitable[T]]) -> T:
        async def run() -> T:
            return await work(await Client.connect(self.temporal_address, identity="revenueos-test"))

        return asyncio.run(run())

    def of_goal[T](self, tenant: uuid.UUID, goal: uuid.UUID, work: Callable[[WorkflowHandle[Any, Any]], Awaitable[T]]) -> T:
        return self.temporal(lambda c: work(c.get_workflow_handle(goal_workflow_id(tenant, goal))))

    def history(self, tenant: uuid.UUID, goal: uuid.UUID) -> list[Any]:
        """The events of the goal's newest run."""
        return list(self.of_goal(tenant, goal, lambda h: h.fetch_history()).events)

    # -- the commands ----------------------------------------------------------------------------
    def env(self, command: str, **overrides: str | None) -> dict[str, str]:
        names = ("relay", "app") if command == "relay" else ("purge",)
        values: dict[str, str | None] = {
            "REVENUEOS_ENV": "test",
            "PYTHONPATH": str(SRC),
            "REVENUEOS_DB_STARTUP_WAIT_S": "0",
            "REVENUEOS_TEMPORAL_ADDRESS": self.temporal_address,
            **{f"REVENUEOS_{n.upper()}_DATABASE_URL": self.dsn(n) for n in names},
        }
        return clean_env() | {k: v for k, v in (values | overrides).items() if v is not None}

    def run_code(self, code: str) -> Run:
        """Python code with the relay's environment."""
        process = subprocess.Popen(
            [sys.executable, "-c", code], env=self.env("relay"), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        return self.finish(process)

    def start(self, command: str, *args: str, **overrides: str | None) -> subprocess.Popen[str]:
        code = f"from revenueos_workers.cli import {command}_main; raise SystemExit({command}_main())"
        return subprocess.Popen(
            [sys.executable, "-c", code, *args],
            env=self.env(command, **overrides), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )  # fmt: skip

    def finish(self, process: subprocess.Popen[str], timeout: float = 60) -> Run:
        try:
            out, err = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise
        return Run(process.returncode, out, err, list(self.pw.values()))

    def relay(self, *args: str, **overrides: str | None) -> Run:
        return self.finish(self.start("relay", *(args or ("--once",)), **overrides))

    def purge(self, *args: str, **overrides: str | None) -> Run:
        return self.finish(self.start("purge", *args, **overrides))


KILLED = -signal.SIGKILL


def wait_until(condition: Any, seconds: float = 20) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "condition not reached"
        time.sleep(0.02)
