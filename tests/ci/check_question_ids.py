#!/usr/bin/env python3
"""Question IDs (owner ruling SR-20, S01-ratified §8.5): only ``docs/architecture/ADR_QUESTIONS.md`` assigns them.

An ID is registered by a table row whose first cell is the bare ID. Two kinds of row are not registrations:
  * alias-table rows, whose first cell is a label in backticks (the old labels of the register's alias tables);
  * rows under a heading "... that name an existing question", which repeat an ID that must already be registered.

Checks:
  * no ID is registered twice (rule 2: never reused);
  * the registered IDs run from 1 to the highest without a gap (SR-90);
  * the LAST "next free ID is" note names the highest registered ID plus one (earlier notes are left as written);
  * no other tracked text file uses an ID that is not registered (rule 1). That covers every ID above the
    highest one. The old one-digit labels and labels with a letter suffix are read by their number, so the
    historical aliases pass. "next free <ID>" is not a use, as long as it is not above the next free ID.

Unicode hyphens, dashes and the minus sign are read as "-", so an ID written with one is still seen (SR-90).
Only tracked files are scanned (``git ls-files``); binary files are skipped.

Exit codes: 0 clean; 1 findings (each named file:line); 2 the register or the file list cannot be read.

Usage: check_question_ids.py [--root DIR]
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REGISTER = "docs/architecture/ADR_QUESTIONS.md"
ROW_RE = re.compile(r"^\|\s*\**Q-(\d+)\**\s*\|")
HEADING_RE = re.compile(r"^#{1,6}\s")
REPEAT_HEADING = "name an existing question"
NEXT_FREE_RE = re.compile(r"next free ID is \**Q-(\d+)", re.I)
USE_RE = re.compile(r"(?P<free>next free(?: question)?(?: ID)?(?: is|:)?\s+[*`]*)?(?<![A-Za-z0-9])Q-(?P<n>\d+)", re.I)

# U+00AD, U+2010 to U+2015, U+2212, U+FE58, U+FE63, U+FF0D
HYPHENS = dict.fromkeys([0xAD, *range(0x2010, 0x2016), 0x2212, 0xFE58, 0xFE63, 0xFF0D], "-")


def qid(n: int) -> str:
    return f"Q-{n:02d}"


def read_register(text: str) -> tuple[dict[int, int], list[str]]:
    """Registered ID -> line number, plus the findings inside the register."""
    ids: dict[int, int] = {}
    repeats: list[tuple[int, int]] = []
    notes: list[tuple[int, int]] = []
    findings = []
    repeat_section = False
    for line_no, line in enumerate(text.translate(HYPHENS).splitlines(), 1):
        if HEADING_RE.match(line):
            repeat_section = REPEAT_HEADING in line
        notes += [(line_no, int(m.group(1))) for m in NEXT_FREE_RE.finditer(line)]
        row = ROW_RE.match(line)
        if not row:
            continue
        n = int(row.group(1))
        if repeat_section:
            repeats.append((line_no, n))
        elif n in ids:
            findings.append(f"{REGISTER}:{line_no}: {qid(n)} is registered twice (first in line {ids[n]})")
        else:
            ids[n] = line_no
    findings += [f"{REGISTER}:{at}: {qid(n)} is not registered" for at, n in repeats if n not in ids]
    if ids:
        gaps = [n for n in range(1, max(ids)) if n not in ids]
        if gaps:
            findings.append(f"{REGISTER}: {len(gaps)} ID(s) below the highest are not registered, first {qid(gaps[0])}")
        right = max(ids) + 1
        if not notes:
            findings.append(f"{REGISTER}: no 'next free ID is' note; it must name {qid(right)}")
        elif notes[-1][1] != right:
            at, n = notes[-1]
            findings.append(f"{REGISTER}:{at}: the last note says the next free ID is {qid(n)}; it is {qid(right)}")
    return ids, findings


def check_uses(root: Path, files: list[str], ids: dict[int, int]) -> tuple[int, list[str]]:
    scanned, findings = 0, []
    next_free = max(ids) + 1
    for rel in files:
        path = root / rel
        if rel == REGISTER or path.is_symlink() or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data[:8192]:
            continue
        scanned += 1
        text = data.decode("utf-8", errors="replace").translate(HYPHENS)
        for line_no, line in enumerate(text.splitlines(), 1):
            for m in USE_RE.finditer(line):
                n = int(m.group("n"))
                if n not in ids and not (m.group("free") and n <= next_free):
                    findings.append(f"{rel}:{line_no}: {qid(n)} is not registered in {REGISTER}")
    return scanned, findings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO)
    args = ap.parse_args(argv)
    try:
        ids, findings = read_register((args.root / REGISTER).read_text(encoding="utf-8"))
        out = subprocess.run(["git", "-C", str(args.root), "ls-files", "-z"], check=True, capture_output=True).stdout
    except (OSError, UnicodeDecodeError, subprocess.CalledProcessError) as exc:
        print(f"question-ids: cannot read the register or the file list: {exc}", file=sys.stderr)
        return 2
    files = [p for p in out.decode("utf-8", errors="surrogateescape").split("\0") if p]
    if not ids or not files:
        print("question-ids: no registered IDs or no tracked files; refusing to pass", file=sys.stderr)
        return 2
    scanned, unregistered = check_uses(args.root, files, ids)
    findings += unregistered
    for f in findings:
        print(f"FINDING {f}")
    print(f"question-ids: {len(ids)} registered, highest {qid(max(ids))}, {scanned} other file(s) scanned, "
          f"{len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
