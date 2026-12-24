#!/usr/bin/env python3
"""S01 demo steps (ROS-009; kickoff §4 "EXIT S01"): goal intake through the REAL API over HTTP.

Run only by infra/local/demo-s01.sh (`make demo`), on the dedicated gate stack (blank tmpfs database,
synthetic tenants). Every check prints what it did, the expected result and the actual result; a
check passes only when the two are equal.

    demo_s01.py before-restart --state FILE   steps 1-5 (writes FILE: ids, body, check counts)
    demo_s01.py after-restart  --state FILE   steps 6-7 and the check totals (reads FILE)
    demo_s01.py rows                          counts + rows only (manual look after KEEP=1)

It writes nothing to the database except through `POST /v1/goals`. Rows are read with the read-only
D-06 inspector role (never the superuser; the app role cannot read across tenants).

Env (from run-with-env.sh --dsns inspector and tests/fixtures/qa_gate_env.sh): REVENUEOS_API_URL,
REVENUEOS_TOKEN_TENANT_A/_B, REVENUEOS_TENANT_A_ID/_B_ID, REVENUEOS_INSPECTOR_DATABASE_URL. `rows` needs
only the inspector URL (tenant ids: environment, else infra/local/.state/demo-s01-seed.env).
Tokens, passwords and database URLs are never printed or written to FILE.

Exit: before-restart 0 = go on (failed checks are counted in FILE), 1 = cannot go on;
      after-restart  0 = every check of both phases as expected, 1 = at least one differs;
      rows           0.
REVENUEOS_DEMO_SELFTEST_FAIL=1 (self-test of the demo itself): check 4.2 expects the WRONG status 200
on purpose, so the run must end FAIL with exit 1.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import psycopg

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "docs" / "contracts" / "examples" / "goal_create.valid.json"
SEED_ENV = ROOT / "infra" / "local" / ".state" / "demo-s01-seed.env"  # tenant ids only (revenueos-seed)
KEY = "demo-s01-goal-0001"  # fixed: the database is blank on every run
ONE_EACH = "goals=1, goal_requests=1, outbox_events=1"

COUNTS_SQL = """
SELECT 'goals', count(*), count(*) FILTER (WHERE tenant_id = %(a)s), count(*) FILTER (WHERE tenant_id = %(b)s)
  FROM goals
UNION ALL
SELECT 'goal_requests', count(*), count(*) FILTER (WHERE tenant_id = %(a)s),
       count(*) FILTER (WHERE tenant_id = %(b)s)
  FROM goal_requests
UNION ALL
SELECT 'outbox_events', count(*), count(*) FILTER (WHERE tenant_id = %(a)s),
       count(*) FILTER (WHERE tenant_id = %(b)s)
  FROM outbox_events
"""
ROWS_SQL = {
    "goals": """
        SELECT id, tenant_id, status, goal_type, industry_pack, requested_by, original_intent, outbound_enabled,
               max_model_spend_minor, currency, row_version, created_at
          FROM goals ORDER BY created_at, id LIMIT 10""",
    "goal_requests": """
        SELECT id, tenant_id, idempotency_key, principal_id, left(request_fingerprint, 16) || '...' AS
               request_fingerprint, goal_id, response_status, created_at, expires_at
          FROM goal_requests ORDER BY created_at, id LIMIT 10""",
    "outbox_events": """
        SELECT id, tenant_id, event_type, event_version, aggregate_type, aggregate_id, aggregate_version,
               actor_type, actor_id, occurred_at, published_at, attempts
          FROM outbox_events ORDER BY occurred_at, id LIMIT 10""",
}


class Fatal(Exception):
    """The demo cannot go on (message is safe to print)."""


def env(name: str) -> str:
    value = (os.environ.get(name) or "").strip()
    if not value:
        raise Fatal(f"{name} is not set (run this through `make demo`)")
    return value


def tenant_id(letter: str) -> uuid.UUID:
    """Synthetic tenant id: from the environment (`make demo`), else from the demo's seed file (`rows`)."""
    name = f"REVENUEOS_TENANT_{letter}_ID"
    value = (os.environ.get(name) or "").strip()
    if not value and SEED_ENV.is_file():
        lines = SEED_ENV.read_text(encoding="utf-8").splitlines()
        value = next((ln.split("=", 1)[1].strip() for ln in lines if ln.startswith(f"{name}=")), "")
    try:
        return uuid.UUID(value)
    except ValueError:
        raise Fatal(f"{name} is not set and not in {SEED_ENV.relative_to(ROOT)} (run `make demo` first)") from None


# ---- database (read-only inspector) -----------------------------------------------------------
class Db:
    def __init__(self) -> None:
        self.tenant_a, self.tenant_b = tenant_id("A"), tenant_id("B")
        try:
            self.conn = psycopg.connect(env("REVENUEOS_INSPECTOR_DATABASE_URL"), autocommit=True, connect_timeout=10)
        except psycopg.Error as exc:  # the message could quote connection parameters: print the type only
            raise Fatal(f"cannot connect to PostgreSQL as the read-only inspector ({type(exc).__name__})") from None

    def counts(self) -> dict[str, tuple[int, int, int]]:
        """table -> (all tenants, tenant A, tenant B)."""
        rows = self.conn.execute(COUNTS_SQL, {"a": self.tenant_a, "b": self.tenant_b}).fetchall()
        return {str(r[0]): (int(r[1]), int(r[2]), int(r[3])) for r in rows}

    def totals(self) -> str:
        return ", ".join(f"{table}={n[0]}" for table, n in self.counts().items())

    def per_tenant(self) -> str:
        return "; ".join(f"{t}: all tenants={n[0]}, tenant A={n[1]}, tenant B={n[2]}" for t, n in self.counts().items())

    def rows(self, table: str) -> list[dict[str, Any]]:
        cur = self.conn.execute(ROWS_SQL[table])
        names = [c.name for c in cur.description or []]
        return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]

    def tenant_name(self, tenant_id: object) -> str:
        if tenant_id == self.tenant_a:
            return " (tenant A)"
        return " (tenant B)" if tenant_id == self.tenant_b else ""

    def print_rows(self) -> dict[str, list[dict[str, Any]]]:
        out = {}
        for table in ROWS_SQL:
            rows = out[table] = self.rows(table)
            print(f"\n  {table}: {len(rows)} row(s)")
            for i, row in enumerate(rows, 1):
                if len(rows) > 1:
                    print(f"    -- row {i}")
                for col, val in row.items():
                    shown = "(empty)" if val is None else val.isoformat() if isinstance(val, dt.datetime) else str(val)
                    if isinstance(val, bool):
                        shown = shown.lower()
                    print(f"    {col:<22} {shown}{self.tenant_name(val) if col == 'tenant_id' else ''}")
        return out


# ---- HTTP (loopback API only) -----------------------------------------------------------------
class Api:
    def __init__(self) -> None:
        self.url = env("REVENUEOS_API_URL")
        if not self.url.startswith(("http://127.0.0.1:", "http://localhost:")):
            raise Fatal("REVENUEOS_API_URL must be a loopback http URL")
        self.tokens = {"A": env("REVENUEOS_TOKEN_TENANT_A"), "B": env("REVENUEOS_TOKEN_TENANT_B")}

    def call(self, tenant: str, method: str, path: str, body: dict | None = None, key: str | None = None):
        """-> (HTTP status, parsed JSON object or {}). Status 0 = no HTTP response at all."""
        headers = {"Authorization": f"Bearer {self.tokens[tenant]}"}
        data = None
        if body is not None:
            data = json.dumps(body, separators=(",", ":")).encode()
            headers["Content-Type"] = "application/json"
        if key is not None:
            headers["Idempotency-Key"] = key
        req = urllib.request.Request(f"{self.url}{path}", data=data, method=method, headers=headers)  # noqa: S310
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 - loopback API URL only (checked above)
                status, raw = int(resp.status), resp.read()
        except urllib.error.HTTPError as exc:
            status, raw = int(exc.code), exc.read()
        except (urllib.error.URLError, OSError):
            return 0, {}
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = {}
        return status, parsed if isinstance(parsed, dict) else {}


# ---- report -----------------------------------------------------------------------------------
class Report:
    def __init__(self, passed: int = 0, failed: int = 0) -> None:
        self.passed, self.failed = passed, failed

    def step(self, number: int, title: str) -> None:
        print(f"\nStep {number}  {title}")

    def check(self, label: str, did: str, expected: str, actual: str, note: str = "") -> bool:
        ok = expected == actual
        self.passed += ok
        self.failed += not ok
        print(f"  {label}  did:      {did}")
        print(f"       expected: {expected}")
        print(f"       actual:   {actual}")
        if note:
            print(f"       note:     {note}")
        print(f"       result:   {'PASS' if ok else 'FAIL (actual differs from expected)'}")
        return ok


def http(status: int, /, **fields: object) -> str:
    """'HTTP 202, status "accepted"': the same formatter builds the expected and the actual text."""
    head = f"HTTP {status}" if status else "no HTTP response"
    return ", ".join([head] + [f'{k} "{v}"' for k, v in fields.items()])


def same_or(label: str, got: object, want: object) -> str:
    return f"the same {label}" if got == want and got is not None else f"{label} {got} (step 1: {want})"


def sans_request_id(body: dict) -> dict:
    return {k: v for k, v in body.items() if k != "request_id"}


def demo_body() -> dict:
    """The contract's valid example, as a synthetic demo goal with a deadline 30 days ahead (+05:30)."""
    goal = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    goal["intent"] = "S01 demo goal (synthetic): research permitted B2B accounts"
    goal["execution"]["deadline"] = (dt.datetime.now(ist) + dt.timedelta(days=30)).replace(microsecond=0).isoformat()
    return goal


# ---- phases -----------------------------------------------------------------------------------
def before_restart(state_file: Path) -> int:
    api, db, rep = Api(), Db(), Report()
    body = demo_body()
    selftest = os.environ.get("REVENUEOS_DEMO_SELFTEST_FAIL") == "1"

    rep.step(1, "Create a goal on a blank database (tenant A)")
    rep.check("1.1", "count rows in PostgreSQL before any request (read-only inspector role)",
              "goals=0, goal_requests=0, outbox_events=0", db.totals())
    status, first = api.call("A", "POST", "/v1/goals", body, KEY)
    goal_id, event_id = first.get("goal_id"), first.get("event_id")
    created = rep.check("1.2", f"POST /v1/goals as tenant A, Idempotency-Key {KEY}",
                        http(202, status="accepted"), http(status, status=first.get("status", "")),
                        f"goal_id {goal_id}, event_id {event_id}")
    if not (created and goal_id and event_id):
        raise Fatal("the goal was not accepted, so the remaining steps cannot run")
    rep.check("1.3", "count rows in PostgreSQL after the request", ONE_EACH, db.totals())

    rep.step(2, "Replay: the same request with the same Idempotency-Key")
    status, replay = api.call("A", "POST", "/v1/goals", body, KEY)
    rep.check("2.1", "POST /v1/goals again: same tenant, same key, same body",
              f"{http(202)}, the same goal_id, the same event_id",
              f"{http(status)}, {same_or('goal_id', replay.get('goal_id'), goal_id)}, "
              f"{same_or('event_id', replay.get('event_id'), event_id)}")
    rep.check("2.2", "count rows in PostgreSQL (no second goal, no second outbox row)", ONE_EACH, db.totals())

    rep.step(3, "The same Idempotency-Key with a changed body")
    changed = copy.deepcopy(body)
    changed["success"]["qualified_accounts"] += 1
    status, conflict = api.call("A", "POST", "/v1/goals", changed, KEY)
    rep.check("3.1", "POST /v1/goals: same tenant, same key, success.qualified_accounts changed",
              http(409, code="idempotency_key_conflict"), http(status, code=conflict.get("code", "")))
    rep.check("3.2", "count rows in PostgreSQL (nothing added)", ONE_EACH, db.totals())

    rep.step(4, "Tenant isolation: tenant B cannot see tenant A's goal")
    status, own = api.call("A", "GET", f"/v1/goals/{goal_id}")
    rep.check("4.1", "GET /v1/goals/<the demo goal> as tenant A (the owner)",
              http(200, status="accepted"), http(status, status=own.get("status", "")))
    cross_status, cross = api.call("B", "GET", f"/v1/goals/{goal_id}")
    if selftest:
        print("  SELF-TEST: check 4.2 expects the WRONG status 200 on purpose; it must be reported as FAIL.")
    rep.check("4.2", "GET /v1/goals/<the demo goal> as tenant B (another tenant)",
              http(200 if selftest else 404, code="not_found"), http(cross_status, code=cross.get("code", "")))
    status, missing = api.call("B", "GET", f"/v1/goals/{uuid.uuid4()}")
    same = bool(missing) and (status, sans_request_id(missing)) == (cross_status, sans_request_id(cross))
    rep.check("4.3", "GET /v1/goals/<an id that does not exist> as tenant B, compared with 4.2",
              f"{http(404)}, the same answer as 4.2 (only request_id differs)",
              f"{http(status)}, " + ("the same answer as 4.2 (only request_id differs)" if same
                                     else "a different answer than 4.2"),
              "another tenant's goal and a goal that does not exist look identical from outside")

    rep.step(5, "A forced error leaves no half-commit")
    print("  NOT SHOWN by this demo; shown by `make gate-fi`. The test-only fault hook needs a second API\n"
          "  process started with a fault setting, and failure injection runs on the throwaway stack only\n"
          "  (never on the local or gate stacks). `make gate-fi` checks: forced error -> 503, no goal,\n"
          "  no request and no outbox row.")

    state_file.write_text(json.dumps({
        "goal_id": goal_id, "event_id": event_id, "created_at": own.get("created_at"), "body": body,
        "passed": rep.passed, "failed": rep.failed,
    }, indent=1) + "\n", encoding="utf-8")
    return 0


def after_restart(state_file: Path) -> int:
    state = json.loads(state_file.read_text(encoding="utf-8"))
    goal_id, event_id = state["goal_id"], state["event_id"]
    api, db, rep = Api(), Db(), Report(int(state["passed"]), int(state["failed"]))

    rep.step(6, "The API process was restarted: the data is still there")
    status, again = api.call("A", "GET", f"/v1/goals/{goal_id}")
    rep.check("6.1", "GET /v1/goals/<the demo goal> as tenant A, from the NEW API process",
              f"{http(200, status='accepted')}, the same goal_id, the same created_at",
              f"{http(status, status=again.get('status', ''))}, {same_or('goal_id', again.get('goal_id'), goal_id)}, "
              f"{same_or('created_at', again.get('created_at'), state['created_at'])}")
    status, replay = api.call("A", "POST", "/v1/goals", state["body"], KEY)
    rep.check("6.2", "POST /v1/goals replay (same key, same body) to the NEW API process",
              f"{http(202)}, the same goal_id, the same event_id",
              f"{http(status)}, {same_or('goal_id', replay.get('goal_id'), goal_id)}, "
              f"{same_or('event_id', replay.get('event_id'), event_id)}")
    rep.check("6.3", "count rows in PostgreSQL (still one of each)", ONE_EACH, db.totals())

    rep.step(7, "The PostgreSQL rows (read with the read-only inspector role)")
    rep.check("7.1", "count rows per table and per tenant",
              "; ".join(f"{t}: all tenants=1, tenant A=1, tenant B=0" for t in ROWS_SQL), db.per_tenant())
    rows = db.print_rows()
    print()
    goal, request, event = (rows[t][0] if len(rows[t]) == 1 else {} for t in ROWS_SQL)
    facts = {
        "goals.id is the goal_id of step 1": str(goal.get("id")) == goal_id,
        "goal_requests.goal_id points at it": str(request.get("goal_id")) == goal_id,
        "outbox_events.aggregate_id points at it": str(event.get("aggregate_id")) == goal_id,
        "outbox_events.id is the event_id of step 1": str(event.get("id")) == event_id,
        "event_type is goal.created": event.get("event_type") == "goal.created",
        "all three rows belong to tenant A": {goal.get("tenant_id"), request.get("tenant_id"),
                                              event.get("tenant_id")} == {db.tenant_a},
    }
    rep.check("7.2", "compare the rows above with the API answers of step 1",
              "; ".join(facts), "; ".join(name if ok else f"NOT TRUE: {name}" for name, ok in facts.items()))

    print(f"\nChecks: {rep.passed} as expected, {rep.failed} different from expected. "
          "Step 5 is not shown here (see `make gate-fi`).")
    return 1 if rep.failed else 0


def rows_only() -> int:
    db = Db()
    print(f"Row counts: {db.per_tenant()}")
    db.print_rows()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="demo_s01.py", description="S01 demo steps (run through `make demo`).")
    parser.add_argument("phase", choices=("before-restart", "after-restart", "rows"))
    parser.add_argument("--state", type=Path, default=None, help="state file shared by the two phases (no secrets)")
    args = parser.parse_args()
    if args.phase != "rows" and args.state is None:
        parser.error("--state is required for before-restart and after-restart")
    try:
        if args.phase == "before-restart":
            return before_restart(args.state)
        if args.phase == "after-restart":
            return after_restart(args.state)
        return rows_only()
    except Fatal as exc:
        print(f"demo: CANNOT CONTINUE: {exc}", file=sys.stderr)
        return 1
    except psycopg.Error as exc:  # type only: never echo a driver message
        print(f"demo: CANNOT CONTINUE: PostgreSQL error while reading rows ({type(exc).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
