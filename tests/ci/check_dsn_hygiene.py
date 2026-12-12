#!/usr/bin/env python3
"""S01-SEC-23 (CI job ``dsn-hygiene-scan``, A-13, S01-ratified §5.1(4)): no superuser DSN
anywhere the app or the tests can read it.

Scans EVERY repository file git knows about (tracked plus untracked-not-ignored, so new
files are caught before they are committed). Owner ruling "Secret scan scope"
(S01-ratified §8, 2026-12-12): **no ``docs/**`` exclusion; scan everything.** Docs that quote
a DSN must use ``example-*`` placeholders. Binary files are skipped.

Allowlist (the ruling's item (b), nothing else): a URL DSN whose password component is an
explicit placeholder starting with ``example-`` (``postgresql://<user>:example-...@...``)
is not a finding. It cannot authenticate, and it marks the text as a documentation example.

Forbidden (case-insensitive):
  * URL DSNs whose user is a forbidden DB user:  postgres://<user>:  postgresql://<user>:  <user>@
  * key=value DSNs naming that user in a config-like file (.env*, *.ini, *.toml, *.cfg,
    *.yml, *.yaml, *.json, *.conf):  user=<user>
Forbidden users: REVENUEOS_FORBIDDEN_DB_USERS (comma separated), default
``revenueos_local_superuser,postgres``.

Exit codes: 0 clean; 1 findings (each named file:line); 2 nothing scanned.

Usage: check_dsn_hygiene.py [--root DIR] [FILE ...]   (FILE args scan exactly those files)
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EXCLUDED_PREFIXES: tuple[str, ...] = ()  # §8 secret-scan-scope ruling: scan everything, docs included
PLACEHOLDER_PASSWORD_PREFIX = "example-"
CONFIG_SUFFIXES = {".ini", ".toml", ".cfg", ".yml", ".yaml", ".json", ".conf"}


def forbidden_users() -> list[str]:
    raw = os.environ.get("REVENUEOS_FORBIDDEN_DB_USERS", "")
    return [u.strip() for u in raw.split(",") if u.strip()] or ["revenueos_local_superuser", "postgres"]


def patterns() -> tuple[re.Pattern[str], re.Pattern[str]]:
    users = "|".join(re.escape(u) for u in forbidden_users())
    # group 1 = the password component (if any), used only for the example-* allowlist; never printed
    url = re.compile(rf"postgres(?:ql)?(?:\+[a-z0-9]+)?://(?:{users})(?::([^@\s/'\"]*)@|@|:)", re.I)
    kv = re.compile(rf"(?:^|[\s;'\"])user\s*=\s*['\"]?(?:{users})\b", re.I)
    return url, kv


def repo_files(root: Path) -> list[Path]:
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        check=True,
        capture_output=True,
    ).stdout.decode()
    rels = sorted({p for p in out.split("\0") if p})
    return [root / p for p in rels if not (EXCLUDED_PREFIXES and p.startswith(EXCLUDED_PREFIXES))]


def is_config(path: Path) -> bool:
    return path.name.startswith(".env") or path.suffix.lower() in CONFIG_SUFFIXES


def scan_file(path: Path, url: re.Pattern[str], kv: re.Pattern[str]) -> list[tuple[int, str]]:
    try:
        data = path.read_bytes()
    except OSError:
        return []
    if b"\0" in data[:8192]:
        return []
    hits = []
    for n, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
        url_hits = [m for m in url.finditer(line) if not (m.group(1) or "").startswith(PLACEHOLDER_PASSWORD_PREFIX)]
        if url_hits:
            hits.append((n, "superuser URL DSN"))
        elif is_config(path) and kv.search(line):
            hits.append((n, "superuser key=value DSN"))
    return hits


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("files", nargs="*", type=Path)
    args = ap.parse_args(argv)
    files = args.files or repo_files(args.root)
    if not files:
        print("dsn-hygiene-scan: NOTHING SCANNED; refusing to pass", file=sys.stderr)
        return 2
    url, kv = patterns()
    findings = 0
    for f in files:
        for line, what in scan_file(f, url, kv):
            print(f"FINDING {f}:{line}: {what}")  # never print the line: it may hold a password
            findings += 1
    print(f"dsn-hygiene-scan: {len(files)} file(s) scanned, {findings} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
