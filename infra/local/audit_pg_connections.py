#!/usr/bin/env python3
"""Superuser-use audit over PostgreSQL connection logs (S01-SEC-19; A-13; S01-ratified §5.1(4)).

Reads the postgres container log of a run that used the gate/CI override
(infra/local/docker-compose.gate.yml: ``log_connections=on``,
``log_line_prefix='%m [%p] %h %u@%d '``) and FAILS if any forbidden DB user (the local
bootstrap superuser) had a session, or even attempted one, from a host other than ``[local]``.

``[local]`` (Unix socket inside the container) is allowed only for container init and the
inspector fixture (ADR-Q2, owner-approved). Everything the app, the migrator, the seed and the
tests do goes over TCP, so any forbidden user on a non-``[local]`` host is a violation.

Positive controls (so the audit can never pass vacuously):
  * at least one ``connection received:`` line (log_connections was really on);
  * at least one ``connection authorized: user=<app role>`` line from a non-``[local]`` host
    (the app role did connect over TCP during the run, so the log covers the run).

Usage:
  docker compose ... logs --no-log-prefix postgres > pg.log
  audit_pg_connections.py pg.log [--app-user revenueos_app] [--forbidden-users a,b]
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
from collections.abc import Iterable
from dataclasses import dataclass

# '%m [%p] %h %u@%d '  ->  "2026-12-12 08:21:31.130 UTC [58] [local] user@db LOG:  ..."
PREFIX = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)? \S+) \[(?P<pid>\d+)\] "
    r"(?P<host>\S*) (?P<user>[^@\s]*)@(?P<db>\S*) (?P<level>[A-Z]+):\s+(?P<msg>.*)$"
)
AUTHORIZED = re.compile(r"^connection authorized: user=(?P<user>\S+)")
AUTHENTICATED = re.compile(r'^connection authenticated: user="(?P<user>[^"]*)"')
AUTH_FAILED = re.compile(r'authentication failed for user "(?P<user>[^"]*)"')


@dataclass(frozen=True)
class Result:
    violations: list[str]
    received: int
    app_tcp_authorized: int
    parsed: int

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


def audit(lines: Iterable[str], *, app_user: str, forbidden: Iterable[str]) -> Result:
    forbidden_set = set(forbidden)
    violations: list[str] = []
    received = app_tcp = parsed = 0
    for n, raw in enumerate(lines, 1):
        m = PREFIX.match(raw.rstrip("\n"))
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
        auth = AUTHORIZED.match(msg)
        if auth and auth["user"] == app_user and not local:
            app_tcp += 1
    return Result(violations, received, app_tcp, parsed)


def report(res: Result, app_user: str) -> int:
    for v in res.violations:
        print(f"VIOLATION {v}")
    print(
        f"superuser-use-audit: {res.parsed} log line(s) parsed, {res.received} connection(s) received, "
        f"{res.app_tcp_authorized} {app_user} TCP session(s), {len(res.violations)} violation(s)"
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
    tcp_su = [f"{ts} [11] 127.0.0.1 {su}@revenueos_test LOG:  connection authorized: user={su} database=x"]
    tcp_su_failed = [f'{ts} [12] 10.0.0.5 {su}@postgres FATAL:  password authentication failed for user "{su}"']
    tcp_pg = [f"{ts} [13] 172.18.0.1 postgres@postgres LOG:  connection authorized: user=postgres database=postgres"]
    cases = {
        "clean: app over TCP, superuser only over [local]": (app_ok + local_su, 0),
        "superuser session over TCP": (app_ok + tcp_su, 1),
        "failed superuser attempt over TCP": (app_ok + tcp_su_failed, 1),
        "'postgres' user over TCP": (app_ok + tcp_pg, 1),
        "positive control: no app TCP session": (local_su, 2),
        "positive control: logging off (no lines)": ([], 2),
    }
    failed = 0
    for name, (lines, want) in cases.items():
        got = audit(lines, app_user="revenueos_app", forbidden=["revenueos_local_superuser", "postgres"]).code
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
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.logfile:
        ap.error("logfile is required (or --self-test)")
    forbidden = [u.strip() for u in args.forbidden_users.split(",") if u.strip()]
    try:
        if args.logfile == "-":
            res = audit(sys.stdin, app_user=args.app_user, forbidden=forbidden)
        else:
            with open(args.logfile, encoding="utf-8", errors="replace") as fh:
                res = audit(fh, app_user=args.app_user, forbidden=forbidden)
    except OSError as exc:
        print(f"superuser-use-audit: cannot read log: {exc}", file=sys.stderr)
        return 2
    return report(res, args.app_user)


if __name__ == "__main__":
    sys.exit(main())
