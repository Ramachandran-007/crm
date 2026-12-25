#!/usr/bin/env python3
"""Checks ROWS.md against the JUnit files of gate-s01 and gate-fi.

  python3 check_rows.py [--repo DIR] [--rows FILE] [--s01 JUNIT] [--fi JUNIT]

Every testcase ID of the appendix must be in the JUnit file of the run it names, exactly once, and passed. Every
`path::function` xN of the tables must have exactly N cases in that run. Exit 0: all good. 1: a problem. 2: unusable input.
"""
import argparse
import collections
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def read(path):
    root = ET.parse(path).getroot()  # noqa: S314 - our own pytest output, not untrusted data
    out = collections.defaultdict(list)
    for tc in root.iter("testcase"):
        bad = [c.tag for c in tc if c.tag in ("failure", "error", "skipped")]
        out[tc.get("classname", "").replace(".", "/") + ".py::" + tc.get("name", "")].append(bad[0] if bad else "passed")
    suites = [s.attrib for s in root.iter("testsuite")]
    return out, suites


def main():
    here = Path(__file__).resolve().parent
    a = argparse.ArgumentParser()
    a.add_argument("--repo", default="/home/user/crm")
    a.add_argument("--rows", default=str(here / "ROWS.md"))
    a.add_argument("--s01")
    a.add_argument("--fi")
    a = a.parse_args()
    files = {"gate-s01": a.s01 or f"{a.repo}/build/gate-s01/s01-gate-junit.xml", "gate-fi": a.fi or f"{a.repo}/build/gate-fi/fi-junit.xml"}
    runs = {}
    for run, path in files.items():
        try:
            runs[run], suites = read(path)
        except (OSError, ET.ParseError) as e:
            print(f"UNUSABLE {run}: {e}")
            return 2
        count = collections.Counter(s for v in runs[run].values() for s in v)
        print(f"{run}: {path}\n  started {[s.get('timestamp') for s in suites]}, {dict(count)}")
        if not count["passed"]:
            print(f"UNUSABLE {run}: no passed testcase")
            return 2
    text = Path(a.rows).read_text(encoding="utf-8")
    m = re.search(r"^```jsonl\n(.*?)^```", text, re.S | re.M)
    listed = [json.loads(line) for line in m.group(1).splitlines()] if m else []
    tables = text[: m.start()] if m else text
    problems = []
    for where, run, tid in listed:
        got = runs[run].get(tid, [])
        if got != ["passed"]:
            problems.append(f"{where}: {tid} in {run}: {', '.join(got) or 'NOT IN THE RUN'}")
    funcs = set()
    for line in tables.splitlines():
        for part in re.split(r"(?=\*\*gate-(?:s01|fi):\*\*)", line):
            r = re.match(r"\*\*(gate-(?:s01|fi)):\*\*", part)
            if r:
                funcs |= {(r.group(1), f, int(n)) for f, n in re.findall(r"`(tests/[^`]+)` ×(\d+)", part)}
    for run, f, n in sorted(funcs):
        cases = [k for k in runs[run] if k == f or k.startswith(f + "[")]
        if len(cases) != n:
            problems.append(f"table: {f} has {len(cases)} cases in {run}, the table says {n}")
    ids = {i for _, _, i in listed}
    loose = [f for _, f, _ in funcs if not any(i == f or i.startswith(f + "[") for i in ids)]
    problems += [f"table: {f} is not in the appendix" for f in loose]
    rows = set(re.findall(r"^\| (\d\d) \|", tables, re.M))
    missing = {f"{i:02d}" for i in range(1, 63)} - rows
    if not listed or not funcs or missing:
        print(f"UNUSABLE rows file: {len(listed)} IDs, {len(funcs)} functions, rows missing: {sorted(missing)}")
        return 2
    for p in problems:
        print("PROBLEM", p)
    print(f"{len(ids)} testcase IDs and {len(funcs)} table entries checked, {len(problems)} problem(s)")
    return 1 if problems else 0


sys.exit(main())
