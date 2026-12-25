#!/usr/bin/env python3
"""Frozen and append-only records (S01-ratified §8.6, §8.8; S02-ratified D-40).

``docs/process/FROZEN.toml`` lists the protected records. The list adds to §8.6 and never narrows it: a
record that §8.6 freezes stays frozen even if it is not listed (D-40).

Checks on the working tree (every failure names the path):
  * ``mode = "frozen"``: the file's sha256 equals the recorded one.
  * ``mode = "append_only"``: the first ``bytes`` bytes hash to the recorded sha256. Text after them is
    allowed; it must start on a new line, so it cannot extend the last recorded line.
  * A missing record fails, and so does one that is, or is reached through, a symbolic link.
  * Every record is tracked with git mode 100644, in the index and in the working tree (SR-89).
  * ``[[closed_directory]]`` (evidence logs): every file in it has a ``frozen`` entry, so none can be added.

Checks against the base, which is the merge base of HEAD and ``--base-ref`` (default ``origin/main``). If the
manifest does not exist there yet, the base is the commit that first added it (SR-88; if it was added more than
once, every such commit):
  * no record or closed directory of the base manifest is removed, and no ``frozen`` entry becomes
    ``append_only`` or gets another hash;
  * a recorded prefix is never shortened, and the text it covered is unchanged. ``append_only`` may become
    ``frozen``;
  * a listed record still starts with (``append_only``) or equals (``frozen``) its content at the base, so
    text appended after the recorded prefix is protected as soon as it is on the base branch.

A NOTICE replaces these checks, and the exit code does not change, in two cases: the manifest was never
committed; or the base cannot be found (shallow clone, no ``origin/main``) and ``--require-base`` is not given
(CI gives it, with ``fetch-depth: 0``).

Rewritten history fails: if a branch, remote branch or tag holds a commit that added the manifest and that commit
is not an ancestor of HEAD, the starting point was replaced (amend, rebase, squash) and the check refuses to pass.
A clone in which no ref holds the old commit any more cannot show this.

Exit codes: 0 clean; 1 findings; 2 unreadable or invalid manifest, git not usable, rewritten history, or
``--require-base`` without a base.

Usage: check_frozen_records.py [--root DIR] [--base-ref REF] [--require-base]
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parents[2]
MANIFEST = "docs/process/FROZEN.toml"
NOT_COMMITTED = f"{MANIFEST} was never committed"
RECORD_KEYS = {"path", "mode", "commit", "sha256", "ruling"}  # append_only also has "bytes"


class ManifestError(Exception):
    """The manifest cannot be used; the check refuses to pass."""


class BaseError(Exception):
    """The base for the comparison cannot be trusted; the check refuses to pass."""


@dataclass(frozen=True)
class Record:
    path: str
    mode: str  # frozen | append_only
    sha256: str
    bytes: int | None  # append_only: length of the recorded prefix


@dataclass(frozen=True)
class Manifest:
    records: dict[str, Record]
    closed: frozenset[str]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _path(value: object) -> str:
    if not isinstance(value, str) or not value or "\\" in value or value != str(PurePosixPath(value)):
        raise ManifestError(f"bad path {value!r}: use a plain repository-relative path")
    if value.startswith("/") or ".." in PurePosixPath(value).parts:
        raise ManifestError(f"bad path {value!r}: it leaves the repository")
    return value


def parse_manifest(raw: bytes) -> Manifest:
    try:
        doc = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ManifestError(f"not valid TOML: {exc}") from exc
    if set(doc) - {"record", "closed_directory"}:
        raise ManifestError(f"unknown top-level keys: {sorted(set(doc) - {'record', 'closed_directory'})}")
    for name in ("record", "closed_directory"):
        rows = doc.get(name, [])
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise ManifestError(f"{name} must be written as [[{name}]] entries")
    records: dict[str, Record] = {}
    for row in doc.get("record", []):
        path, mode = _path(row.get("path")), row.get("mode")
        if mode not in ("frozen", "append_only"):
            raise ManifestError(f"{path}: mode must be 'frozen' or 'append_only', not {mode!r}")
        wanted = RECORD_KEYS | ({"bytes"} if mode == "append_only" else set())
        if set(row) != wanted:
            raise ManifestError(f"{path}: keys must be exactly {sorted(wanted)}, got {sorted(row)}")
        if not re.fullmatch(r"[0-9a-f]{64}", str(row["sha256"])):
            raise ManifestError(f"{path}: sha256 is not 64 lower-case hex digits")
        if not re.fullmatch(r"[0-9a-f]{7,40}", str(row["commit"])) or not str(row["ruling"]).strip():
            raise ManifestError(f"{path}: commit and ruling are required")
        size = row.get("bytes")
        if mode == "append_only" and (type(size) is not int or size <= 0):
            raise ManifestError(f"{path}: bytes must be a positive integer")
        if path in records:
            raise ManifestError(f"{path}: listed twice")
        records[path] = Record(path, mode, row["sha256"], size)
    closed = []
    for row in doc.get("closed_directory", []):
        if set(row) != {"path", "ruling"}:
            raise ManifestError(f"closed_directory: keys must be exactly path and ruling, got {sorted(row)}")
        closed.append(_path(row["path"]))
    if not records:
        raise ManifestError("no records listed; refusing to pass")
    return Manifest(records, frozenset(closed))


def linked(root: Path, path: str) -> bool:
    """True if ``path`` or any directory above it, up to the root, is a symbolic link."""
    p = PurePosixPath(path)
    return any((root / part).is_symlink() for part in [p, *p.parents][:-1])


def read_record(root: Path, path: str) -> bytes | None:
    f = root / path
    return f.read_bytes() if f.is_file() and not linked(root, path) else None


def check_modes(root: Path, manifest: Manifest) -> list[str]:
    """Git modes of the records: the index, plus what git sees in the working tree (``core.fileMode`` applies)."""
    index = git(root, "ls-files", "-s", "-z")
    changed = git(root, "diff-files", "-z")
    if index is None or changed is None:
        raise ManifestError("cannot read the git index")
    modes: dict[str, set[str]] = {}
    for row in index.decode("utf-8", "surrogateescape").split("\0")[:-1]:
        meta, path = row.split("\t", 1)
        modes.setdefault(path, set()).add(meta.split()[0])
    fields = changed.decode("utf-8", "surrogateescape").split("\0")[:-1]
    for meta, path in zip(fields[::2], fields[1::2], strict=True):  # ":<old mode> <new mode> <sha> <sha> <status>"
        if (new := meta.split()[1]) != "000000":  # deleted, or a conflict: reported elsewhere
            modes.setdefault(path, set()).add(new)
    findings = []
    for path in manifest.records:
        if path not in modes:
            findings.append(f"{path}: record is not tracked by git")
        elif modes[path] != {"100644"}:
            findings.append(f"{path}: git mode must be 100644, found {sorted(modes[path])}")
    return findings


def check_tree(root: Path, manifest: Manifest) -> list[str]:
    findings = []
    for rec in manifest.records.values():
        data = read_record(root, rec.path)
        if data is None:
            findings.append(f"{rec.path}: record is missing, not a regular file, or reached through a symbolic link")
        elif rec.mode == "frozen":
            if sha256(data) != rec.sha256:
                findings.append(f"{rec.path}: frozen record was changed (sha256 {sha256(data)})")
        else:
            assert rec.bytes is not None
            prefix, added = data[: rec.bytes], data[rec.bytes :]
            if len(data) < rec.bytes:
                findings.append(f"{rec.path}: append-only record was cut to {len(data)} of {rec.bytes} recorded bytes")
            elif sha256(prefix) != rec.sha256:
                findings.append(f"{rec.path}: append-only record was changed inside its first {rec.bytes} bytes")
            elif added and not prefix.endswith(b"\n") and not added.startswith((b"\n", b"\r\n")):
                findings.append(f"{rec.path}: appended text must start on a new line")
    for d in sorted(manifest.closed):
        if not (root / d).is_dir() or linked(root, d):
            findings.append(f"{d}: closed directory is missing or reached through a symbolic link")
            continue
        for f in sorted(p for p in (root / d).rglob("*") if p.is_symlink() or not p.is_dir()):
            rel = f.relative_to(root).as_posix()
            if rel not in manifest.records or manifest.records[rel].mode != "frozen":
                findings.append(f"{rel}: file in a closed directory has no frozen entry in {MANIFEST}")
    return findings


def git(root: Path, *args: str) -> bytes | None:
    """Output of a git command, or None if it fails (or git is absent)."""
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def find_bases(root: Path, base_ref: str) -> tuple[list[str], str]:
    """Commits to compare with, or an empty list and the reason. Raises BaseError if history was rewritten."""
    merge_base = git(root, "merge-base", "HEAD", base_ref)
    if not merge_base:
        return [], f"no merge base of HEAD and {base_ref} (shallow clone, or the ref is not fetched)"
    base = merge_base.decode().strip()
    listed = git(root, "ls-tree", "--name-only", "--full-tree", base, "--", MANIFEST)
    if listed is None:
        raise BaseError(f"cannot read the base {base[:12]}")
    if listed.strip():
        return [base], ""
    if (git(root, "rev-parse", "--is-shallow-repository") or b"").strip() != b"false":
        return [], f"{MANIFEST} is not at the merge base {base[:12]} and a shallow clone cannot show who added it"

    # Every commit that added the manifest. --full-history: a merge must not hide the side that added it first.
    def added(*revs: str) -> list[str]:
        out = git(root, "-c", "log.showSignature=false", "log", "--full-history", "--no-renames", "--diff-filter=A",
                  "--format=%H", *revs, "--", MANIFEST)
        if out is None:
            raise BaseError(f"cannot read the history of {MANIFEST}")
        return out.decode().split()

    ours = added("HEAD")
    foreign = [c for c in added("HEAD", "--branches", "--remotes", "--tags") if c not in ours]
    if foreign:
        raise BaseError(f"{MANIFEST} was added by {', '.join(c[:12] for c in foreign)}, not an ancestor of HEAD: "
                        "history was rewritten, or this branch must first merge the one that has it")
    if not ours and (git(root, "ls-tree", "--name-only", "--full-tree", "HEAD", "--", MANIFEST) or b"").strip():
        raise BaseError(f"{MANIFEST} is in HEAD but no commit that added it was found")
    return ours, "" if ours else NOT_COMMITTED


def check_base(root: Path, base: str, old: Manifest, new: Manifest) -> list[str]:
    findings = [f"{d}: closed directory was removed from {MANIFEST}" for d in sorted(old.closed - new.closed)]
    for path, was in old.records.items():
        now = new.records.get(path)
        if now is None:
            findings.append(f"{path}: entry was removed from {MANIFEST}")
            continue
        if was.mode == "frozen":
            if now.mode != "frozen":
                findings.append(f"{path}: entry was loosened from frozen to {now.mode}")
            elif now.sha256 != was.sha256:
                findings.append(f"{path}: recorded sha256 of a frozen record was changed")
        elif now.mode == "append_only" and (now.bytes or 0) < (was.bytes or 0):
            findings.append(f"{path}: recorded prefix was shortened from {was.bytes} to {now.bytes} bytes")
        data = read_record(root, path)
        if data is None:
            continue  # already reported by check_tree
        if was.mode == "append_only" and sha256(data[: was.bytes]) != was.sha256:
            findings.append(f"{path}: text inside the prefix recorded at the base ({was.bytes} bytes) was changed")
            continue
        before = git(root, "show", f"{base}:{path}")
        if before is None:
            findings.append(f"{path}: cannot read the record at the base {base[:12]}")
        elif not (data == before if was.mode == "frozen" else data.startswith(before)):
            findings.append(f"{path}: content that is already on the base {base[:12]} was changed")
    return findings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO)
    ap.add_argument("--base-ref", default="origin/main")
    ap.add_argument("--require-base", action="store_true", help="fail if the merge base cannot be found")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    try:
        if linked(root, MANIFEST):
            raise ManifestError("reached through a symbolic link")
        manifest = parse_manifest((root / MANIFEST).read_bytes())
        findings = check_tree(root, manifest) + check_modes(root, manifest)
        bases, reason = find_bases(root, args.base_ref)
        if not bases and reason != NOT_COMMITTED and args.require_base:
            raise BaseError(f"{reason}; --require-base was given")
        for base in bases:
            old = parse_manifest(git(root, "show", f"{base}:{MANIFEST}") or b"")
            findings += check_base(root, base, old, manifest)
            print(f"frozen-records: compared with the base {base[:12]}")
    except (OSError, ManifestError) as exc:
        print(f"frozen-records: {MANIFEST}: {exc}", file=sys.stderr)
        return 2
    except BaseError as exc:
        print(f"frozen-records: {exc}", file=sys.stderr)
        return 2
    if not bases:
        print(f"NOTICE frozen-records: {reason}; comparison with the base SKIPPED, not passed")

    findings = list(dict.fromkeys(findings))
    for f in findings:
        print(f"FINDING {f}")
    print(f"frozen-records: {len(manifest.records)} record(s) checked, {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
