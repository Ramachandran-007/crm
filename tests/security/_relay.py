"""Run the real ``revenueos-relay`` and ``revenueos-purge`` against a scratch database (QA-owned).

Written from docs/architecture/S02_DB_RELAY_DESIGN.md sections 3, 4 and 10; imports no implementation code. Every event
comes from the real API unless a test needs one that the API never writes (``Bench.add_event``). A process gets a clean
environment with only the strings of design section 10.1. ``Run`` checks on every run, before the test looks at anything:
each stdout line is one JSON object with keys of section 10.6 only, and no output holds a password, a connection string,
a token or a marker of the test.
"""

from __future__ import annotations

import json
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from revenueos_e2e import Principals

from ._proc import ApiProcess, key_file_var, public_pem, synthetic_public_key
from ._s02 import PURGE_DSN_ENV, RELAY_DSN_ENV, Cast, applied, command_body
from ._scratch import TA, TB, Database, Scratch
from ._temporal import Temporal, workflow_id

RELAY_ENV = ("REVENUEOS_RELAY_RUN_CMD", "REVENUEOS_PURGE_RUN_CMD", "REVENUEOS_S02_SCRATCH_CMD", "REVENUEOS_FI_PROJECT")
APP_DSN_ENV = "REVENUEOS_APP_DATABASE_URL"
CONSUMER = "workflow_starter"  # S03 design section 2.2; it replaced the delivery_probe of S02
TEMPORAL_ENV = "REVENUEOS_TEMPORAL_ADDRESS"
MARKER = "sec-s02-marker-7f3a"
# S02 design section 10.6, S03 design section 9 and S04 design section 18 (log keys of the activities), copied by hand
LOG_KEYS = frozenset(
    "ts level logger msg event outcome event_id tenant_id attempts error_code alert check mode profile count total exc_type "
    "sqlstate fault_inject batch per_tenant lease_ms max_attempts "
    "component goal_id workflow_id activity finding wait_ms "
    "phase run_no reason_code limit_kind charged_minor".split()
)
OUTCOMES = {"acknowledged", "failed", "quarantined_attempts_exhausted", "quarantined_rejected", "sweep_quarantined",
            "lease_lost", "receipt_missing", "released", "refused"}
KILLED = -signal.SIGKILL
# sitecustomize.py for a process whose host clock is wrong; PostgreSQL keeps the right time
CLOCK = """
import datetime, time
import psycopg, sqlalchemy  # first: their tables of types must know the real datetime
_shift = {shift}
_time, _time_ns, _datetime = time.time, time.time_ns, datetime.datetime
time.time = lambda: _time() + _shift
time.time_ns = lambda: _time_ns() + int(_shift) * 10**9
class _AnyDatetime(type(_datetime)):  # a time from the database is still a datetime
    def __instancecheck__(cls, value):
        return isinstance(value, _datetime)
class _Shifted(_datetime, metaclass=_AnyDatetime):
    @classmethod
    def now(cls, tz=None):
        return _datetime.now(tz) + datetime.timedelta(seconds=_shift)
    @classmethod
    def utcnow(cls):
        return _datetime.utcnow() + datetime.timedelta(seconds=_shift)
datetime.datetime = _Shifted
"""


@dataclass
class Run:
    rc: int
    stdout: str
    stderr: str
    secrets: tuple[str, ...] = field(default=(), repr=False)

    def __post_init__(self) -> None:
        blob = self.stdout + self.stderr
        for secret in (*self.secrets, MARKER, "postgresql://", "postgres://", "Bearer "):
            assert secret not in blob, "an output holds a password, a connection string, a token or the marker"
        self.records = [json.loads(line) for line in self.stdout.splitlines()]
        for r in self.records:
            assert isinstance(r, dict) and set(r) <= LOG_KEYS, f"log keys outside the designs: {sorted(set(r) - LOG_KEYS)}"
        assert {r["outcome"] for r in self.of("delivery")} <= OUTCOMES, self.outcomes()

    def of(self, event: str) -> list[dict]:
        return [r for r in self.records if r.get("event") == event]  # a library line has no event

    def outcomes(self) -> Counter:
        return Counter(r["outcome"] for r in self.of("delivery"))

    def refused(self, line: str, rc: int = 3) -> None:
        """Exactly one line on stderr, the documented exit code, and no work."""
        assert (self.rc, self.stderr) == (rc, line + "\n"), (self.rc, self.stderr[-300:])
        assert self.of("delivery") == [] and self.of("purge") == [], self.records


class Process:
    """A relay or purge process that is still running. Output goes to files, so it can never block the process."""

    def __init__(self, command: list[str], env: dict[str, str], secrets: tuple[str, ...]) -> None:
        self._dir = tempfile.TemporaryDirectory(prefix="qa-relay-")
        self._secrets = secrets
        self._out, self._err = (open(Path(self._dir.name) / n, "wb") for n in ("out", "err"))
        self.popen = subprocess.Popen(command, env=env, stdout=self._out, stderr=self._err, stdin=subprocess.DEVNULL,
                                      start_new_session=True)

    def finish(self, timeout: float = 90) -> Run:
        try:
            rc = self.popen.wait(timeout)
        finally:
            self.kill()
        return Run(rc, self.read("out"), self.read("err"), self._secrets)

    def read(self, name: str) -> str:
        return (Path(self._dir.name) / name).read_text(encoding="utf-8", errors="replace")

    def stop(self) -> Run:
        self.popen.send_signal(signal.SIGTERM)
        return self.finish(30)

    def kill(self) -> None:
        if self.popen.poll() is None:
            self.popen.kill()
            self.popen.wait(10)
        self._out.close()
        self._err.close()

    def wait_for(self, text: str, timeout: float = 30) -> None:
        end = time.monotonic() + timeout
        while text not in self.read("out"):
            assert time.monotonic() < end and self.popen.poll() is None, (
                f"no {text!r}; rc={self.popen.poll()}; stderr {self.read('err')[-300:]!r}")
            time.sleep(0.02)


class Bench:
    """One scratch database with the processes that work on it."""

    def __init__(self, scratch: Scratch, template: str, temporal: Temporal) -> None:
        self.db: Database = scratch.new(template)
        self.temporal, self.temporal_address = temporal, temporal.address
        self.dsn = {r: scratch.ok("dsn", r, self.db.name).strip() for r in ("app", "relay", "purge")}
        self.secrets = tuple(d.split("://", 1)[1].split("@", 1)[0].split(":", 1)[1] for d in self.dsn.values())

    # -- processes ----------------------------------------------------------------------------------
    def environment(self, strings: dict[str, str], extra: dict[str, Any]) -> dict[str, str]:
        env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ}
        env |= {"REVENUEOS_ENV": "test", "REVENUEOS_DB_STARTUP_WAIT_S": "0", **strings}
        for name, value in extra.items():
            if value is None:
                env.pop(name, None)
            else:
                env[name] = str(value)
        return env

    def relay_strings(self) -> dict[str, str]:
        return {RELAY_DSN_ENV: self.dsn["relay"], APP_DSN_ENV: self.dsn["app"], TEMPORAL_ENV: self.temporal_address}

    def start_relay(self, *args: str, **extra: Any) -> Process:
        env = self.environment(self.relay_strings(), extra)
        return Process([*shlex.split(os.environ["REVENUEOS_RELAY_RUN_CMD"]), *args], env, self.secrets)

    def relay(self, **extra: Any) -> Run:
        return self.start_relay("--once", **extra).finish()

    def changed_relay(self, change: str) -> Run:
        """``revenueos-relay --once`` from a copy of the command, after ``change`` (Python; ``c`` is the module ``cli``)."""
        program = f"import sys, revenueos_workers.cli as c\n{change}\nsys.exit(c.relay_main(['--once']))"
        env = self.environment(self.relay_strings(), {})
        return Process([sys.executable, "-c", program], env, self.secrets).finish()

    def start_purge(self, **extra: Any) -> Process:
        env = self.environment({PURGE_DSN_ENV: self.dsn["purge"]}, extra)
        return Process(shlex.split(os.environ["REVENUEOS_PURGE_RUN_CMD"]), env, self.secrets)

    def purge(self, **extra: Any) -> Run:
        return self.start_purge(**extra).finish()

    @contextmanager
    def api(self, **extra: Any) -> Iterator[Cast]:
        """The real API on this database, pool size 1. ``cast.log()`` is its whole output so far."""
        with tempfile.TemporaryDirectory(prefix="qa-key-") as d:
            key = Path(d) / "synthetic_public.pem"
            key.write_bytes(public_pem(synthetic_public_key()))
            case = {"REVENUEOS_ENV": "test", "REVENUEOS_DB_POOL_SIZE": "1", key_file_var(): key, APP_DSN_ENV: self.dsn["app"], **extra}
            with ApiProcess(case) as process:
                o = process.wait()
                assert o.booted, f"API did not boot (rc={o.returncode}, {o.refused_checks()})"
                p = Principals.load()
                p.tenant_a, p.tenant_b = str(TA), str(TB)
                cast = Cast(SimpleNamespace(api_url=process.url), p)
                cast.log = lambda: process.read("stdout") + process.read("stderr")
                cast.pid = o.pid
                cast.port = process.port
                yield cast

    # -- content ------------------------------------------------------------------------------------
    def edit_event(self, event: str, *, payload: str | None = None, **columns: Any) -> None:
        """Turn a committed, waiting event into one that the API never writes, in the ledger and the queue alike.
        ``payload`` is an SQL expression over the old ``payload``."""
        sets = [f"{name} = '{value}'" for name, value in columns.items()] + ([f"payload = {payload}"] if payload else [])
        for table in ("domain_events", "outbox_events"):
            self.db.sql(f"UPDATE {table} SET {', '.join(sets)} WHERE id = '{event}';")

    def event_of(self, goal: str, version: int = 1) -> str:
        return next(e.id for e in self.queue().values() if (e.goal, e.version) == (goal, version))

    def end_leases(self) -> None:
        """What the end of a lease looks like (design 3.6); one test waits for a real one."""
        self.db.sql("UPDATE outbox_events SET claimed_until = now() WHERE claimed_until > now() AND published_at IS NULL;")

    def ready_now(self) -> None:
        self.db.sql("UPDATE outbox_events SET next_attempt_at = now() WHERE next_attempt_at > now() AND published_at IS NULL "
                    "AND quarantined_at IS NULL;")

    # -- evidence -----------------------------------------------------------------------------------
    def queue(self) -> dict[str, SimpleNamespace]:
        rows = self.db.sql(
            "SELECT id, tenant_id, aggregate_id, aggregate_version, published_at IS NOT NULL, coalesce(delivered_by, ''), attempts, "
            "claimed_until IS NOT NULL AND claimed_until > now(), claim_token IS NOT NULL, coalesce(quarantine_reason, ''), "
            "coalesce(last_error_code, ''), published_at FROM outbox_events ORDER BY occurred_at, id")
        names = "id tenant goal version published receipt attempts leased claimed quarantine error published_at".split()
        out = {}
        for row in rows:
            e = SimpleNamespace(**dict(zip(names, row, strict=True)))
            e.version, e.attempts = int(e.version), int(e.attempts)
            e.published, e.leased, e.claimed = e.published == "t", e.leased == "t", e.claimed == "t"
            out[e.id] = e
        return out

    def inbox(self) -> Counter:
        return Counter(tuple(r) for r in self.db.sql("SELECT tenant_id, consumer, event_id FROM consumer_inbox"))

    def goals(self) -> list[list[str]]:
        """Everything a delivery must not touch."""
        return self.db.sql("SELECT 'g', md5(string_agg(g::text, '|' ORDER BY id)) FROM goals g UNION ALL "
                           "SELECT 'd', md5(string_agg(d::text, '|' ORDER BY id)) FROM domain_events d UNION ALL "
                           "SELECT 'a', md5(string_agg(a::text, '|' ORDER BY id)) FROM audit_log a UNION ALL "
                           "SELECT 'k', md5(string_agg(k::text, '|' ORDER BY tenant_id, k::text)) FROM goal_requests k UNION ALL "
                           "SELECT 't', md5(string_agg(t::text, '|' ORDER BY id)) FROM tenants t")

    def delivered_exactly_once(self, *, told: bool = True) -> None:
        """Assertions for K1 to K8 (design section 4): all published with a receipt, one inbox row each and no other.
        ``told=False``: the test wrote the receipts itself, so no consumer has told Temporal anything."""
        q = self.queue()
        assert q and all(e.published and e.receipt == CONSUMER and not e.claimed for e in q.values()), vars(next(
            (e for e in q.values() if not e.published), next(iter(q.values()))))
        assert self.inbox() == Counter({(e.tenant, CONSUMER, e.id): 1 for e in q.values()})
        # the effect since S03: one workflow run per goal, told about each version at least once and about nothing else
        versions: dict[str, set[int]] = {}
        for e in q.values():
            versions.setdefault(workflow_id(e.tenant, e.goal), set()).add(e.version)
        assert not told or self.temporal.told(versions) == {i: (1, v) for i, v in versions.items()}
        wrong = self.db.sql(  # per goal, version N was processed before N + 1
            "SELECT a.id FROM outbox_events a JOIN outbox_events b ON b.aggregate_id = a.aggregate_id AND "
            "b.aggregate_version = a.aggregate_version + 1 JOIN consumer_inbox i ON i.event_id = a.id "
            "JOIN consumer_inbox j ON j.event_id = b.id WHERE i.processed_at > j.processed_at")
        assert wrong == [], f"versions out of order: {wrong}"


def history(bench: Bench, cast: Cast, *, tenant: str = "a", versions: int = 1, marker: str | None = None) -> str:
    """A goal with this many events, through the API: created, then paused and resumed in turn. Only a goal that was
    paused while ``running`` can be resumed, and no S02 path starts a goal, so its row is put there first (fixture goal)."""
    goal = cast.goal(tenant, marker)
    if versions > 2:
        bench.db.sql(f"UPDATE goals SET status = 'running' WHERE id = '{goal}';")
    own = cast.own if tenant == "a" else cast.own_b
    for version in range(2, versions + 1):
        command, status = ("pause", "paused") if version % 2 == 0 else ("resume", "running")
        applied(own.send(goal, command_body(command, version - 1)), status=status, version=version)
    return goal
