#!/usr/bin/env python3
"""History-secret baseline for the gitleaks HISTORY scan (ADR 1, docs/decisions/S01-ratified.md §8.4).

Owner ruling: "Baseline file; no history squash. The baseline lists exactly the 12 known history
findings by fingerprint. Any new finding still fails the scan."

The baseline (``.gitleaks-baseline.json``) is a JSON array of objects with exactly the keys
``Fingerprint, Commit, File, RuleID, StartLine``. The KEY is ``Fingerprint`` =
``<commit>:<file>:<rule>:<line>`` (gitleaks' own fingerprint format for git scans); the other keys
are the same four parts, spelled out for review, and must agree with it. No secret, match text,
author, e-mail, date or commit message is stored.

Why not gitleaks' built-in ``--baseline-path``: its matcher deliberately does NOT compare
``Fingerprint``; it compares rule, file, line/column, commit, author, e-mail, date, message and
entropy. That is not "by fingerprint", and a native baseline would have to commit author metadata.
So secret_scan.sh runs the history scan with a JSON report and this tool applies the baseline:
a finding is suppressed only if its fingerprint is listed; everything else fails. The working-tree
scan never uses the baseline.

Pins (all checked by ``check``; a change to any of them is a reviewed change to two files):
  * the entry count (``--expect``; secret_scan.sh pins 12);
  * the SHA-256 of the sorted fingerprints, one per line with a trailing newline
    (``# history-baseline-sha256:`` in .gitleaks.toml).

  gitleaks_baseline.py check   BASELINE --expect N [--digest HEX]
  gitleaks_baseline.py filter  REPORT.json BASELINE      # exit 1 if any finding is not baselined
  gitleaks_baseline.py build   REPORT.json -o BASELINE   # one-time creation from a redacted report
  gitleaks_baseline.py digest  BASELINE
Exit codes: 0 ok; 1 new finding(s); 2 malformed input / pin mismatch. Never prints a secret.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from typing import Any

KEYS = ("Fingerprint", "Commit", "File", "RuleID", "StartLine")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
RULE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class BaselineError(Exception):
    pass


def fingerprint_of(f: dict[str, Any]) -> str:
    return f"{f['Commit']}:{f['File']}:{f['RuleID']}:{f['StartLine']}"


def load_json(path: str) -> Any:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise BaselineError(f"cannot read {path}: {exc}") from exc


def load_baseline(path: str) -> list[dict[str, Any]]:
    data = load_json(path)
    if not isinstance(data, list):
        raise BaselineError(f"{path}: expected a JSON array")
    seen: set[str] = set()
    for i, e in enumerate(data):
        if not isinstance(e, dict) or tuple(sorted(e)) != tuple(sorted(KEYS)):
            raise BaselineError(f"{path}[{i}]: entry must have exactly the keys {', '.join(KEYS)}")
        if not (isinstance(e["Commit"], str) and COMMIT.match(e["Commit"])):
            raise BaselineError(f"{path}[{i}]: Commit must be a full 40-hex SHA")
        if not (isinstance(e["RuleID"], str) and RULE.match(e["RuleID"])):
            raise BaselineError(f"{path}[{i}]: bad RuleID")
        if not (isinstance(e["File"], str) and e["File"] and not e["File"].startswith("/")):
            raise BaselineError(f"{path}[{i}]: File must be a repository-relative path")
        if not (isinstance(e["StartLine"], int) and e["StartLine"] > 0):
            raise BaselineError(f"{path}[{i}]: StartLine must be a positive integer")
        if e["Fingerprint"] != fingerprint_of(e):
            raise BaselineError(f"{path}[{i}]: Fingerprint does not equal Commit:File:RuleID:StartLine")
        if e["Fingerprint"] in seen:
            raise BaselineError(f"{path}[{i}]: duplicate fingerprint")
        seen.add(e["Fingerprint"])
    return data


def digest(entries: list[dict[str, Any]]) -> str:
    body = "".join(f"{fp}\n" for fp in sorted(e["Fingerprint"] for e in entries))
    return hashlib.sha256(body.encode()).hexdigest()


def load_report(path: str) -> list[dict[str, Any]]:
    data = load_json(path)
    if not isinstance(data, list) or not all(isinstance(f, dict) and "Fingerprint" in f for f in data):
        raise BaselineError(f"{path}: not a gitleaks JSON report")
    for f in data:  # defence in depth: the report must have been written with --redact
        if f.get("Secret") not in ("REDACTED", ""):
            raise BaselineError(f"{path}: report is not redacted (run gitleaks with --redact)")
    return data


def describe(f: dict[str, Any]) -> str:
    return f"{f.get('File')}  rule={f.get('RuleID')}  line={f.get('StartLine')}  commit={str(f.get('Commit'))[:12]}"


def cmd_check(a: argparse.Namespace) -> int:
    entries = load_baseline(a.baseline)
    for n, e in enumerate(sorted(entries, key=lambda e: (e["File"], e["StartLine"], e["Commit"])), 1):
        print(f"  baseline {n:2d}: {describe(e)}")
    got = digest(entries)
    print(f"history baseline: {len(entries)} entr{'y' if len(entries) == 1 else 'ies'}, fingerprint-set sha256 {got}")
    if len(entries) != a.expect:
        print(f"history baseline: FAIL: {len(entries)} entries, pinned {a.expect} (owner ruling ADR 1)", file=sys.stderr)
        return 2
    if a.digest is not None and got != a.digest:
        print(f"history baseline: FAIL: fingerprint-set sha256 {got} != pinned {a.digest}", file=sys.stderr)
        return 2
    return 0


def cmd_filter(a: argparse.Namespace) -> int:
    report = load_report(a.report)
    base = {e["Fingerprint"] for e in load_baseline(a.baseline)}
    new = [f for f in report if f["Fingerprint"] not in base]
    hit = {f["Fingerprint"] for f in report} & base
    for f in new:
        print(f"NEW FINDING (not in baseline): {describe(f)}  fingerprint={f['Fingerprint']}")
    stale = len(base) - len(hit)
    print(
        f"history: {len(report)} finding(s): {len(hit)} baselined (by fingerprint), {len(new)} new; "
        f"{stale} baseline entr{'y' if stale == 1 else 'ies'} not seen in this scan"
    )
    return 1 if new else 0


def cmd_build(a: argparse.Namespace) -> int:
    report = load_report(a.report)
    entries = [{k: f[k] for k in KEYS} for f in report]
    entries.sort(key=lambda e: e["Fingerprint"])
    for e in entries:
        if e["Fingerprint"] != fingerprint_of(e):
            raise BaselineError(f"report fingerprint {e['Fingerprint']!r} is not commit:file:rule:line")
    with open(a.output, "w", encoding="utf-8") as fh:
        json.dump(entries, fh, indent=2)
        fh.write("\n")
    load_baseline(a.output)
    print(f"wrote {a.output}: {len(entries)} entries, fingerprint-set sha256 {digest(entries)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("baseline")
    c.add_argument("--expect", type=int, required=True)
    c.add_argument("--digest")
    f = sub.add_parser("filter")
    f.add_argument("report")
    f.add_argument("baseline")
    b = sub.add_parser("build")
    b.add_argument("report")
    b.add_argument("-o", "--output", required=True)
    d = sub.add_parser("digest")
    d.add_argument("baseline")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check":
            return cmd_check(a)
        if a.cmd == "filter":
            return cmd_filter(a)
        if a.cmd == "build":
            return cmd_build(a)
        print(digest(load_baseline(a.baseline)))
        return 0
    except BaselineError as exc:
        print(f"history baseline: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
