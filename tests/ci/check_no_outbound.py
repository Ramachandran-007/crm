#!/usr/bin/env python3
"""S01-SEC-59 (CI job ``no-outbound-adapters``, A-03, D-16): no channel or outbound adapter in S01.

Scans the NON-TEST Python source of every member of apps/ and packages/ for imports of outbound client
libraries, and their lock/requirements files for those distributions. The allowlist is EMPTY in S01; adding to it
needs Security Reviewer approval (S01_SECURITY_TEST_LIST §4.12).

  imports (non-test .py):  smtplib, aiosmtplib, twilio, sendgrid, boto3, botocore, slack_sdk,
                           requests, aiohttp, httpx, urllib3, http.client, urllib.request, ftplib,
                           also via __import__("x") / importlib.import_module("x")
  lock / requirements:     aiosmtplib, twilio, sendgrid, boto3, botocore, slack-sdk, requests, aiohttp
                           (httpx is allowed in the lockfile only: FastAPI's TestClient needs it for
                           tests; it is still forbidden as an import in non-test source)

Exit codes: 0 clean; 1 findings (file:line, never the line text); 2 nothing scanned.
Usage: check_no_outbound.py [--root DIR] [PATH ...]   (PATHs: files or directories to scan instead)
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_TARGETS = (
    "apps/api/src", "apps/workers/src", "packages/agents/src", "packages/contracts/src", "packages/orchestrator/src",
    "packages/persistence/src", "packages/policy/src", "packages/usage/src",
)
LOCK_NAMES = ("uv.lock", "requirements.txt", "requirements.lock", "pyproject.toml")
IMPORT_MODULES = (
    "smtplib", "aiosmtplib", "twilio", "sendgrid", "boto3", "botocore", "slack_sdk",
    "requests", "aiohttp", "httpx", "urllib3", "http.client", "urllib.request", "ftplib",
)
LOCK_DISTS = ("aiosmtplib", "twilio", "sendgrid", "boto3", "botocore", "slack-sdk", "slack_sdk", "requests", "aiohttp")
ALLOWLIST: frozenset[str] = frozenset()  # S01: empty

_mods = "|".join(re.escape(m) for m in IMPORT_MODULES)
IMPORT_RE = re.compile(rf"^\s*(?:from\s+({_mods})(?:\.|\s)|import\s+(?:[\w.]+\s*,\s*)*({_mods})\b)", re.M)
DYNAMIC_RE = re.compile(rf"(?:__import__|import_module)\(\s*['\"]({_mods})['\"]")
_dists = "|".join(re.escape(d) for d in LOCK_DISTS)
LOCK_RE = re.compile(rf"""(?:^name\s*=\s*["']({_dists})["']|^\s*["']?({_dists})\s*(?:[=<>~!\[;"']|$))""", re.M | re.I)


def is_test_path(p: Path) -> bool:
    parts = set(p.parts)
    return "tests" in parts or "test" in parts or p.name.startswith("test_") or p.name == "conftest.py"


def scan(paths: list[Path]) -> tuple[int, list[str]]:
    scanned, findings = 0, []
    for root in paths:
        files = [root] if root.is_file() else sorted(root.rglob("*"))
        for f in files:
            if not f.is_file() or str(f) in ALLOWLIST:
                continue
            if f.suffix == ".py" and not is_test_path(f):
                scanned += 1
                text = f.read_text(errors="replace")
                for rx in (IMPORT_RE, DYNAMIC_RE):
                    for m in rx.finditer(text):
                        line = text.count("\n", 0, m.start()) + 1
                        findings.append(f"{f}:{line}: outbound client import {next(g for g in m.groups() if g)!r}")
            elif f.name in LOCK_NAMES:
                scanned += 1
                text = f.read_text(errors="replace")
                for m in LOCK_RE.finditer(text):
                    line = text.count("\n", 0, m.start()) + 1
                    findings.append(f"{f}:{line}: outbound client distribution {next(g for g in m.groups() if g)!r}")
    return scanned, findings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("paths", nargs="*", type=Path)
    args = ap.parse_args(argv)
    targets = args.paths or [args.root / t for t in DEFAULT_TARGETS]
    targets += [] if args.paths else [
        p for d in ("apps", "packages") for p in (args.root / d).glob("*/*") if p.name in LOCK_NAMES
    ]
    targets = [t for t in targets if t.exists()]
    scanned, findings = scan(targets)
    for line in findings:
        print("FINDING " + line)
    if scanned == 0:
        print("no-outbound-adapters: NOTHING SCANNED (API source absent?); refusing to pass", file=sys.stderr)
        return 2
    print(f"no-outbound-adapters: {scanned} file(s) scanned, {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
