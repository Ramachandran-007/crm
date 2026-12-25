#!/usr/bin/env python3
"""S01-SEC-22 (A-07, D-05): tenant context is only set transaction-locally with a bound parameter.

Scans application source (``*.py`` and ``*.sql`` under ``apps/`` and ``packages/``; test
directories, ``__pycache__`` and virtualenvs excluded) for every mention of ``app.tenant_id``.

  * Every WRITE must be ``set_config('app.tenant_id', <bind parameter>, true)`` where the bind
    parameter is ``:name``, ``%s``, ``%(name)s`` or ``$n``.
  * READS ``current_setting('app.tenant_id', true)`` are allowed (Q-75 (A07-Q3) ruling).
  * Offences: ``SET [SESSION|LOCAL] app.tenant_id``; ``set_config('app.tenant_id', ...)`` with
    anything but a bind parameter or with ``false`` / a non-literal third argument;
    ``RESET app.tenant_id``; and any line naming ``app.tenant_id`` inside an f-string or next to
    ``%``-formatting / ``.format(`` (a tenant id interpolated into SQL text).

Prose (docstrings/comments that merely name the setting) is not an offence.

Exit codes: 0 clean; 1 findings (every offending file:line is named); 2 nothing to scan
(no source file mentions ``app.tenant_id``: a scan of nothing must never pass).

Usage: check_tenant_context.py [PATH ...]   (default: apps packages under the repository root)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SKIP_PARTS = {"tests", "__pycache__", ".venv", "node_modules", ".mypy_cache", ".pytest_cache"}

BIND = r"(?::[A-Za-z_]\w*|%s|%\([A-Za-z_]\w*\)s|\$\d+)"
SETTING = r"""["']app\.tenant_id["'](?:::text)?"""
GOOD_WRITE = re.compile(rf"set_config\(\s*{SETTING}\s*,\s*{BIND}\s*,\s*true\s*\)", re.I)
ANY_SET_CONFIG = re.compile(rf"set_config\(\s*{SETTING}", re.I)
SET_STMT = re.compile(r"\b(?:SET|RESET)\s+(?:SESSION\s+|LOCAL\s+)?app\.tenant_id\b", re.I)
FSTRING = re.compile(r"""\bf["'].*app\.tenant_id""", re.I)
FORMATTED = re.compile(r"""app\.tenant_id.*(?:["']\s*%\s*[(\w]|\.format\()""", re.I)


def iter_sources(paths: list[Path]):
    for root in paths:
        if root.is_file():
            yield root
            continue
        for f in sorted(root.rglob("*")):
            # exclusions apply below the given root (so a fixture directory under tests/ can be scanned)
            if f.is_file() and f.suffix in {".py", ".sql"} and not (set(f.relative_to(root).parts) & SKIP_PARTS):
                yield f


def scan_line(line: str) -> list[str]:
    hits = []
    if SET_STMT.search(line):
        hits.append("SET/RESET app.tenant_id (session or transaction SET, not set_config(..., true))")
    if ANY_SET_CONFIG.search(line) and not GOOD_WRITE.search(line):
        hits.append("set_config('app.tenant_id', ...) without a bind parameter and is_local=true")
    if FSTRING.search(line) or FORMATTED.search(line):
        hits.append("app.tenant_id in a formatted string (tenant id interpolated into SQL)")
    return hits


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    paths = [Path(a) for a in args] or [REPO / "apps", REPO / "packages"]
    mentions = findings = 0
    for f in iter_sources(paths):
        for lineno, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if "app.tenant_id" not in line.lower():
                continue
            mentions += 1
            for hit in scan_line(line):
                print(f"FINDING {f}:{lineno}: {hit}")
                findings += 1
    if mentions == 0:
        print("tenant-context-scan: NOTHING SCANNED (no app.tenant_id in application source); refusing to pass", file=sys.stderr)
        return 2
    print(f"tenant-context-scan: {mentions} mention(s), {findings} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
