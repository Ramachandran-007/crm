"""The frozen values in the migrations equal the contracts package (no DB).

Plus a non-authoritative text-hygiene pre-check of the migration directory.
The authoritative CI scan is QA/Platform's S01-SEC-21; this only keeps the
implementer from shipping something that scan would obviously reject.
"""

from __future__ import annotations

import hashlib
import importlib.util
import re
from pathlib import Path
from types import ModuleType

from pydantic import TypeAdapter
from revenueos_contracts import columns, events, goals, idempotency, lifecycle
from revenueos_contracts._base import OpaqueId

from revenueos_persistence import role_catalog

PKG = Path(__file__).resolve().parents[1] / "src" / "revenueos_persistence"
MIGRATIONS = PKG / "migrations"
M0001 = MIGRATIONS / "versions" / "0001_a07_tenant_tables_rls.py"
M0002 = MIGRATIONS / "versions" / "0002_goal_status_paused_budget.py"
M0003 = MIGRATIONS / "versions" / "0003_s02_events.py"
M0004 = MIGRATIONS / "versions" / "0004_s03_operations.py"
S03_RULINGS = Path(__file__).resolve().parents[3] / "docs" / "decisions" / "S03-ratified.md"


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


def test_monitor_columns_equal_the_ruling() -> None:
    """The ruling, the catalog and migration 0004 name the same tables and columns, nothing more."""
    ruled = _ruled_monitor_columns()
    assert set(ruled) == {"outbox_events", "consumer_inbox", "goals", "tenants"} and sum(map(len, ruled.values())) == 18
    assert {t: set(c) for t, c in role_catalog.MONITOR_COLUMNS.items()} == ruled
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
        (t, "SELECT") for t in ruled
    }


def test_reviewed_migrations_stay_byte_identical() -> None:
    """0001 to 0003 are reviewed and applied: a change would never run where they are applied.
    0003 and 0004 are also pinned in tests/ci/check_migrations.py (SR-96)."""
    assert hashlib.sha256(M0001.read_bytes()).hexdigest() == "ec9997e534f8551d7adea805a5019b42191d850104bed440346bcb89991bbf83"
    assert hashlib.sha256(M0002.read_bytes()).hexdigest() == "eb8f7f8a24c7f81b05c9f03ff9ac09f7e0e244bc11dba547f5934ca8b81bb5d2"
    assert hashlib.sha256(M0003.read_bytes()).hexdigest() == "b6f9972d9df725296e880ccebe0c9c13e19accfa02e53ab171b0991b03df3d81"
    assert hashlib.sha256(M0004.read_bytes()).hexdigest() == "d913569c526487dd15d6017676ed85c213906cec3fc3633e775300e52e791f3a"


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
    assert M0001 in files and M0002 in files and M0003 in files and M0004 in files
    for path in files:
        raw = path.read_text()
        for pat in _PASS1:
            assert not re.search(pat, raw, re.IGNORECASE), f"{path.name}: matches {pat}"
        squashed = re.sub(r"[\s'\"+]", "", raw).lower()
        for needle in _PASS2:
            assert needle not in squashed, f"{path.name}: squashed text contains {needle}"
        # Greedy worst case: nothing after the first GRANT may read as DELETE/TRUNCATE/ALL.
        idx = squashed.find("grant")
        if idx >= 0:
            tail = squashed[idx:]
            for word in ("delete", "truncate", "all"):
                assert word not in tail, f"{path.name}: '{word}' after GRANT"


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
