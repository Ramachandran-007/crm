#!/usr/bin/env python3
"""S01-SEC-21 (CI job ``migration-safety-scan``): no BYPASSRLS, and no other RLS or role
weakening, in any migration (S01-ratified D-06: "A CI check fails if any migration
contains BYPASSRLS"; D-05).

Scans EVERY file under each ``migrations`` directory below the given roots (default
``packages/persistence``): Alembic ``versions/**``, ``env.py``, templates, and any
``.sql`` they load. Comments are included. Case-insensitive.

  Pass 1: raw text.
  Pass 2: text with every quote, ``+``, whitespace and line break removed, so a split
          token such as  "BYPASS" "RLS"  or  'BYPASS' + 'RLS'  is still found.
          (Pass 2 only uses single-token patterns; multi-word patterns would produce
          false positives such as "INSERT INTO public" -> "INTOPUBLIC".)
  Pass 3: reviewed lists (SR-80, SR-86; S02-SEC-56). Each SQL text is read from the file: from
          Python string literals (joined literals are joined, a name that is assigned one
          constant string is replaced by it) or from the .sql text. Then:
            * every CREATE, ALTER or DROP POLICY must equal a statement in the lists below, name
              and text (docs/architecture/S02_DB_RELAY_DESIGN.md section 1.4);
            * every GRANT must give no more than section 1.2 allows; a table-wide right where the
              design has a column list is a finding;
            * the relay and purge policies, and the two delivery receipt constraints, may be named only in
              0003, the monitor policies (docs/decisions/S03-ratified.md section 2) only in 0004 and, for its
              two new tables, in 0005, and the agent policies and the month policy
              (docs/decisions/S04-ratified.md section 2) only in 0005; each file is known by its path, and
              drops them only in its downgrade. CASCADE, disabled
              triggers and session_replication_role are findings, because they remove or skip a
              constraint without naming it.
          A statement that is in the raw file but not in a readable SQL text (a comment, a name
          built at run time) is a finding too. Write such statements as literals.

  Files: the repository's own versions folder holds exactly the reviewed migrations (REVIEWED_FILES), each
          pinned by its sha256. A changed, an additional and a missing file are findings.

The lists below are a second, independent copy of the design tables. The first is
``revenueos_persistence.role_catalog``, which a test compares with the live database. To widen
access, both copies must change in a review. A text scan cannot see SQL that is assembled so that
no keyword appears in the file; the live comparison is the check for that.

Exit codes: 0 clean; 1 findings (every offending file is named); 2 nothing to scan
(a scan of zero files must never pass vacuously).

Usage: check_migrations.py [--migrations-dir DIR ...] [ROOT ...]
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import re
import sys
from collections.abc import Iterator
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

PASS1: dict[str, re.Pattern[str]] = {
    "BYPASSRLS": re.compile(r"BYPASSRLS", re.I),
    "NOFORCE": re.compile(r"\bNOFORCE\b", re.I),
    "NO FORCE ROW LEVEL SECURITY": re.compile(r"\bNO\s*FORCE\s+ROW\s+LEVEL\s+SECURITY", re.I),
    "DISABLE ROW LEVEL SECURITY": re.compile(r"\bDISABLE\s+ROW\s+LEVEL\s+SECURITY", re.I),
    "SUPERUSER": re.compile(r"SUPERUSER", re.I),
    "CREATE ROLE": re.compile(r"\bCREATE\s+ROLE\b", re.I),
    "ALTER ROLE": re.compile(r"\bALTER\s+ROLE\b", re.I),
    "SECURITY DEFINER": re.compile(r"\bSECURITY\s+DEFINER\b", re.I),
    "row_security": re.compile(r"row_security", re.I),
    "revenueos_qa_inspector": re.compile(r"revenueos_qa_inspector", re.I),
    "TO PUBLIC": re.compile(r"\bTO\s+PUBLIC\b", re.I),
    "GRANT DELETE/TRUNCATE/ALL": re.compile(
        r"\bGRANT\s+(?:[A-Z_]+(?:\s*\([^)]*\))?\s*,\s*)*(?:DELETE|TRUNCATE|ALL)\b", re.I
    ),
}
PASS2: dict[str, re.Pattern[str]] = {
    "BYPASSRLS (split)": re.compile(r"BYPASSRLS", re.I),
    "SUPERUSER (split)": re.compile(r"SUPERUSER", re.I),
    "SECURITY DEFINER (split)": re.compile(r"SECURITYDEFINER", re.I),
    "NO FORCE ROW LEVEL SECURITY (split)": re.compile(r"NOFORCEROWLEVELSECURITY", re.I),
    "DISABLE ROW LEVEL SECURITY (split)": re.compile(r"DISABLEROWLEVELSECURITY", re.I),
    "row_security (split)": re.compile(r"ROW_SECURITY", re.I),
    "revenueos_qa_inspector (split)": re.compile(r"REVENUEOS_QA_INSPECTOR", re.I),
}
_COLLAPSE = re.compile(r"[\"'`+\s]+")
SKIP_DIRS = {"__pycache__"}


# ---- pass 3: reviewed policies, grants and receipt constraints --------------------------------
# 0003 alone may hold the role-bound policies and drop the receipt. The trust belongs to this path in
# this repository, never to a file name (SR-96). The bytes are pinned too: a change to 0003 is a
# finding even if the lists below were changed with it. The second pin is in
# packages/persistence/tests/test_schema_contract.py.
VERSIONS = REPO / "packages/persistence/src/revenueos_persistence/migrations/versions"
FILE_0003 = VERSIONS / "0003_s02_events.py"
# The same for 0004 and the monitor policies. A new text of 0004 needs a new review and a new pin, here
# and in test_schema_contract.py.
FILE_0004 = VERSIONS / "0004_s03_operations.py"
# The same for 0005, the agent role and the month counter.
FILE_0005 = VERSIONS / "0005_s04_planner.py"
# 0001 builds its four policies in a loop. The file is frozen, so its loop text is accepted for
# exactly these bytes and for no other file.
FROZEN_0001_SHA256 = "ec9997e534f8551d7adea805a5019b42191d850104bed440346bcb89991bbf83"
# Everything that the versions folder may hold, byte for byte (S03-SEC-03). A new migration is a finding until it has
# been reviewed and stands here.
REVIEWED_FILES = {
    "0001_a07_tenant_tables_rls.py": FROZEN_0001_SHA256,
    "0002_goal_status_paused_budget.py": "eb8f7f8a24c7f81b05c9f03ff9ac09f7e0e244bc11dba547f5934ca8b81bb5d2",
    FILE_0003.name: "b6f9972d9df725296e880ccebe0c9c13e19accfa02e53ab171b0991b03df3d81",
    FILE_0004.name: "d913569c526487dd15d6017676ed85c213906cec3fc3633e775300e52e791f3a",
    FILE_0005.name: "71f35f51a89452a975a19902075cc69a6f6ce5b9b91e38df3917c28dfcdbe0b2",
}
_D05 = "nullif(current_setting('app.tenant_id', true), '')::uuid"
LOOP_POLICY_0001 = (
    "create policy {table}_tenant_isolation on {table} using ({key} = {tenant_expr}) with check ({key} = {tenant_expr})"
).replace("{tenant_expr}", _D05)

ROLE_POLICIES: dict[str, str] = {
    "outbox_events_relay": (
        "create policy outbox_events_relay on outbox_events for all to revenueos_relay "
        "using (published_at is null or published_at = now()) with check (published_at is null or published_at = now())"
    ),
    "outbox_events_relay_limit": (
        "create policy outbox_events_relay_limit on outbox_events as restrictive for all to revenueos_relay "
        "using (published_at is null or published_at = now()) with check (published_at is null or published_at = now())"
    ),
    "outbox_events_relay_no_release": (
        "create policy outbox_events_relay_no_release on outbox_events as restrictive for update to revenueos_relay "
        "using (quarantined_at is null) with check (true)"
    ),
    "outbox_events_relay_bounded_wait": (
        "create policy outbox_events_relay_bounded_wait on outbox_events as restrictive for update to revenueos_relay "
        "using (true) with check (next_attempt_at <= now() + interval '300 seconds' "
        "and (claimed_until is null or claimed_until <= now() + interval '300 seconds'))"
    ),
    "goal_requests_purge": (
        "create policy goal_requests_purge on goal_requests for delete to revenueos_purge using (expires_at <= now())"
    ),
    "goal_requests_purge_limit": (
        "create policy goal_requests_purge_limit on goal_requests as restrictive for delete to revenueos_purge "
        "using (expires_at <= now())"
    ),
}
# D-53: all rows of these four tables, for SELECT; the two restrictive policies take every write away.
MONITOR_TABLES = ("outbox_events", "consumer_inbox", "goals", "tenants")
MONITOR_TABLES_0005 = ("agent_runs", "usage_settlements")


def _monitor_policies(tables: tuple[str, ...]) -> set[str]:
    return {
        text.format(t=t)
        for t in tables
        for text in (
            "create policy {t}_monitor on {t} for select to revenueos_monitor using (true)",
            "create policy {t}_monitor_limit on {t} as restrictive for all to revenueos_monitor using (true) with check (false)",
            "create policy {t}_monitor_no_delete on {t} as restrictive for delete to revenueos_monitor using (false)",
        )
    }


MONITOR_POLICIES = _monitor_policies(MONITOR_TABLES)
MONITOR_POLICY_DROP = {
    f"drop policy {t}_{name} on {t}" for t in MONITOR_TABLES for name in ("monitor", "monitor_limit", "monitor_no_delete")
}
# SR-133 and SR-142: what limits the agent role besides the tenant policy, table by table.
_SEES_A_RUN = "using (exists (select 1 from agent_runs r where r.tenant_id = "
AGENT_POLICIES: dict[str, tuple[str, str]] = {  # name -> (table, the rest of the statement)
    "agent_runs_agent_open": (
        "agent_runs",
        "as restrictive for all to revenueos_agent using (expires_at > clock_timestamp() and not exists ("
        "select 1 from model_calls c where c.tenant_id = agent_runs.tenant_id and c.goal_id = agent_runs.goal_id "
        "and c.phase = agent_runs.phase and c.run_no = agent_runs.run_no and (c.finished_at is not null "
        "or c.claimed_by <> 'agent' or c.started_at <= clock_timestamp() - interval '150 seconds')))",
    ),
    "goals_agent_open": (
        "goals", f"as restrictive for all to revenueos_agent {_SEES_A_RUN}goals.tenant_id and r.goal_id = goals.id))",
    ),
    "tenants_agent_open": ("tenants", f"as restrictive for all to revenueos_agent {_SEES_A_RUN}tenants.id))"),
    "goal_plans_agent_open": (
        "goal_plans",
        f"as restrictive for all to revenueos_agent {_SEES_A_RUN}goal_plans.tenant_id and r.goal_id = goal_plans.goal_id))",
    ),
    "tool_calls_agent_open": (
        "tool_calls",
        f"as restrictive for all to revenueos_agent {_SEES_A_RUN}tool_calls.tenant_id and r.goal_id = tool_calls.goal_id))",
    ),
    "model_calls_agent_recent": (
        "model_calls",
        "as restrictive for select to revenueos_agent using (started_at > clock_timestamp() - interval '450 seconds')",
    ),
    "model_calls_agent_claim": (
        "model_calls",
        "as restrictive for insert to revenueos_agent with check (claimed_by = 'agent' and exists ("
        "select 1 from agent_runs r where r.tenant_id = model_calls.tenant_id and r.goal_id = model_calls.goal_id "
        "and r.phase = model_calls.phase and r.run_no = model_calls.run_no "
        "and r.expires_at >= clock_timestamp() + interval '150 seconds'))",
    ),
    "model_calls_agent_once": (
        "model_calls",
        "as restrictive for update to revenueos_agent using (finished_at is null and claimed_by = 'agent' "
        "and started_at > clock_timestamp() - interval '150 seconds') with check (finished_at is not null "
        "and finished_at between started_at and clock_timestamp() and outcome is not null)",
    ),
}
POLICIES_0005 = {
    "upgrade": _monitor_policies(MONITOR_TABLES_0005)
    | {f"create policy {name} on {table} {rest}" for name, (table, rest) in AGENT_POLICIES.items()}
    # The one table without a tenant: for the app role only, so that no other role sees the sum.
    | {"create policy spend_months_app on spend_months for all to revenueos_app using (true) with check (true)"},
    "downgrade": {f"drop policy {name} on {table}" for name, (table, _) in AGENT_POLICIES.items()},
}
_BACKFILL_TABLES = ("outbox_events", "domain_events")
BACKFILL_CREATE = {
    f"create policy m0003_backfill on {t} for all to current_user using (true) with check (true)" for t in _BACKFILL_TABLES
}
BACKFILL_DROP = {f"drop policy m0003_backfill on {t}" for t in _BACKFILL_TABLES}
ROLE_POLICY_DROP = {
    f"drop policy {name} on {'goal_requests' if name.startswith('goal_requests') else 'outbox_events'}"
    for name in ROLE_POLICIES
}

_ENVELOPE = frozenset(
    "id tenant_id event_type event_version aggregate_type aggregate_id aggregate_version occurred_at "
    "correlation_id causation_id actor_type actor_id trace_id payload".split()
)
_RELAY_WRITE = frozenset(
    "published_at delivered_by attempts claim_token claimed_until next_attempt_at last_error_code "
    "quarantined_at quarantine_reason".split()
)
_RELAY_READ = _RELAY_WRITE | frozenset(
    "id tenant_id aggregate_type aggregate_id aggregate_version occurred_at".split()
)
_GOAL_TRANSITION = frozenset("status row_version updated_at status_entered_at interrupted_status".split())
_RUN_KEY = frozenset("tenant_id goal_id phase run_no".split())
_APP, _RELAY, _MONITOR = "revenueos_app", "revenueos_relay", "revenueos_monitor"
_AGENT = "revenueos_agent"
# (role, table, privilege) -> None for a table-wide right, else the columns it may name. The purge
# role is absent on purpose: operator step B gives its one right, never a migration (D-37).
GRANTABLE: dict[tuple[str, str, str], frozenset[str] | None] = {
    (_APP, "tenants", "select"): None,
    (_APP, "goals", "select"): None,
    (_APP, "goals", "insert"): None,
    (_APP, "goals", "update"): _GOAL_TRANSITION,
    (_APP, "goal_requests", "select"): None,
    (_APP, "goal_requests", "insert"): None,
    (_APP, "outbox_events", "select"): None,
    (_APP, "outbox_events", "insert"): _ENVELOPE,
    (_APP, "domain_events", "select"): None,
    (_APP, "domain_events", "insert"): None,
    (_APP, "consumer_inbox", "select"): None,
    (_APP, "consumer_inbox", "insert"): None,
    (_APP, "audit_log", "insert"): None,
    (_APP, "alembic_version", "select"): None,
    (_RELAY, "outbox_events", "select"): _RELAY_READ,
    (_RELAY, "outbox_events", "update"): _RELAY_WRITE,
    # S03: one row per effect, never changed and never deleted by the app role
    (_APP, "goal_operations", "select"): None,
    (_APP, "goal_operations", "insert"): None,
    # S03-ratified section 2, column for column
    (_MONITOR, "outbox_events", "select"): frozenset(
        "id tenant_id aggregate_id occurred_at published_at delivered_by quarantined_at".split()
    ),
    (_MONITOR, "consumer_inbox", "select"): frozenset("tenant_id consumer event_id".split()),
    (_MONITOR, "goals", "select"): frozenset(
        "id tenant_id status deadline created_at status_entered_at interrupted_status".split()  # the last one: S04
    ),
    (_MONITOR, "tenants", "select"): frozenset("id status".split()),
    # S04-ratified section 2.2, column for column
    (_MONITOR, "usage_settlements", "select"): _RUN_KEY | {"outcome", "created_at"},
    (_MONITOR, "agent_runs", "select"): _RUN_KEY | {"expires_at"},
    # S04: rows are only added. Every time comes from a default (SR-145), and a counter starts at 0.
    (_APP, "agent_runs", "select"): None,
    (_APP, "agent_runs", "insert"): _RUN_KEY | frozenset(
        "agent agent_version model_id prompt_revision release_hash rights estimate_minor day_start month_start".split()
    ),
    (_APP, "model_calls", "select"): None,
    (_APP, "model_calls", "insert"): _RUN_KEY | {"claimed_by"},
    (_APP, "usage_settlements", "select"): None,
    (_APP, "usage_settlements", "insert"): _RUN_KEY | {"outcome", "reserved_minor", "charged_minor"},
    (_APP, "goal_plans", "select"): None,
    (_APP, "goal_plans", "insert"): frozenset("tenant_id goal_id plan_no plan".split()),
    (_APP, "tool_calls", "select"): None,
    (_APP, "tool_calls", "insert"): _RUN_KEY | {"tool", "arguments", "result"},
    (_APP, "policy_decisions", "select"): None,
    (_APP, "policy_decisions", "insert"): _RUN_KEY
    | frozenset(
        "decision_phase decision reason tool tier actor_type actor_id on_behalf_of policy_version arguments_hash".split()
    ),
    (_APP, "spend_days", "select"): None,
    (_APP, "spend_days", "insert"): frozenset({"tenant_id", "window_start"}),
    (_APP, "spend_days", "update"): frozenset({"used_minor"}),
    (_APP, "spend_months", "select"): None,
    (_APP, "spend_months", "insert"): frozenset({"window_start"}),
    (_APP, "spend_months", "update"): frozenset({"used_minor"}),
    (_APP, "tenants", "update"): frozenset({"effect_lock"}),
    # S04-ratified section 2.1, column for column. Nothing else, on any table.
    (_AGENT, "agent_runs", "select"): _RUN_KEY | frozenset(
        "agent agent_version model_id prompt_revision release_hash expires_at".split()
    ),
    (_AGENT, "goals", "select"): frozenset(
        "id tenant_id status deadline goal_type goal_spec original_intent".split()
    ),
    (_AGENT, "tenants", "select"): frozenset("id status".split()),
    (_AGENT, "goal_plans", "select"): frozenset("tenant_id goal_id plan_no plan".split()),
    (_AGENT, "tool_calls", "select"): _RUN_KEY | {"tool", "arguments", "result"},
    (_AGENT, "model_calls", "select"): _RUN_KEY | {"claimed_by", "started_at", "finished_at"},
    (_AGENT, "model_calls", "insert"): _RUN_KEY | {"claimed_by"},
    (_AGENT, "model_calls", "update"): frozenset(
        "finished_at outcome refusal_code tokens_in tokens_out answer".split()
    ),
}
# S01 gave the app role a table-wide INSERT here; only 0001 and the 0003 downgrade may write that.
S01_OUTBOX_INSERT = (_APP, "outbox_events", "insert")

RECEIPT_CONSTRAINTS = ("outbox_events_published_needs_receipt", "outbox_events_receipt_fk")

_POLICY = re.compile(r"\b(?:create|alter|drop)\s+policy\b", re.I)
_GRANT = re.compile(r"\bgrant\s+(?:select|insert|update|delete|truncate|references|trigger|all|\{|[a-z_]+\s+to)\b", re.I)
_SKIPS_CONSTRAINT = re.compile(
    r"\bdrop\b[^;]*\bcascade\b|\bon\s+(?:delete|update)\s+cascade\b|\bdisable\s+trigger\b|\bsession_replication_role\b", re.I
)
_POLICY_SQUASHED = re.compile(r"(?:create|alter|drop)policy", re.I)
_GRANT_STATEMENT = re.compile(r"grant (?P<rights>.+?) on (?:table )?(?P<tables>[a-z0-9_., ]+) to (?P<role>[a-z0-9_{}]+)")
_RIGHT = re.compile(r"\s*([a-z]+)\s*(?:\(([^()]*)\))?\s*(?:,|$)")


class Sql:
    """One SQL text of a migration file, and the function it stands in ("" outside a function)."""

    def __init__(self, text: str, function: str) -> None:
        self.text, self.function = text, function


def _constant_names(tree: ast.Module) -> dict[str, ast.expr]:
    """Module-level names that are bound exactly once in the whole file."""
    bound: dict[str, int] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bound[node.id] = bound.get(node.id, 0) + 1
        elif isinstance(node, ast.arg):
            bound[node.arg] = bound.get(node.arg, 0) + 1
        elif isinstance(node, ast.Global):
            for name in node.names:
                bound[name] = bound.get(name, 0) + 1
    out: dict[str, ast.expr] = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            if bound.get(stmt.targets[0].id) == 1:
                out[stmt.targets[0].id] = stmt.value
    return out


def _render(node: ast.expr, names: dict[str, ast.expr], depth: int = 0) -> str | None:
    """The string that ``node`` builds, with ``{source}`` for each part that is not constant."""
    if depth > 20:
        return None
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.Name) and node.id in names:
        return _render(names[node.id], names, depth + 1)
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            inner = v.value if isinstance(v, ast.FormattedValue) else v
            plain = not isinstance(v, ast.FormattedValue) or (v.conversion == -1 and v.format_spec is None)
            text = _render(inner, names, depth + 1) if plain else None
            parts.append(text if text is not None else "{" + ast.unparse(inner) + "}")
        return "".join(parts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _render(node.left, names, depth + 1), _render(node.right, names, depth + 1)
        if left is None and right is None:
            return None
        return (left if left is not None else "{" + ast.unparse(node.left) + "}") + (
            right if right is not None else "{" + ast.unparse(node.right) + "}"
        )
    return None


def _python_sql(tree: ast.Module) -> Iterator[Sql]:
    names = _constant_names(tree)

    def visit(node: ast.AST, function: str) -> Iterator[Sql]:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = function or node.name
        if isinstance(node, (ast.Constant, ast.JoinedStr, ast.BinOp)):
            text = _render(node, names)
            if text is not None:
                yield Sql(text, function)
                return
        for child in ast.iter_child_nodes(node):
            yield from visit(child, function)

    yield from visit(tree, "")


def _statements(sql: Sql) -> Iterator[str]:
    for part in sql.text.split(";"):
        flat = re.sub(r"\s+", " ", part).strip().lower()
        flat = flat.replace("( ", "(").replace(" )", ")")
        if flat:
            yield flat


def _policy_allowed(statement: str, function: str, path: Path, frozen_0001: bool) -> bool:
    if frozen_0001 and statement == LOOP_POLICY_0001:
        return True
    m = re.match(r"create policy ([a-z0-9_]+)_tenant_isolation on ([a-z0-9_]+) ", statement)
    if m and m[1] == m[2]:
        key = "id" if m[1] == "tenants" else "tenant_id"
        return statement == (
            f"create policy {m[1]}_tenant_isolation on {m[1]} using ({key} = {_D05}) with check ({key} = {_D05})"
        )
    is_0003 = path == FILE_0003
    if path == FILE_0004:
        return statement in {"upgrade": MONITOR_POLICIES, "downgrade": MONITOR_POLICY_DROP}.get(function, set())
    if path == FILE_0005:
        return statement in POLICIES_0005.get(function, set())
    if is_0003 and function == "upgrade":
        return statement in BACKFILL_CREATE | BACKFILL_DROP or statement in ROLE_POLICIES.values()
    return is_0003 and function == "downgrade" and statement in ROLE_POLICY_DROP


def _grant_allowed(statement: str, s01_insert_ok: bool) -> bool:
    m = _GRANT_STATEMENT.fullmatch(statement)
    if not m:
        return False
    role = _APP if m["role"] == "{app}" else m["role"]
    rights, pos = [], 0
    while pos < len(m["rights"]):
        right = _RIGHT.match(m["rights"], pos)
        if not right:
            return False
        rights.append((right[1], None if right[2] is None else {c.strip() for c in right[2].split(",")}))
        pos = right.end()
    for table in (t.strip().removeprefix("public.") for t in m["tables"].split(",")):
        for privilege, columns in rights:
            key = (role, table, privilege)
            if key not in GRANTABLE:
                return False
            allowed = GRANTABLE[key]
            if allowed is None or (columns is None and key == S01_OUTBOX_INSERT and s01_insert_ok):
                continue
            if columns is None or not columns <= allowed:
                return False
    return bool(rights)


def scan_reviewed(path: Path, raw: bytes) -> list[str]:
    """Pass 3. One finding per statement, so that a count of findings means something."""
    hits: list[str] = []
    text = raw.decode("utf-8", errors="replace")
    digest = hashlib.sha256(raw).hexdigest()
    frozen_0001 = digest == FROZEN_0001_SHA256
    is_0003 = path.resolve() == FILE_0003
    if path.parent.resolve() == VERSIONS and digest != REVIEWED_FILES.get(path.name, digest):
        hits.append(f"{path.name[:4]} IS NOT THE REVIEWED FILE (sha256)")
    if path.suffix == ".py":
        try:
            sqls = list(_python_sql(ast.parse(text)))
        except (SyntaxError, ValueError):
            return [*hits, "UNREADABLE PYTHON"]
    else:
        sqls = [Sql(re.sub(r"--[^\n]*", " ", text), "")]

    policies_read, backfill = 0, {"create": 0, "drop": 0}
    receipt_named = dict.fromkeys(RECEIPT_CONSTRAINTS, False)
    receipt_ok = {c: is_0003 for c in RECEIPT_CONSTRAINTS}
    for sql in sqls:
        policies_read += len(_POLICY_SQUASHED.findall(_COLLAPSE.sub("", sql.text)))
        for st in _statements(sql):
            if _POLICY.search(st):
                if not _policy_allowed(st, sql.function, path.resolve(), frozen_0001):
                    hits.append(f"POLICY NOT REVIEWED: {st[:90]}")
                elif "m0003_backfill" in st:
                    backfill[st.split()[0]] += 1
            if _GRANT.search(st):
                s01 = frozen_0001 or (is_0003 and sql.function in {"downgrade", "_privileges_of_0002"})
                if not _grant_allowed(st, s01):
                    hits.append(f"GRANT NOT REVIEWED: {st[:90]}")
            if _SKIPS_CONSTRAINT.search(st):
                hits.append(f"CONSTRAINT REMOVED OR SKIPPED UNSEEN: {st[:90]}")
            for c in RECEIPT_CONSTRAINTS:
                dropped = re.search(rf"\bconstraint\s+(?:if\s+exists\s+)?\"?{c}\b", st) and re.search(r"\bdrop\b", st)
                if dropped and sql.function != "downgrade":
                    receipt_ok[c] = False
            if re.search(r"\bdrop\s+(?:column\s+)?(?:if\s+exists\s+)?delivered_by\b", st) and not (
                is_0003 and sql.function == "downgrade"
            ):
                hits.append("RECEIPT COLUMN DROPPED: delivered_by")
    collapsed = _COLLAPSE.sub("", text).lower()
    for c in RECEIPT_CONSTRAINTS:
        receipt_named[c] = c in collapsed
        if receipt_named[c] and not receipt_ok[c]:
            hits.append(f"RECEIPT CONSTRAINT TOUCHED: {c}")
    if len(_POLICY_SQUASHED.findall(collapsed)) > policies_read:
        hits.append("POLICY STATEMENT OUTSIDE READABLE SQL TEXT")
    if backfill["create"] != backfill["drop"]:
        hits.append("BACKFILL POLICY NOT DROPPED IN THE SAME FILE")
    if is_0003 and any(c not in collapsed for c in RECEIPT_CONSTRAINTS):
        hits.append("RECEIPT CONSTRAINT MISSING FROM 0003")
    return hits


def find_migration_files(roots: list[Path], explicit_dirs: list[Path]) -> list[Path]:
    dirs = list(explicit_dirs)
    for root in roots:
        if root.is_dir():
            dirs += [d for d in root.rglob("migrations") if d.is_dir() and not (set(d.parts) & {".venv", "node_modules"})]
    files: set[Path] = set()
    for d in dirs:
        for f in d.rglob("*"):
            if f.is_file() and not (set(f.parts) & SKIP_DIRS) and f.suffix not in {".pyc"}:
                files.add(f)
    return sorted(files)


def versions_folder() -> Iterator[tuple[Path, str]]:
    """What is there although nobody reviewed it, and what is not there. Links and folders count too."""
    there = {p.name for p in VERSIONS.iterdir()} - SKIP_DIRS if VERSIONS.is_dir() else set()
    for name in sorted(there - REVIEWED_FILES.keys()):
        yield VERSIONS / name, "NOT A REVIEWED MIGRATION (after its review, add its sha256 to REVIEWED_FILES)"
    for name in sorted(REVIEWED_FILES.keys() - there):
        yield VERSIONS / name, "A REVIEWED MIGRATION IS MISSING"


def scan_text(text: str) -> list[str]:
    hits = [name for name, rx in PASS1.items() if rx.search(text)]
    collapsed = _COLLAPSE.sub("", text)
    hits += [name for name, rx in PASS2.items() if rx.search(collapsed) and name.split(" (")[0] not in hits]
    return hits


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--migrations-dir", action="append", type=Path, default=[], help="scan this directory directly")
    ap.add_argument("roots", nargs="*", type=Path, help="search for 'migrations' dirs below these (default packages/persistence)")
    args = ap.parse_args(argv)
    roots = args.roots or ([] if args.migrations_dir else [REPO / "packages" / "persistence"])
    files = find_migration_files(roots, args.migrations_dir)
    if not files:
        print("migration-safety-scan: NOTHING SCANNED (no migration files found); refusing to pass", file=sys.stderr)
        return 2
    findings = 0
    if any(f.resolve().is_relative_to(VERSIONS.parent) for f in files):  # not for a folder of a test
        for f, hit in versions_folder():
            print(f"FINDING {f}: {hit}")
            findings += 1
    for f in files:
        try:
            raw = f.read_bytes()
        except OSError as exc:
            print(f"ERROR {f}: {exc}")
            findings += 1
            continue
        for hit in scan_text(raw.decode("utf-8", errors="replace")) + scan_reviewed(f, raw):
            print(f"FINDING {f}: {hit}")
            findings += 1
    print(f"migration-safety-scan: {len(files)} file(s) scanned, {findings} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
