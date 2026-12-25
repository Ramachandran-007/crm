#!/usr/bin/env python3
"""Superuser-use audit over PostgreSQL connection logs (S01-SEC-19; A-13; S01-ratified §5.1(4)).

Reads the postgres container log of a run that used the gate/CI override
(infra/local/docker-compose.gate.yml: ``log_connections=on``,
``log_line_prefix='%m [%p] %h %u@%d '``) and FAILS if any forbidden DB user (the local
bootstrap superuser) had a session, or even attempted one, from a host other than ``[local]``.

``[local]`` (Unix socket inside the container) is allowed only for container init and the
inspector fixture (Q-61 (ADR-Q2), owner-approved). Everything the app, the migrator, the seed and the
tests do goes over TCP, so any forbidden user on a non-``[local]`` host is a violation.

Operator sessions (SR-12): every ``[local]`` session of a forbidden user is an OPERATOR session and is
counted and labelled. It is allowed only
  * during container init: log lines before the image entrypoint's
    ``PostgreSQL init process complete; ready for start up.`` marker (label ``init``), or
  * inside a documented operator-step window, ``--operator-windows FILE`` (lines
    ``LABEL START END``, ISO-8601 UTC, e.g. ``inspector 2026-12-12T10:07:29.101Z 2026-12-12T10:07:29.190Z``;
    written by gate-a07.sh step 6 and ``make inspector`` from the CONTAINER clock, so host/VM clock
    skew cannot cause false positives; ``--window-slack-ms`` (default 1000) absorbs log/exec latency),
and only with an allowed ``application_name`` (``--operator-app-names``, default ``psql``: what the
entrypoint and the Q-61 (ADR-Q2) fixtures use). Any other ``[local]`` line of a forbidden user (outside
every window, a non-UTC timestamp, or another/no application_name) is a violation. Windows that end
before init are harmless: no post-init line can fall inside them.

Positive controls (so the audit can never pass vacuously):
  * at least one ``connection received:`` line (log_connections was really on);
  * at least one ``connection authorized: user=<app role>`` line from a non-``[local]`` host
    (the app role did connect over TCP during the run, so the log covers the run).

Usage:
  docker compose ... logs --no-log-prefix postgres > pg.log
  audit_pg_connections.py pg.log [--app-user revenueos_app] [--forbidden-users a,b]
                           [--operator-windows FILE ...] [--operator-app-names psql] [--window-slack-ms 1000]
  audit_pg_connections.py --self-test

Forbidden users default to REVENUEOS_FORBIDDEN_DB_USERS or ``revenueos_local_superuser,postgres``.
Exit codes: 0 clean; 1 violation(s); 2 positive control missing / unreadable input.
Never prints passwords (connection logs do not contain them).
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

# '%m [%p] %h %u@%d '  ->  "2026-12-12 08:21:31.130 UTC [58] [local] user@db LOG:  ..."
PREFIX = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)? \S+) \[(?P<pid>\d+)\] "
    r"(?P<host>\S*) (?P<user>[^@\s]*)@(?P<db>\S*) (?P<level>[A-Z]+):\s+(?P<msg>.*)$"
)
AUTHORIZED = re.compile(r"^connection authorized: user=(?P<user>\S+)")
AUTHENTICATED = re.compile(r'^connection authenticated: user="(?P<user>[^"]*)"')
AUTH_FAILED = re.compile(r'authentication failed for user "(?P<user>[^"]*)"')
APP_NAME = re.compile(r"\bapplication_name=(?P<app>\S+)")
INIT_DONE = "PostgreSQL init process complete; ready for start up."
LOG_TS = re.compile(r"^(?P<dt>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)?) UTC$")
INIT_LABEL = "init"


@dataclass(frozen=True)
class Window:
    label: str
    start: datetime
    end: datetime


def parse_iso_utc(text: str) -> datetime:
    if not text.endswith("Z"):
        raise ValueError(f"timestamp {text!r} is not UTC (must end in Z)")
    return datetime.fromisoformat(text[:-1]).replace(tzinfo=UTC)


def load_windows(paths: Iterable[str]) -> list[Window]:
    windows: list[Window] = []
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            for n, line in enumerate(fh, 1):
                if not line.strip() or line.lstrip().startswith("#"):
                    continue
                parts = line.split()
                if len(parts) != 3 or not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", parts[0]) or parts[0] == INIT_LABEL:
                    raise ValueError(f"{path}:{n}: expected 'LABEL START END' (label [a-z][a-z0-9_-]*, not 'init')")
                start, end = parse_iso_utc(parts[1]), parse_iso_utc(parts[2])
                if end < start:
                    raise ValueError(f"{path}:{n}: window ends before it starts")
                windows.append(Window(parts[0], start, end))
    return windows


@dataclass(frozen=True)
class Result:
    violations: list[str]
    received: int
    app_tcp_authorized: int
    parsed: int
    operator_sessions: Counter[str] = field(default_factory=Counter)
    init_marker: bool = False

    @property
    def code(self) -> int:
        if self.violations:
            return 1
        if self.received == 0 or self.app_tcp_authorized == 0:
            return 2
        return 0


def default_forbidden() -> list[str]:
    raw = os.environ.get("REVENUEOS_FORBIDDEN_DB_USERS", "")
    return [u.strip() for u in raw.split(",") if u.strip()] or ["revenueos_local_superuser", "postgres"]


def audit(
    lines: Iterable[str],
    *,
    app_user: str,
    forbidden: Iterable[str],
    windows: Iterable[Window] = (),
    operator_apps: Iterable[str] = ("psql",),
    slack: timedelta = timedelta(milliseconds=1000),
) -> Result:
    forbidden_set = set(forbidden)
    windows = list(windows)
    apps = set(operator_apps)
    violations: list[str] = []
    sessions: Counter[str] = Counter()
    received = app_tcp = parsed = 0
    lines = [raw.rstrip("\n") for raw in lines]
    marker = next((i for i, line in enumerate(lines) if line.strip() == INIT_DONE), None)
    # No marker: the log does not show an init, so NO [local] line may be attributed to init.
    post_init = marker is None
    for n, line in enumerate(lines, 1):
        if marker is not None and n - 1 == marker:
            post_init = True
            continue
        m = PREFIX.match(line)
        if not m:
            continue
        parsed += 1
        host, msg = m["host"], m["msg"]
        local = host == "[local]"
        if msg.startswith("connection received:"):
            received += 1
        users = {m["user"]}
        for pat in (AUTHORIZED, AUTHENTICATED, AUTH_FAILED):
            hit = pat.search(msg)
            if hit:
                users.add(hit["user"])
        bad = sorted(u for u in users if u in forbidden_set)
        if bad and not local:
            violations.append(f"line {n}: forbidden user {','.join(bad)} from host {host or '?'} ({m['level']})")
        elif bad:  # SR-12: [local] = operator session; only at init or inside a documented window
            label = INIT_LABEL if not post_init else None
            if label is None:
                ts = LOG_TS.match(m["ts"])
                if not ts:
                    violations.append(f"line {n}: operator ([local]) line with non-UTC timestamp {m['ts']!r}; cannot place it")
                    continue
                at = datetime.fromisoformat(ts["dt"]).replace(tzinfo=UTC)
                label = next((w.label for w in windows if w.start - slack <= at <= w.end + slack), None)
                if label is None:
                    violations.append(
                        f"line {n}: operator ([local]) session line of {','.join(bad)} at {m['ts']} is outside "
                        "container init and every documented operator-step window"
                    )
                    continue
            starts = AUTHORIZED.match(msg) or AUTH_FAILED.search(msg)
            if starts:
                sessions[label] += 1
            if AUTHORIZED.match(msg):
                app = APP_NAME.search(msg)
                if not app or app["app"] not in apps:
                    violations.append(
                        f"line {n}: operator ([local]) session in '{label}' with application_name "
                        f"{app['app'] if app else '(none)'!r}, allowed {sorted(apps)}"
                    )
        auth = AUTHORIZED.match(msg)
        if auth and auth["user"] == app_user and not local:
            app_tcp += 1
    return Result(violations, received, app_tcp, parsed, sessions, marker is not None)


def report(res: Result, app_user: str) -> int:
    for v in res.violations:
        print(f"VIOLATION {v}")
    print(
        f"superuser-use-audit: {res.parsed} log line(s) parsed, {res.received} connection(s) received, "
        f"{res.app_tcp_authorized} {app_user} TCP session(s), {len(res.violations)} violation(s)"
    )
    by_label = ", ".join(f"{k} {v}" for k, v in sorted(res.operator_sessions.items())) or "none"
    print(
        f"superuser-use-audit: operator sessions ([local] superuser, Q-61 (ADR-Q2)): {sum(res.operator_sessions.values())} "
        f"({by_label}); init marker {'seen' if res.init_marker else 'NOT seen (all [local] lines need a window)'}"
    )
    if res.received == 0:
        print("POSITIVE CONTROL MISSING: no 'connection received' line; was log_connections=on (H-SEC-10)?")
    if res.app_tcp_authorized == 0:
        print(f"POSITIVE CONTROL MISSING: no '{app_user}' session over TCP; the log does not cover a run")
    return res.code


def self_test() -> int:
    ts = "2026-12-12 08:00:00.000 UTC"
    su = "revenueos_local_superuser"
    app_ok = [
        f"{ts} [10] 172.18.0.1 [unknown]@[unknown] LOG:  connection received: host=172.18.0.1 port=5",
        f"{ts} [10] 172.18.0.1 revenueos_app@revenueos_test LOG:  connection authorized: user=revenueos_app database=x",
    ]
    local_su = [
        f"{ts} [9] [local] [unknown]@[unknown] LOG:  connection received: host=[local]",
        f"{ts} [9] [local] {su}@postgres LOG:  connection authorized: user={su} database=postgres application_name=psql",
    ]
    init_done = ["PostgreSQL init process complete; ready for start up."]
    t_op = "2026-12-12 08:05:00.000 UTC"

    def op(app: str = "application_name=psql", when: str = t_op) -> list[str]:
        return [f"{when} [20] [local] {su}@revenueos_test LOG:  connection authorized: user={su} database=revenueos_test {app}".rstrip()]

    win = [Window("inspector", parse_iso_utc("2026-12-12T08:04:59.500Z"), parse_iso_utc("2026-12-12T08:05:00.500Z"))]
    early = [Window("inspector", parse_iso_utc("2026-12-12T08:01:00.000Z"), parse_iso_utc("2026-12-12T08:01:01.000Z"))]
    tcp_su = [f"{ts} [11] 127.0.0.1 {su}@revenueos_test LOG:  connection authorized: user={su} database=x"]
    tcp_su_failed = [f'{ts} [12] 10.0.0.5 {su}@postgres FATAL:  password authentication failed for user "{su}"']
    tcp_pg = [f"{ts} [13] 172.18.0.1 postgres@postgres LOG:  connection authorized: user=postgres database=postgres"]
    cases: dict[str, tuple[list[str], list[Window], int]] = {
        "clean: app over TCP, superuser only over [local] during init": (local_su + init_done + app_ok, [], 0),
        "superuser session over TCP": (local_su + init_done + app_ok + tcp_su, [], 1),
        "failed superuser attempt over TCP": (app_ok + tcp_su_failed, [], 1),
        "'postgres' user over TCP": (app_ok + tcp_pg, [], 1),
        "positive control: no app TCP session": (local_su + init_done, [], 2),
        "positive control: logging off (no lines)": ([], [], 2),
        "SR-12: [local] superuser after init, no operator window": (local_su + init_done + app_ok + op(), [], 1),
        "SR-12: [local] superuser inside the inspector window (psql)": (local_su + init_done + app_ok + op(), win, 0),
        "SR-12: [local] superuser outside the window": (local_su + init_done + app_ok + op(), early, 1),
        "SR-12: inside the window, other application_name": (
            local_su + init_done + app_ok + op("application_name=custom-tool"), win, 1),
        "SR-12: inside the window, no application_name": (local_su + init_done + app_ok + op(""), win, 1),
        "SR-12: [local] superuser, no init marker in the log": (local_su + app_ok, [], 1),
        "SR-12: non-UTC timestamp after init": (
            init_done + app_ok + op(when="2026-12-12 08:05:00.000 CET"), win, 1),
    }
    failed = 0
    for name, (lines, wins, want) in cases.items():
        got = audit(lines, app_user="revenueos_app", forbidden=["revenueos_local_superuser", "postgres"], windows=wins).code
        ok = got == want
        failed += not ok
        print(f"self-test {'ok  ' if ok else 'FAIL'} {name}: exit {got} (want {want})")
    print(f"superuser-use-audit self-test: {len(cases) - failed}/{len(cases)} ok")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("logfile", nargs="?", help="postgres log file ('-' for stdin)")
    ap.add_argument("--app-user", default=os.environ.get("REVENUEOS_APP_USER", "revenueos_app"))
    ap.add_argument("--forbidden-users", default=",".join(default_forbidden()))
    ap.add_argument("--operator-windows", action="append", default=[], metavar="FILE",
                    help="documented operator-step windows: lines 'LABEL START END' (ISO-8601 UTC, ...Z)")
    ap.add_argument("--operator-app-names", default="psql", help="comma list of allowed operator application_name values")
    ap.add_argument("--window-slack-ms", type=int, default=1000)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.logfile:
        ap.error("logfile is required (or --self-test)")
    forbidden = [u.strip() for u in args.forbidden_users.split(",") if u.strip()]
    apps = [a.strip() for a in args.operator_app_names.split(",") if a.strip()]
    if not 0 <= args.window_slack_ms <= 5000:
        ap.error("--window-slack-ms must be within 0..5000")
    slack = timedelta(milliseconds=args.window_slack_ms)
    try:
        windows = load_windows(args.operator_windows)
        for w in windows:
            print(f"superuser-use-audit: operator window '{w.label}' {w.start.isoformat()} .. {w.end.isoformat()}")
        if args.logfile == "-":
            res = audit(sys.stdin, app_user=args.app_user, forbidden=forbidden, windows=windows,
                        operator_apps=apps, slack=slack)
        else:
            with open(args.logfile, encoding="utf-8", errors="replace") as fh:
                res = audit(fh, app_user=args.app_user, forbidden=forbidden, windows=windows,
                            operator_apps=apps, slack=slack)
    except (OSError, ValueError) as exc:
        print(f"superuser-use-audit: cannot read input: {exc}", file=sys.stderr)
        return 2
    return report(res, args.app_user)


if __name__ == "__main__":
    sys.exit(main())
