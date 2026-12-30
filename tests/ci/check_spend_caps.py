#!/usr/bin/env python3
"""The three spend caps have the values the owner ruled, and nothing but the source can change them (Q-70, Q-85; N4-32).

``CAPS`` below is the second copy of the numbers. A cap changes only by a dated section of the owner and a release, and then
in both places. Checked:
  * ``packages/contracts/src/revenueos_contracts/spend_caps.py``: each constant is set once, at the top level of the module,
    to the number written out: 50,000 paise per goal, 200,000 per tenant and day, 2,500,000 per month for all tenants;
  * shipped code (``apps/*/src``, ``packages/*/src``) sets no name, attribute or keyword argument ``SPEND_CAP_…``, gives no
    other object that name, and has no text with ``SPEND_CAP`` in it, except in ``__all__``: such a text is the name of a
    setting, or a way round the first rule (``setattr``, ``globals()``). Small letters count too: a field
    ``spend_cap_per_goal_minor`` of a settings class is filled from the environment variable in capitals (SR-144). Only the
    error code ``spend_cap_reached`` may be written;
  * no path of the API has a part that speaks of a cap, a budget or spending.

It reads the text only. That the ledger really uses the constants is tested with the ledger, and that no role or right can
change a cap is a row of QA. Tests may set other values: they are not scanned. Not seen: a cap imported under another name,
or an environment variable that does not have SPEND_CAP in its name.

Exit codes: 0 clean; 1 findings (file:line); 2 the module of the caps, or the code to scan, cannot be read.
Usage: check_spend_caps.py [--root DIR]
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections.abc import Iterator
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MODULE = "packages/contracts/src/revenueos_contracts/spend_caps.py"
CAPS = {"SPEND_CAP_PER_GOAL_MINOR": 50_000, "SPEND_CAP_PER_TENANT_DAY_MINOR": 200_000, "SPEND_CAP_GLOBAL_MONTH_MINOR": 2_500_000}
PREFIX = "SPEND_CAP"
REASON = "SPEND_CAP_REACHED"  # the error code and the event reason, which hold no amount; as a text in small letters
ROUTE = re.compile(r"/\S*(?<![a-z])(caps?|budgets?|spend(ing)?)(?![a-z])", re.I)


def bound(tree: ast.AST) -> Iterator[tuple[int, str]]:
    """Every name, attribute or keyword that gets a value here, in whatever way. A plain import keeps its name: left out."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            yield node.lineno, node.id
        elif isinstance(node, ast.Attribute) and not isinstance(node.ctx, ast.Load):
            yield node.lineno, node.attr
        elif isinstance(node, ast.arg | ast.keyword) and node.arg:  # f(**x) has no name
            yield node.lineno, node.arg
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            yield node.lineno, node.name
        elif isinstance(node, ast.Import | ast.ImportFrom):
            yield from ((node.lineno, a.asname) for a in node.names if a.asname and a.asname != a.name)
        elif isinstance(node, ast.ExceptHandler | ast.MatchAs | ast.MatchStar) and node.name:
            yield node.lineno, node.name


def texts(tree: ast.Module) -> Iterator[tuple[int, str]]:
    """Every text except docstrings and the entries of ``__all__``."""
    skip: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            skip.add(id(node.value))
        elif isinstance(node, ast.Assign | ast.AnnAssign) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets):
                skip |= {id(n) for n in ast.walk(node.value)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            yield node.lineno, node.value


def check_module(tree: ast.Module) -> tuple[list[str], set[int]]:
    """The findings of the module of the caps, and the lines where the caps are rightly set."""
    findings, fine = [], set()
    for name, want in CAPS.items():
        found = False
        for node in tree.body:
            target = node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else getattr(node, "target", None)
            if not isinstance(node, ast.Assign | ast.AnnAssign) or not isinstance(target, ast.Name) or target.id != name or found:
                continue
            found = True
            fine.add(node.lineno)
            value = node.value.value if isinstance(node.value, ast.Constant) else None
            if type(value) is not int or value != want:
                findings.append(f"{MODULE}:{node.lineno}: {name} must be the number {want} (paise), as the owner ruled")
        if not found:
            findings.append(f"{MODULE}:1: {name} is not set at the top level of the module")
    return findings, fine


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO)
    root = ap.parse_args(argv).root.resolve()
    files = sorted(p for top in ("apps", "packages") for p in (root / top).glob("*/src/**/*.py"))
    if root / MODULE not in files:
        print(f"spend-caps: {MODULE} is missing; refusing to pass", file=sys.stderr)
        return 2
    findings: list[str] = []
    for path in files:
        shown = path.relative_to(root).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), shown)
        except (OSError, ValueError, SyntaxError) as exc:
            print(f"spend-caps: {shown} cannot be read: {type(exc).__name__}", file=sys.stderr)
            return 2
        fine: set[int] = set()
        if shown == MODULE:
            more, fine = check_module(tree)
            findings += more
        for line, name in bound(tree):
            if name in CAPS and line in fine:
                fine.remove(line)  # once: a second one on the same line is not fine
            elif name.upper() in CAPS or (name.upper().startswith(PREFIX + "_") and name.upper() != REASON and shown != MODULE):
                findings.append(f"{shown}:{line}: {name} is set here; a cap is set only once, in {MODULE}")
        for line, text in texts(tree):
            if PREFIX in text.replace(REASON.lower(), "").upper():
                findings.append(f"{shown}:{line}: a text with {PREFIX}: no setting and no other name leads to a cap")
            elif shown.startswith("apps/api/") and text.startswith("/") and ROUTE.match(text):
                findings.append(f"{shown}:{line}: a path of the API about a cap, a budget or spending")
    findings = sorted(set(findings))
    for f in findings:
        print(f"FINDING {f}")
    print(f"spend-caps: {len(CAPS)} caps, {len(files)} file(s), {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
