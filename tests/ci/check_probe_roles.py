#!/usr/bin/env python3
"""S01-SEC-83 (Q-84 (PROBE-01), S01-ratified §8.4): CI fails if ``probe_`` appears in any production
migration.

Probe roles (``probe_*``) are test fixtures created by the Q-61 (ADR-Q2) operator step
(``tests/fixtures/create_probe_roles.sh``) on ``revenueos_test`` only. They must never be
created, granted or referenced by a migration.

Scans EVERY file under each ``migrations`` directory below the given roots (default
``packages/persistence``), with the same file discovery as S01-SEC-21 (``check_migrations.py``).
Comments are included. Case-insensitive.

  Pass 1: raw text contains ``probe_``.
  Pass 2: text with every quote, ``+``, whitespace and line break removed contains ``probe_``,
          so a split token such as  "PROBE_" "x"  or  'probe' + '_x'  is still found.

Exit codes: 0 clean; 1 findings (every offending file is named); 2 nothing to scan
(a scan of zero files must never pass vacuously).

Usage: check_probe_roles.py [--migrations-dir DIR ...] [ROOT ...]
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_migrations import REPO, find_migration_files  # noqa: E402  (same discovery as S01-SEC-21)

RAW = re.compile(r"probe_", re.I)
_COLLAPSE = re.compile(r"[\"'`+\s]+")


def scan_text(text: str) -> list[str]:
    if RAW.search(text):
        return ["probe_"]
    if RAW.search(_COLLAPSE.sub("", text)):
        return ["probe_ (split)"]
    return []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--migrations-dir", action="append", type=Path, default=[], help="scan this directory directly")
    ap.add_argument("roots", nargs="*", type=Path, help="search for 'migrations' dirs below these (default packages/persistence)")
    args = ap.parse_args(argv)
    roots = args.roots or ([] if args.migrations_dir else [REPO / "packages" / "persistence"])
    files = find_migration_files(roots, args.migrations_dir)
    if not files:
        print("probe-role-scan: NOTHING SCANNED (no migration files found); refusing to pass", file=sys.stderr)
        return 2
    findings = 0
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            print(f"ERROR {f}: {exc}")
            findings += 1
            continue
        for hit in scan_text(text):
            print(f"FINDING {f}: {hit}")
            findings += 1
    print(f"probe-role-scan: {len(files)} file(s) scanned, {findings} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
