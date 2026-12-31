"""The frozen values in the migrations equal the contracts package (no DB).

Plus a non-authoritative text-hygiene pre-check of the migration directory.
The authoritative CI scan is QA/Platform's S01-SEC-21; this only keeps the
implementer from shipping something that scan would obviously reject.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from datetime import UTC, datetime, timedelta
from importlib import resources
from pathlib import Path
from types import ModuleType

import pytest
from pydantic import TypeAdapter
from revenueos_contracts import (
    DIRECTOR_AGENT,
    MAX_ANSWER_BYTES,
    MAX_RUN_NO,
    MAX_STEP_ANSWER_BYTES,
    MAX_TOOL_RESULT_BYTES,
    MODEL_CALL_LIMIT_SECONDS,
    PHASE_PATTERN,
    REFUSAL_CODES,
    RUN_SECONDS,
    ActorRole,
    ClaimedBy,
    ModelCallOutcome,
    PolicyDecision,
    PolicyPhase,
    PolicyReasonCode,
    SettlementOutcome,
    SpecialistAgent,
    SpendWindow,
    SpendWindowZoneError,
    ToolName,
    columns,
    events,
    goals,
    idempotency,
    lifecycle,
    load_spend_window_zone,
    window_start_utc,
)
from revenueos_contracts._base import OpaqueId

from revenueos_persistence import role_catalog

PKG = Path(__file__).resolve().parents[1] / "src" / "revenueos_persistence"
MIGRATIONS = PKG / "migrations"
M0001 = MIGRATIONS / "versions" / "0001_a07_tenant_tables_rls.py"
M0002 = MIGRATIONS / "versions" / "0002_goal_status_paused_budget.py"
M0003 = MIGRATIONS / "versions" / "0003_s02_events.py"
M0004 = MIGRATIONS / "versions" / "0004_s03_operations.py"
M0005 = MIGRATIONS / "versions" / "0005_s04_planner.py"
S03_RULINGS = Path(__file__).resolve().parents[3] / "docs" / "decisions" / "S03-ratified.md"
S04_RULINGS = S03_RULINGS.with_name("S04-ratified.md")


def _load(path: Path = M0001) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_head_goal_status_matches_contract() -> None:
    """Status CHECK of 0002, unchanged by 0003, = contracts v0.3.0 GoalStatus: exactly 10 values incl. paused_budget."""
    head = _load(M0002)
    assert head.revision == "0002_paused_budget" and head.down_revision == "0001_a07"
    assert set(head.GOAL_STATUSES) == {s.value for s in lifecycle.GoalStatus}
    assert len(head.GOAL_STATUSES) == len(set(head.GOAL_STATUSES)) == 10
    assert "paused_budget" in head.GOAL_STATUSES


def test_0001_and_0002_frozen_sets_differ_only_by_paused_budget() -> None:
    m1, m2 = _load(M0001), _load(M0002)
    assert m2.GOAL_STATUSES_0001 == m1.GOAL_STATUSES  # downgrade restores exactly the 0001 CHECK
    assert set(m2.GOAL_STATUSES) - set(m1.GOAL_STATUSES) == {"paused_budget"}
    assert set(m1.GOAL_STATUSES) <= set(m2.GOAL_STATUSES)


def _names(columns_: str) -> list[str]:
    return [c.strip() for c in columns_.split(",")]


def test_0003_frozen_column_lists_match_contract() -> None:
    m = _load(M0003)
    assert m.revision == "0003_s02_events" and m.down_revision == "0002_paused_budget"
    for frozen, contract in (
        (m.ENVELOPE, columns.DOMAIN_EVENTS_COLUMNS),
        (m.RELAY_WRITE, events.OUTBOX_RELAY_COLUMNS),
        (m.RELAY_READ, columns.OUTBOX_RELAY_READ_COLUMNS),
        (m.GOAL_TRANSITION, columns.GOAL_TRANSITION_COLUMNS),
    ):
        assert set(_names(frozen)) == set(contract)
        assert len(_names(frozen)) == len(contract)
    assert m.OPAQUE_ID_RE == TypeAdapter(OpaqueId).json_schema()["pattern"]


def _ruled_monitor_columns() -> dict[str, set[str]]:
    """The column lists of the owner's ruling (S03-ratified section 2, D-53), read from its text."""
    (row,) = [line for line in S03_RULINGS.read_text().splitlines() if line.startswith("| `REVENUEOS_MONITOR_DATABASE_URL`")]
    listed = row.split("on these columns only:", 1)[1].split(". ", 1)[0]
    return {table: set(re.findall(r"`([a-z_]+)`", columns)) for table, columns in re.findall(r"`([a-z_]+)` \(([^)]*)\)", listed)}


def _expand(cell: str) -> tuple[str, ...]:
    """The columns that a table cell of S04-ratified section 2 lists. "key" stands for four of them."""
    named = re.findall(r"`([a-z_]+)`", cell)
    return (*(("tenant_id", "goal_id", "phase", "run_no") if re.search(r"\bkey\b", cell) else ()), *named)


def _ruled_s04() -> tuple[dict[tuple[str, str], set[str]], dict[str, set[str]]]:
    """Section 2.1 (agent role) and section 2.2 (what the monitor gets in addition), read from their text."""
    agent, monitor = S04_RULINGS.read_text().split("### 2.1 ", 1)[1].split("### 2.2 ", 1)
    monitor = monitor.split("\n## ", 1)[0]
    rights: dict[tuple[str, str], set[str]] = {}
    for table, privilege, cell in re.findall(r"^\| `([a-z_]+)` \| (SELECT|INSERT|UPDATE): ([^|]+) \|", agent, re.M):
        assert (table, privilege) not in rights
        rights[table, privilege] = set(_expand(cell))
    added = {t: set(_expand(cell)) for t, cell in re.findall(r"^\| `([a-z_]+)` \| ([^|]+) \|$", monitor, re.M)}
    return rights, added


def test_agent_columns_equal_the_ruling() -> None:
    """S04-ratified section 2.1, the catalog and migration 0005 name the same rights, nothing more (D-61)."""
    ruled, _ = _ruled_s04()
    assert len(ruled) == 8 and sum(map(len, ruled.values())) == 10 + 7 + 2 + 4 + 7 + 7 + 5 + 6
    assert {k: set(c) for k, c in role_catalog.AGENT_COLUMNS.items()} == ruled
    m = _load(M0005)
    assert m.revision == "0005" and m.down_revision == "0004"
    frozen = {
        ("agent_runs", "SELECT"): m.AGENT_RUNS,
        ("goals", "SELECT"): m.AGENT_GOALS,
        ("tenants", "SELECT"): m.AGENT_TENANTS,
        ("goal_plans", "SELECT"): m.AGENT_PLANS,
        ("tool_calls", "SELECT"): m.AGENT_TOOLS,
        ("model_calls", "SELECT"): m.AGENT_CLAIMS,
        ("model_calls", "INSERT"): m.CLAIM,
        ("model_calls", "UPDATE"): m.AGENT_FINISH,
    }
    assert {k: set(_names(c)) for k, c in frozen.items()} == ruled
    assert {(g.table, g.privilege) for g in role_catalog.GRANTS if g.role == role_catalog.AGENT_ROLE} == set(ruled)


def test_no_new_right_reaches_a_person_or_an_amount() -> None:
    """What both roles must never see, whatever the lists say (S04-ratified section 2)."""
    never = {"requested_by", "requested_roles", "estimate_minor", "reserved_minor", "charged_minor", "used_minor", "legal_name"}
    for role in (role_catalog.AGENT_ROLE, role_catalog.MONITOR_ROLE):
        readable = {g.column for g in role_catalog.GRANTS if g.role == role and g.privilege == "SELECT"}
        assert not readable & never and role_catalog.WHOLE_TABLE not in readable
    assert not any(g.column == "requested_roles" or (g.table, g.privilege) == ("goals", "DELETE") for g in role_catalog.GRANTS)


def test_value_lists_and_limits_of_0005_equal_the_contracts() -> None:
    """The migration holds literals, because it is frozen. Here they are compared with what the programs use."""
    raw = M0005.read_text()

    def listed(start: str) -> set[str]:
        """The quoted words of the first bracket after ``start``."""
        assert raw.count(start) == 1, start
        return set(re.findall(r"'([a-z_0-9A-Z.]+)'", raw.split(start, 1)[1].split(")", 1)[0]))

    m = _load(M0005)
    assert m.PHASE_RE == PHASE_PATTERN
    assert listed("claimed_by IN (") == {v.value for v in ClaimedBy}
    assert listed("outcome IN ('valid'") | {"valid"} == {v.value for v in ModelCallOutcome}
    assert listed("CHECK (refusal_code IN (") == {str(v.value) for v in REFUSAL_CODES} and len(REFUSAL_CODES) == 15
    assert listed("outcome IN ('measured'") | {"measured"} == {v.value for v in SettlementOutcome}
    assert listed("decision IN (") == {v.value for v in PolicyDecision}
    assert listed("decision_phase IN (") == {v.value for v in PolicyPhase}
    assert listed("reason IN (") == {v.value for v in PolicyReasonCode}
    assert listed("agent IN (") == {DIRECTOR_AGENT, *(v.value for v in SpecialistAgent)}
    tools = [set(re.findall(r"'([a-z_]+)'", found)) for found in re.findall(r"\btool IN \(([^)]*)\)", raw)]
    assert tools == [{v.value for v in ToolName}] * 2
    assert listed("requested_roles <@ ARRAY[") >= {r.value for r in ActorRole}
    assert set(re.findall(r"run_no BETWEEN 1 AND (\d+)", raw)) == {str(MAX_RUN_NO)}
    seconds = {int(n) for n in re.findall(r"interval '(\d+) seconds'", raw)}
    assert seconds == {MODEL_CALL_LIMIT_SECONDS, RUN_SECONDS} == {150, 450}
    # jsonb text has a space after each comma and colon: at most half as long again as the bytes that were read.
    assert (m.MAX_ANSWER_TEXT, m.MAX_TOOL_TEXT) == (MAX_ANSWER_BYTES * 3 // 2, MAX_TOOL_RESULT_BYTES * 3 // 2)
    assert MAX_STEP_ANSWER_BYTES <= MAX_TOOL_RESULT_BYTES  # so the arguments fit as well
    longest = "[" + ",".join("1" * 2000) + "]"
    assert len(json.dumps(json.loads(longest))) <= len(longest) * 3 // 2
    assert m.MAX_SAFE_INTEGER == 2**53 - 1
    assert m.OPAQUE_ID_RE.replace(":@", "@") == TypeAdapter(OpaqueId).json_schema()["pattern"].replace(":@", "@")


def test_monitor_columns_equal_the_ruling() -> None:
    """The rulings, the catalog and migrations 0004 and 0005 name the same tables and columns, nothing more."""
    ruled = _ruled_monitor_columns()
    assert set(ruled) == {"outbox_events", "consumer_inbox", "goals", "tenants"} and sum(map(len, ruled.values())) == 18
    _, added = _ruled_s04()
    m5 = _load(M0005)
    new = {"goals": m5.MONITOR_GOALS_NEW, "usage_settlements": m5.MONITOR_SETTLEMENTS, "agent_runs": m5.MONITOR_RUNS}
    assert {t: set(_names(c)) for t, c in new.items()} == added and sum(map(len, added.values())) == 1 + 6 + 5
    both = {t: ruled.get(t, set()) | added.get(t, set()) for t in ruled | added}
    assert {t: set(c) for t, c in role_catalog.MONITOR_COLUMNS.items()} == both
    m = _load(M0004)
    assert m.revision == "0004" and m.down_revision == "0003_s02_events"
    frozen = {
        "outbox_events": m.MONITOR_OUTBOX,
        "consumer_inbox": m.MONITOR_INBOX,
        "goals": m.MONITOR_GOALS,
        "tenants": m.MONITOR_TENANTS,
    }
    assert {t: set(_names(c)) for t, c in frozen.items()} == ruled
    assert {(g.table, g.privilege) for g in role_catalog.GRANTS if g.role == role_catalog.MONITOR_ROLE} == {
        (t, "SELECT") for t in both
    }


def test_reviewed_migrations_stay_byte_identical() -> None:
    """0001 to 0004 are reviewed and applied: a change would never run where they are applied.
    0003 to 0005 are also pinned in tests/ci/check_migrations.py (SR-96)."""
    assert hashlib.sha256(M0001.read_bytes()).hexdigest() == "ec9997e534f8551d7adea805a5019b42191d850104bed440346bcb89991bbf83"
    assert hashlib.sha256(M0002.read_bytes()).hexdigest() == "eb8f7f8a24c7f81b05c9f03ff9ac09f7e0e244bc11dba547f5934ca8b81bb5d2"
    assert hashlib.sha256(M0003.read_bytes()).hexdigest() == "b6f9972d9df725296e880ccebe0c9c13e19accfa02e53ab171b0991b03df3d81"
    assert hashlib.sha256(M0004.read_bytes()).hexdigest() == "d913569c526487dd15d6017676ed85c213906cec3fc3633e775300e52e791f3a"
    assert hashlib.sha256(M0005.read_bytes()).hexdigest() == "71f35f51a89452a975a19902075cc69a6f6ce5b9b91e38df3917c28dfcdbe0b2"


def test_s01_scope_matches_contract() -> None:
    m = _load()
    assert set(m.S01_GOAL_TYPES) == {t.value for t in goals.S01_GOAL_TYPES}
    assert m.S01_INDUSTRY_PACK == goals.S01_INDUSTRY_PACK


def test_actor_types_and_patterns_match_contract() -> None:
    m = _load()
    assert set(m.ACTOR_TYPES) == {a.value for a in events.ActorType}
    assert m.OPAQUE_ID_RE == TypeAdapter(OpaqueId).json_schema()["pattern"]
    ddl = "".join(m.DDL)
    assert f"idempotency_key ~ '{idempotency.IDEMPOTENCY_KEY_PATTERN}'" in ddl
    assert m.MAX_SAFE_INTEGER == 2**53 - 1


def test_retention_is_seven_days() -> None:
    assert idempotency.IDEMPOTENCY_RETENTION_DAYS == 7
    assert "interval '7 days'" in M0001.read_text()


# Patterns from S01_SECURITY_TEST_LIST S01-SEC-21 (pass 1: raw text, pass 2: quotes,
# '+', whitespace and line breaks removed). Comments are included in the scan.
_PASS1 = [
    r"BYPASSRLS",
    r"NO\s*FORCE",
    r"DISABLE\s+ROW\s+LEVEL\s+SECURITY",
    r"SUPERUSER",
    r"CREATE\s+ROLE",
    r"ALTER\s+ROLE",
    r"SECURITY\s+DEFINER",
    r"row_security",
    r"revenueos_qa_inspector",
    r"TO\s+PUBLIC",
    r"GRANT\b.*\b(DELETE|TRUNCATE|ALL)\b",
]
_PASS2 = [
    "bypassrls",
    "noforce",
    "disablerowlevelsecurity",
    "superuser",
    "createrole",
    "alterrole",
    "securitydefiner",
    "row_security",
    "revenueos_qa_inspector",
    "topublic",
]


def _migration_files() -> list[Path]:
    return sorted(p for p in MIGRATIONS.rglob("*") if p.is_file() and p.suffix in {".py", ".sql", ".mako"})


def test_migration_text_hygiene_precheck() -> None:
    files = _migration_files()
    assert {M0001, M0002, M0003, M0004, M0005} <= set(files)
    for path in files:
        raw = path.read_text()
        for pat in _PASS1:
            assert not re.search(pat, raw, re.IGNORECASE), f"{path.name}: matches {pat}"
        squashed = re.sub(r"[\s'\"+]", "", raw).lower()
        for needle in _PASS2:
            assert needle not in squashed, f"{path.name}: squashed text contains {needle}"
        # Greedy worst case: nothing after the first GRANT may read as DELETE/TRUNCATE/ALL. The two table names
        # of 0005 that hold these letters are taken out first.
        squashed = re.sub(r"\b(?:model|tool)_calls\b", "", re.sub(r"[\s'\"+]", " ", raw).lower()).replace(" ", "")
        idx = squashed.find("grant")
        if idx >= 0:
            tail = squashed[idx:]
            for word in ("delete", "truncate", "all"):
                assert word not in tail, f"{path.name}: '{word}' after GRANT"


REFUSED_ZONES = ("Factory",)


def test_no_zone_crosses_the_border_of_the_day_index() -> None:
    """SR-146: spend_days_one_zone adds 13:45 h, which fits every offset above -10:15 and up to +13:45. A zone may lie
    outside all the time (its days stay different from each other). One that crosses the border when it changes its clock
    would have two days with one key, or none. This reads the pinned tzdata, which also calculates the windows, so
    a new version that breaks the rule is red here, before it is used."""
    assert "interval '13 hours 45 minutes'" in M0005.read_text() and "13:45:00" in role_catalog.WINDOW_INDEXES["spend_days_one_zone"]
    low, high, shift = timedelta(hours=-10, minutes=-15), timedelta(hours=13, minutes=45), timedelta(hours=13, minutes=45)
    names = resources.files("tzdata").joinpath("zones").read_text(encoding="utf-8").split()
    names = [n for n in names if n not in REFUSED_ZONES]
    for name in REFUSED_ZONES:  # no program can use these
        with pytest.raises(SpendWindowZoneError):
            load_spend_window_zone(name)
    assert len(names) > 400 and {"Asia/Kolkata", "Pacific/Auckland", "America/Adak", "Pacific/Chatham"} <= set(names)
    noon, days = datetime(2026, 1, 1, 12), 12 * 366  # 2026 to 2037
    outside: set[str] = set()
    for name in names:
        zone = load_spend_window_zone(name)
        seen, keys = set(), set()
        for n in range(days):
            start = window_start_utc((noon + timedelta(days=n)).replace(tzinfo=zone).astimezone(UTC), name, SpendWindow.DAY)
            seen.add(low < start.astimezone(zone).utcoffset() <= high)  # type: ignore[operator]
            keys.add((start + shift).date())
        assert len(seen) == 1, f"{name} crosses the border"
        assert len(keys) == days, f"{name} has two days with one key"
        if seen == {False}:
            outside.add(name)
    # The runbook names these. The unique index on the month refuses them (test_s04_agent_db.py).
    assert outside == {
        "Pacific/Kiritimati", "Etc/GMT-14", "Pacific/Pago_Pago", "Pacific/Midway", "Pacific/Niue", "Pacific/Samoa", "US/Samoa",
        "Etc/GMT+11", "Etc/GMT+12",
    }  # fmt: skip


def test_tenant_context_only_set_transaction_locally_in_package() -> None:
    """Every write of app.tenant_id in package source is set_config(..., :bind, true)."""
    pattern_ok = re.compile(r"set_config\('app\.tenant_id', :[a-z_]+, true\)")
    for path in PKG.rglob("*.py"):
        src = path.read_text()
        for line in src.splitlines():
            if "app.tenant_id" not in line:
                continue
            assert not re.search(r"\bSET\s+(LOCAL\s+|SESSION\s+)?app\.tenant_id", line, re.IGNORECASE), line
            if "set_config" in line:
                assert pattern_ok.search(line), f"{path.name}: {line.strip()}"
