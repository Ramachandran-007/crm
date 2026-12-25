#!/usr/bin/env python3
"""History-secret baseline for the gitleaks HISTORY scan (Q-83 (ADR 1), docs/decisions/S01-ratified.md §8.4).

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

Full history or nothing (SR-23). A baseline can only be trusted against a COMPLETE history, so a
partial scan must never pass vacuously:
  * ``preflight`` (before the scan) refuses a shallow clone, a partial (promisor) clone, grafts and
    replace refs (all of which hide or rewrite commits from ``git log --all``), and any baseline entry
    whose commit is not in the repository or not reachable from any ref (``git rev-list --all``);
  * ``filter`` (after the scan) refuses when the gitleaks commit count is 0 or larger than the number
    of reachable commits, and when ANY baseline entry was not seen in the scan. The only legitimate
    reason for an unseen entry would be a documented, explicit history rewrite; there is no such
    policy (Q-83 (ADR 1): "no history squash"), so an unseen entry always fails.
    (gitleaks counts only commits with a text diff: not merges, empty or binary-only commits, so its
    count is bounded by, not equal to, ``git rev-list --all --count``.)

  gitleaks_baseline.py check     BASELINE --expect N [--digest HEX]
  gitleaks_baseline.py preflight REPO BASELINE           # exit 2 unless the history is complete
  gitleaks_baseline.py filter    REPORT.json BASELINE --repo REPO --commits-scanned N
                                                         # exit 1 new finding(s); 2 incomplete scan
  gitleaks_baseline.py build     REPORT.json -o BASELINE # one-time creation from a redacted report
  gitleaks_baseline.py digest    BASELINE
Exit codes: 0 ok; 1 new finding(s); 2 malformed input / pin mismatch / incomplete history.
Never prints a secret.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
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


def git(repo: str, *args: str, ok: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
    """Run git in `repo` with every inherited GIT_* variable removed (no GIT_DIR redirection etc.)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_NO_REPLACE_OBJECTS"] = "1"  # never let replace refs change what is counted here
    try:
        r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, env=env)  # noqa: S603,S607
    except OSError as exc:
        raise BaselineError(f"cannot run git: {exc}") from exc
    if r.returncode not in ok:
        raise BaselineError(f"git {args[0]} failed in {repo} (exit {r.returncode}): {r.stderr.strip()[:200]}")
    return r


def reachable_commits(repo: str) -> set[str]:
    return set(git(repo, "rev-list", "--all").stdout.split())


def history_problems(repo: str, entries: list[dict[str, Any]]) -> tuple[list[str], dict[str, int]]:
    """Reasons the history in `repo` is not complete enough to apply the baseline (empty = complete)."""
    problems: list[str] = []
    if git(repo, "rev-parse", "--is-inside-work-tree").stdout.strip() != "true":
        problems.append("not a git work tree")
        return problems, {}
    if git(repo, "rev-parse", "--is-shallow-repository").stdout.strip() != "false":
        problems.append("shallow clone (git rev-parse --is-shallow-repository = true); "
                        "fetch the full history: git fetch --unshallow")
    partial = git(repo, "config", "--get", "extensions.partialClone", ok=(0, 1)).stdout.strip()
    promisor = [ln for ln in git(repo, "config", "--get-regexp", r"^remote\..*\.promisor$", ok=(0, 1)).stdout.splitlines()
                if ln.split()[-1].lower() in ("true", "yes", "on", "1")]
    if partial or promisor:
        problems.append("partial (promisor) clone: objects may be missing; use a full clone")
    grafts = git(repo, "rev-parse", "--git-path", "info/grafts").stdout.strip()
    if os.path.exists(grafts if os.path.isabs(grafts) else os.path.join(repo, grafts)):
        problems.append("info/grafts present: history is rewritten for git log")
    if git(repo, "for-each-ref", "--count=1", "--format=%(refname)", "refs/replace/").stdout.strip():
        problems.append("replace refs present (refs/replace/): history is rewritten for git log")
    refs = git(repo, "for-each-ref", "--format=%(refname)").stdout.split()
    if not refs:
        problems.append("no refs: nothing to scan")
    reachable = reachable_commits(repo)
    commits = sorted({e["Commit"] for e in entries})
    for c in commits:
        if git(repo, "cat-file", "-e", f"{c}^{{commit}}", ok=(0, 1, 128)).returncode != 0:
            problems.append(f"baseline commit {c[:12]} is not in this repository (missing commit or ref not fetched)")
        elif c not in reachable:
            problems.append(f"baseline commit {c[:12]} exists but is not reachable from any ref "
                            "(deleted branch or rewritten history)")
    stats = {"refs": len(refs), "reachable": len(reachable), "baseline_commits": len(commits)}
    if commits and not problems:
        stats["ancestry"] = int(git(repo, "rev-list", "--count", *commits).stdout.strip())
    return problems, stats


def cmd_preflight(a: argparse.Namespace) -> int:
    entries = load_baseline(a.baseline)
    problems, st = history_problems(a.repo, entries)
    for p in problems:
        print(f"history preflight: FAIL: {p}", file=sys.stderr)
    if problems:
        print("history preflight: FAIL: the history scan would not cover the full history, so the baseline "
              "cannot be applied (SR-23); nothing was scanned", file=sys.stderr)
        return 2
    print(f"history preflight: full clone (not shallow, not partial, no grafts or replace refs); "
          f"{st['refs']} ref(s), {st['reachable']} reachable commit(s); {st['baseline_commits']} distinct "
          f"baseline commit(s), all reachable (their ancestry: {st.get('ancestry', 0)} commit(s))")
    return 0


def cmd_check(a: argparse.Namespace) -> int:
    entries = load_baseline(a.baseline)
    for n, e in enumerate(sorted(entries, key=lambda e: (e["File"], e["StartLine"], e["Commit"])), 1):
        print(f"  baseline {n:2d}: {describe(e)}")
    got = digest(entries)
    print(f"history baseline: {len(entries)} entr{'y' if len(entries) == 1 else 'ies'}, fingerprint-set sha256 {got}")
    if len(entries) != a.expect:
        print(f"history baseline: FAIL: {len(entries)} entries, pinned {a.expect} (owner ruling Q-83 (ADR 1))", file=sys.stderr)
        return 2
    if a.digest is not None and got != a.digest:
        print(f"history baseline: FAIL: fingerprint-set sha256 {got} != pinned {a.digest}", file=sys.stderr)
        return 2
    return 0


def cmd_filter(a: argparse.Namespace) -> int:
    report = load_report(a.report)
    entries = load_baseline(a.baseline)
    base = {e["Fingerprint"] for e in entries}
    new = [f for f in report if f["Fingerprint"] not in base]
    hit = {f["Fingerprint"] for f in report} & base
    for f in new:
        print(f"NEW FINDING (not in baseline): {describe(f)}  fingerprint={f['Fingerprint']}")
    unseen = sorted((e for e in entries if e["Fingerprint"] not in hit),
                    key=lambda e: (e["File"], e["StartLine"], e["Commit"]))
    print(
        f"history: {len(report)} finding(s): {len(hit)} baselined (by fingerprint), {len(new)} new; "
        f"{len(unseen)} baseline entr{'y' if len(unseen) == 1 else 'ies'} not seen in this scan"
    )
    incomplete: list[str] = []
    # SR-23: the scan must have covered the complete, current history (re-checked after the scan).
    problems, st = history_problems(a.repo, entries)
    incomplete += problems
    reachable = st.get("reachable", 0)
    if a.commits_scanned < 1 or a.commits_scanned > reachable:
        incomplete.append(f"gitleaks scanned {a.commits_scanned} commit(s); expected between 1 and the "
                          f"{reachable} commit(s) reachable from all refs")
    else:
        print(f"history: gitleaks scanned {a.commits_scanned} commit(s) with a text diff, of {reachable} reachable")
    for e in unseen:
        incomplete.append(f"baseline entry not seen: {describe(e)}")
    if unseen:
        incomplete.append("an unseen baseline entry means the scan missed part of the history or the history was "
                          "rewritten; no documented history-rewrite policy exists (Q-83 (ADR 1): no history squash), "
                          "so this fails")
    for p in incomplete:
        print(f"history: FAIL (incomplete scan): {p}", file=sys.stderr)
    if new:
        return 1
    return 2 if incomplete else 0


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
    pf = sub.add_parser("preflight")
    pf.add_argument("repo")
    pf.add_argument("baseline")
    f = sub.add_parser("filter")
    f.add_argument("report")
    f.add_argument("baseline")
    f.add_argument("--repo", required=True, help="the repository that was scanned (SR-23 completeness re-check)")
    f.add_argument("--commits-scanned", type=int, required=True, help="gitleaks' 'N commits scanned'")
    b = sub.add_parser("build")
    b.add_argument("report")
    b.add_argument("-o", "--output", required=True)
    d = sub.add_parser("digest")
    d.add_argument("baseline")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check":
            return cmd_check(a)
        if a.cmd == "preflight":
            return cmd_preflight(a)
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
