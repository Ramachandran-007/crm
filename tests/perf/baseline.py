#!/usr/bin/env python3
"""Performance baseline of one or more checkouts on this machine (S02-T10; QA-owned). Not a test: no limit, no verdict.

    python3 tests/perf/baseline.py --tree s01=/path/to/worktree --tree s02=/path/to/worktree --rounds 5 --out raw.json

Each tree needs its own root ``.venv`` (``uv sync --locked --all-packages --all-extras``). Standard library only.

For every round and tree the script starts a fresh throwaway stack with the tree's own ``tests/fixtures/fi_stack.sh``,
runs one API process of that tree with its default settings, measures, and removes the stack. The order of the trees
turns round after every round. Measured: POST /v1/goals; and where the tree has them, the pause command, the event
read, and the relay (draining a backlog; delay per event while goals arrive at a steady rate). Every answer must have
the expected status, or the run stops.

Clients are separate processes with one kept-open connection each. They share the machine with the API and PostgreSQL.
Relay times come from the server: commit time of the consumer's inbox row against commit time of the event's ledger row
(``track_commit_timestamp``, switched on for every tree alike). The operator SQL runs inside the stack's container.

The script notes other test runs and containers on the machine while it measures. Such a round is marked ``disturbed``.
"""

from __future__ import annotations

import argparse
import http.client
import json
import multiprocessing as mp
import os
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

PROJECT = "revenueos-fi-perf"
FOREIGN = ("pytest", "gate-s01.sh", "gate-fi.sh", "gate-a07.sh", "fi_stack.sh", "uv sync")


def free_ports(n: int) -> list[int]:
    socks = [socket.socket() for _ in range(n)]
    for s in socks:
        s.bind(("127.0.0.1", 0))
    ports = [s.getsockname()[1] for s in socks]
    for s in socks:
        s.close()
    return ports


def percentile(values: list[float], q: float) -> float:
    """Nearest rank."""
    v = sorted(values)
    return v[max(0, -(-len(v) * q // 100).__int__() - 1)]


def summary(values: list[float]) -> dict:
    return {"n": len(values), "median": statistics.median(values), "p95": percentile(values, 95), "max": max(values)}


class Watch(threading.Thread):
    """Looks for other heavy work every 2 s."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.seen: set[str] = set()
        self.done = threading.Event()

    def look(self) -> set[str]:
        found = set()
        for p in Path("/proc").iterdir():
            if p.name.isdigit():
                try:
                    cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
                except OSError:
                    continue
                if any(f in cmd for f in FOREIGN) and PROJECT not in cmd and "baseline.py" not in cmd:
                    found.add(cmd[:100].strip())
        out = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True, text=True).stdout
        return found | {n for n in out.split() if not n.startswith((PROJECT, "revenueos-local-"))}

    def run(self) -> None:
        while not self.done.wait(2):
            self.seen |= self.look()


class Stack:
    def __init__(self, tree: Path) -> None:
        self.tree = tree
        self.state = tree / "build" / "fi" / PROJECT
        pg, api, faulty = free_ports(3)
        self.pg = pg
        self.base = [str(tree / "tests/fixtures/fi_stack.sh"), "--project", PROJECT, "--pg-port", str(pg), "--api-port", str(api),
                     "--faulty-port", str(faulty)]

    def fi(self, command: str) -> None:
        p = subprocess.run([*self.base, command], capture_output=True, text=True, timeout=400)
        if p.returncode:
            raise RuntimeError(f"fi_stack.sh {command} failed: {p.stderr[-600:]}")

    def cfg(self, name: str) -> str:
        for line in (self.state / "compose.env").read_text().splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1]
        raise KeyError(name)

    def sql(self, statement: str) -> list[list[str]]:
        command = 'exec psql -X -q -A -t -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$REVENUEOS_TEST_DB"'
        p = subprocess.run(["docker", "exec", "-i", f"{PROJECT}-postgres-1", "bash", "-c", command], input=statement,
                           capture_output=True, text=True, timeout=120)
        if p.returncode:
            raise RuntimeError(p.stderr[-400:])
        return [line.split("|") for line in p.stdout.splitlines() if line]

    def url(self, user: str, password: str) -> str:
        return f"postgresql://{user}:{password}@127.0.0.1:{self.pg}/{self.cfg('REVENUEOS_TEST_DB')}"

    def up(self) -> None:
        self.fi("up")
        self.sql("ALTER SYSTEM SET track_commit_timestamp = on;")
        self.fi("restart")
        for name in ("api", "faulty"):  # they run with a pool of one connection
            pid = int((self.state / f"{name}.pid").read_text())
            os.killpg(pid, signal.SIGTERM)
            while Path(f"/proc/{pid}").exists() and "Z" not in Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1][:3]:
                time.sleep(0.05)
            (self.state / f"{name}.pid").unlink()
        if self.sql("SHOW track_commit_timestamp;") != [["on"]]:
            raise RuntimeError("track_commit_timestamp is off")

    def environment(self, **extra: str) -> dict[str, str]:
        return {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/root"), "LANG": "C.UTF-8", "REVENUEOS_ENV": "test", **extra}

    def start_api(self) -> tuple[subprocess.Popen, int]:
        port = free_ports(1)[0]
        env = self.environment(REVENUEOS_APP_DATABASE_URL=self.url("revenueos_app", self.cfg("REVENUEOS_APP_PASSWORD")),
                               REVENUEOS_MIGRATION_DB_ROLE=self.cfg("REVENUEOS_OWNER_USER"), REVENUEOS_API_HOST="127.0.0.1",
                               REVENUEOS_API_PORT=str(port))
        with open(self.state / "perf-api.log", "ab") as log:
            p = subprocess.Popen([self.tree / ".venv/bin/revenueos-api"], env=env, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
        for _ in range(200):
            try:
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                c.request("GET", "/health/ready")
                if c.getresponse().status == 200:
                    return p, port
            except OSError:
                time.sleep(0.1)
        p.kill()
        raise RuntimeError("the API did not become ready")

    def tokens(self) -> list[str]:
        p = subprocess.run([self.tree / ".venv/bin/revenueos-dev-token", "env", "--seed-env-file", str(self.state / "seed.env")],
                           env=self.environment(), capture_output=True, text=True, check=True)
        found = dict(line.split("=", 1) for line in p.stdout.splitlines() if "=" in line)
        return [found["REVENUEOS_TOKEN_TENANT_A"], found["REVENUEOS_TOKEN_TENANT_B"]]

    def start_relay(self, *args: str) -> subprocess.Popen:
        env = self.environment(REVENUEOS_APP_DATABASE_URL=self.url("revenueos_app", self.cfg("REVENUEOS_APP_PASSWORD")),
                               REVENUEOS_RELAY_DATABASE_URL=self.url("revenueos_relay", self.cfg("REVENUEOS_RELAY_PASSWORD")))
        with open(self.state / "perf-relay.log", "ab") as log:
            return subprocess.Popen([self.tree / ".venv/bin/revenueos-relay", *args], env=env, stdout=log, stderr=log,
                                    stdin=subprocess.DEVNULL)


# -- load -------------------------------------------------------------------------------------------------
def _client(port: int, requests: list[tuple], expected: int, interval: float, barrier, out) -> None:
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    c.connect()
    barrier.wait()
    start = time.perf_counter()
    rows = []
    for i, (method, path, headers, body, token) in enumerate(requests):
        if interval:
            time.sleep(max(0.0, start + i * interval - time.perf_counter()))
        t0 = time.perf_counter()
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        data = r.read()
        t1 = time.perf_counter()
        if r.status != expected:
            out.put(("error", f"{method} {path}: {r.status} {data[:200]!r}"))
            return
        rows.append((t0, t1, json.loads(data).get("goal_id"), token))
    out.put(("ok", rows))


def load(port: int, requests: list[tuple], expected: int, clients: int, interval: float = 0) -> tuple[dict, list[tuple]]:
    """(summary in ms, [(goal, token)]). perf_counter is one clock for all processes of a Linux machine."""
    ctx = mp.get_context("fork")
    barrier, out = ctx.Barrier(clients), ctx.Queue()
    procs = [ctx.Process(target=_client, args=(port, requests[i::clients], expected, interval, barrier, out)) for i in range(clients)]
    for p in procs:
        p.start()
    answers = [out.get(timeout=600) for _ in procs]
    for p in procs:
        p.join()
    errors = [a[1] for a in answers if a[0] == "error"]
    if errors:
        raise RuntimeError(errors[0])
    rows = [row for a in answers for row in a[1]]
    result = summary([(t1 - t0) * 1000 for t0, t1, *_ in rows])
    result |= {"clients": clients, "per_second": len(rows) / (max(r[1] for r in rows) - min(r[0] for r in rows))}
    return result, [(goal, token) for *_, goal, token in rows]


def headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "Idempotency-Key": f"perf-{uuid.uuid4().hex}"}


def goal_requests(tokens: list[str], n: int) -> list[tuple]:
    deadline = (datetime.now(UTC) + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for i in range(n):
        body = {
            "intent": f"Prepare a permitted B2B manufacturing services prospecting campaign [perf-{uuid.uuid4().hex}]",
            "goal_type": "research_accounts", "industry_pack": "b2b_technology_services@0.1.0",
            "target": {"industry": "electronics_manufacturing", "region": "Tamil Nadu, India"},
            "success": {"qualified_accounts": 30, "verified_meetings": 5},
            "execution": {"outbound_enabled": False, "max_research_sources": 100, "max_model_spend_minor": 20000, "currency": "INR",
                          "deadline": deadline}}
        token = tokens[i % len(tokens)]
        out.append(("POST", "/v1/goals", headers(token), json.dumps(body).encode(), token))
    return out


def pause_requests(goals: list[tuple]) -> list[tuple]:
    body = json.dumps({"command": "pause", "expected_row_version": 1, "reason_code": "operator_request"}).encode()
    return [("POST", f"/v1/goals/{g}/commands", headers(t), body, t) for g, t in goals]


def read_requests(goals: list[tuple]) -> list[tuple]:
    return [("GET", f"/v1/goals/{g}/events", {"Authorization": f"Bearer {t}"}, None, t) for g, t in goals]


# -- relay ------------------------------------------------------------------------------------------------
WAITING = "SELECT count(*) FROM outbox_events WHERE published_at IS NULL;"
DELAYS = """
SELECT extract(epoch FROM pg_xact_commit_timestamp(i.xmin) - pg_xact_commit_timestamp(d.xmin)) * 1000
  FROM consumer_inbox i JOIN domain_events d ON d.id = i.event_id WHERE d.occurred_at >= '{since}';
"""
SPAN = """
SELECT count(*), extract(epoch FROM max(pg_xact_commit_timestamp(xmin)) - min(pg_xact_commit_timestamp(xmin))) FROM consumer_inbox;
"""


def drain(stack: Stack) -> dict:
    """One ``revenueos-relay --once`` with default settings on everything the load left behind."""
    waiting = int(stack.sql(WAITING)[0][0])
    t0 = time.perf_counter()
    rc = stack.start_relay("--once").wait(900)
    wall = time.perf_counter() - t0
    n, span = stack.sql(SPAN)[0]
    if rc or int(n) != waiting or stack.sql(WAITING) != [["0"]]:
        raise RuntimeError(f"relay --once: exit {rc}, {n} of {waiting} delivered")
    return {"n": waiting, "seconds": float(span), "per_second": (waiting - 1) / float(span), "process_seconds": wall}


def delay(stack: Stack, port: int, tokens: list[str], n: int, rate: float) -> dict:
    """A relay that is already running and idle; goals arrive one at a time at ``rate`` per second."""
    relay = stack.start_relay()
    try:
        load(port, goal_requests(tokens, 5), 202, 1)  # it has started once these are delivered
        end = time.monotonic() + 60
        while stack.sql(WAITING) != [["0"]]:
            if time.monotonic() > end or relay.poll() is not None:
                raise RuntimeError(f"the relay did not deliver (exit {relay.poll()})")
            time.sleep(0.5)
        since = stack.sql("SELECT clock_timestamp();")[0][0]
        load(port, goal_requests(tokens, n), 202, 1, 1 / rate)
        while stack.sql(WAITING) != [["0"]]:
            if time.monotonic() > end + n / rate:
                raise RuntimeError("events left behind")
            time.sleep(0.5)
        values = [float(r[0]) for r in stack.sql(DELAYS.format(since=since))]
    finally:
        relay.send_signal(signal.SIGTERM)
        rc = relay.wait(60)
    if rc or len(values) != n:
        raise RuntimeError(f"relay exit {rc}, {len(values)} of {n} delays")
    return summary(values) | {"rate": rate}


# -- one round --------------------------------------------------------------------------------------------
def measure(tree: Path, args: argparse.Namespace) -> dict:
    stack, watch, out = Stack(tree), Watch(), {}
    has_s02 = (tree / ".venv/bin/revenueos-relay").exists()
    try:
        stack.up()
        api, port = stack.start_api()
        watch.seen |= watch.look()
        watch.start()
        out["load_before"] = os.getloadavg()[0]
        try:
            tokens = stack.tokens()
            _, warm = load(port, goal_requests(tokens, args.warmup), 202, 4)
            if has_s02:  # the two other routes warm up on the warm-up goals
                load(port, pause_requests(warm), 200, 4)
                load(port, read_requests(warm), 200, 4)
            goals = {}
            for clients in args.clients:
                out[f"post_goal_c{clients}"], goals[clients] = load(port, goal_requests(tokens, args.requests), 202, clients)
            if has_s02:
                for clients in args.clients:
                    out[f"pause_c{clients}"], _ = load(port, pause_requests(goals[clients]), 200, clients)
                for clients in args.clients:
                    out[f"event_read_c{clients}"], _ = load(port, read_requests(goals[clients]), 200, clients)
                out["relay_drain"] = drain(stack)
                out["relay_delay"] = delay(stack, port, tokens, args.delay_events, args.delay_rate)
        finally:
            api.send_signal(signal.SIGTERM)
            api.wait(30)
        watch.done.set()
        watch.join()
        out["disturbed_by"] = sorted(watch.seen | watch.look())
        return out
    finally:
        watch.done.set()
        stack.fi("down")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tree", action="append", required=True, metavar="NAME=PATH")
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--requests", type=int, default=1000, help="for each route and number of clients")
    ap.add_argument("--clients", type=int, nargs="+", default=[1, 8])
    ap.add_argument("--warmup", type=int, default=200)
    ap.add_argument("--delay-events", type=int, default=300)
    ap.add_argument("--delay-rate", type=float, default=10.0, help="goals per second")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if shutil.which("docker") is None:
        ap.error("docker is needed")
    trees = {name: Path(path).resolve() for name, path in (t.split("=", 1) for t in args.tree)}
    results = []
    for number in range(1, args.rounds + 1):
        order = list(trees) if number % 2 else list(reversed(trees))
        for name in order:
            started = datetime.now(UTC).isoformat(timespec="seconds")
            row = {"round": number, "tree": name, "started": started, **measure(trees[name], args)}
            results.append(row)
            args.out.write_text(json.dumps(results, indent=1), encoding="utf-8")
            short = {k: round(v["per_second"] if "drain" in k else v["median"], 2) for k, v in row.items() if isinstance(v, dict)}
            print(f"round {number} {name}: {short}{' DISTURBED ' + str(row['disturbed_by']) if row['disturbed_by'] else ''}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
