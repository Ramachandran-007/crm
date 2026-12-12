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

Exit codes: 0 clean; 1 findings (every offending file is named); 2 nothing to scan
(a scan of zero files must never pass vacuously).

Usage: check_migrations.py [--migrations-dir DIR ...] [ROOT ...]
"""

from __future__ import annotations

import argparse
import re
import sys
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
    print(f"migration-safety-scan: {len(files)} file(s) scanned, {findings} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
