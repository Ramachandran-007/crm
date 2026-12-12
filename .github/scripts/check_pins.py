#!/usr/bin/env python3
"""S01-SEC-75 (CI job ``pin-check``, register A-12): container images and GitHub Actions are
pinned by digest, and no local-stack command deletes volumes.

Rules
  image-digest   every ``image:`` in ``infra/**/docker-compose*.yml`` (base and overrides) and in
                 workflow ``container:``/``services:`` blocks, and every ``FROM`` in a ``Dockerfile*``,
                 must carry ``@sha256:<64 hex>``.
  action-sha     every workflow ``uses:`` must be ``owner/repo[/path]@<40 hex>`` (local ``./`` actions
                 and ``docker://...@sha256:`` are the only other accepted forms).
  volume-delete  no ``docker compose down -v`` / ``--volumes`` in the Makefile, workflows or
                 infra/local scripts (blueprint §15.4: ``make down`` never deletes volumes).

Comments (``#`` to end of line) are ignored. Usage::

    check_pins.py [--root DIR]      # scan the repository (default: this checkout)
    check_pins.py --self-test       # proves every rule can fail, on fixtures generated at runtime

Exit codes: 0 clean; 1 findings (each named file:line rule); 2 nothing scanned / bad input.
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
ACTION_SHA = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[^@\s]+)?@[0-9a-f]{40}$")
IMAGE_LINE = re.compile(r"^\s*(?:-\s*)?image:\s*['\"]?([^'\"\s]+)['\"]?\s*$")
USES_LINE = re.compile(r"^\s*(?:-\s*)?uses:\s*['\"]?([^'\"\s]+)['\"]?\s*$")
FROM_LINE = re.compile(r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)", re.I)
DOWN_V = re.compile(r"\bdown\b[^\n]*?\s(?:-v|--volumes)(?:\s|$)")


def strip_comment(line: str) -> str:
    # Good enough for YAML/Makefile/shell here: none of the scanned values contain '#'.
    return re.sub(r"(^|\s)#.*$", "", line)


def targets(root: Path) -> dict[str, list[Path]]:
    wf = sorted((root / ".github" / "workflows").glob("*.y*ml"))
    return {
        "compose": sorted(p for p in (root / "infra").rglob("docker-compose*.y*ml") if p.is_file()),
        "dockerfile": sorted(p for p in root.rglob("Dockerfile*") if ".venv" not in p.parts and p.is_file()),
        "workflow": wf,
        "volume": [p for p in [root / "Makefile", *wf, *sorted((root / "infra" / "local").glob("*.sh"))] if p.is_file()],
    }


def scan(root: Path) -> tuple[list[str], int]:
    findings: list[str] = []
    files = targets(root)
    scanned = {p for group in files.values() for p in group}
    for kind in ("compose", "workflow"):
        for path in files[kind]:
            for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                line = strip_comment(raw)
                m = IMAGE_LINE.match(line)
                if m and not DIGEST.search(m.group(1)):
                    findings.append(f"{path.relative_to(root)}:{n}: image-digest: {m.group(1)}")
                u = USES_LINE.match(line) if kind == "workflow" else None
                if u:
                    ref = u.group(1)
                    ok = ref.startswith("./") or (ref.startswith("docker://") and DIGEST.search(ref)) or ACTION_SHA.match(ref)
                    if not ok:
                        findings.append(f"{path.relative_to(root)}:{n}: action-sha: {ref}")
    for path in files["dockerfile"]:
        for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            m = FROM_LINE.match(strip_comment(raw))
            if m and m.group(1).lower() != "scratch" and not DIGEST.search(m.group(1)):
                findings.append(f"{path.relative_to(root)}:{n}: image-digest: FROM {m.group(1)}")
    for path in files["volume"]:
        for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if DOWN_V.search(strip_comment(raw)):
                findings.append(f"{path.relative_to(root)}:{n}: volume-delete: compose down with -v/--volumes")
    return findings, len(scanned)


def report(findings: list[str], n_files: int) -> int:
    for f in findings:
        print(f"FINDING {f}")
    print(f"pin-check: {n_files} file(s) scanned, {len(findings)} finding(s)")
    if n_files == 0:
        print("pin-check: NOTHING SCANNED; refusing to pass", file=sys.stderr)
        return 2
    return 1 if findings else 0


def self_test() -> int:
    good_digest = "@sha256:" + "a" * 64
    fixtures = {
        "infra/local/docker-compose.yml": f"services:\n  ok:\n    image: postgres:17{good_digest}\n"
        "  bad:\n    image: postgres:17.12-bookworm\n",
        "infra/ci/docker-compose.override.yml": "services:\n  x:\n    image: 'redis:7'  # tag only\n",
        ".github/workflows/bad.yml": "jobs:\n  j:\n    container:\n      image: node:22\n    steps:\n"
        "      - uses: actions/checkout@v4\n      - uses: actions/setup-python@main\n"
        f"      - uses: actions/checkout@{'b' * 40}\n      - uses: ./local-action\n",
        "Dockerfile": "FROM python:3.13-slim\nFROM scratch\n",
        "Makefile": "down:\n\tdocker compose -f x.yml down -v\n# docker compose down -v (comment, ignored)\n",
        "infra/local/wipe.sh": "docker compose down --volumes\n",
    }
    want = {
        ("infra/local/docker-compose.yml", "image-digest"): 1,
        ("infra/ci/docker-compose.override.yml", "image-digest"): 1,
        (".github/workflows/bad.yml", "image-digest"): 1,
        (".github/workflows/bad.yml", "action-sha"): 2,
        ("Dockerfile", "image-digest"): 1,
        ("Makefile", "volume-delete"): 1,
        ("infra/local/wipe.sh", "volume-delete"): 1,
    }
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for rel, text in fixtures.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        findings, n = scan(root)
    got: dict[tuple[str, str], int] = {}
    for f in findings:
        path, _line, rule = f.split(":", 3)[:3]
        key = (path, rule.strip())
        got[key] = got.get(key, 0) + 1
    ok = got == want and report(findings, n) == 1
    print(f"pin-check self-test: {'ok' if ok else 'FAIL'} (expected {sum(want.values())} findings, got {len(findings)})")
    if not ok:
        print(f"  want={sorted(want.items())}\n  got ={sorted(got.items())}")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    return report(*scan(args.root.resolve()))


if __name__ == "__main__":
    sys.exit(main())
