"""Records guards with negative self-tests (S01-ratified §8.5, §8.6; S02-ratified D-40).

  * tests/ci/check_frozen_records.py: frozen and append-only records, against docs/process/FROZEN.toml
  * tests/ci/check_question_ids.py:   question IDs, against docs/architecture/ADR_QUESTIONS.md

Each check passes on this repository and fails on a tampered copy in a temporary git repository, which holds
the real manifest and the real records. Question IDs that are not registered are assembled at runtime, so
this file never contains one itself (it would trip the scan it tests). No Docker, no DB.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest

pytestmark = [pytest.mark.ci_check, pytest.mark.security]

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FROZEN_CHECK = HERE / "check_frozen_records.py"
ID_CHECK = HERE / "check_question_ids.py"
MANIFEST = "docs/process/FROZEN.toml"
REGISTER = "docs/architecture/ADR_QUESTIONS.md"
FROZEN = "docs/evidence/S01_GATE.md"
APPEND = "docs/decisions/S01-ratified.md"
GIT_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_AUTHOR_NAME": "test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
    "GIT_COMMITTER_NAME": "test", "GIT_COMMITTER_EMAIL": "test@example.invalid",
}


def _run(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-I", str(script), *args], capture_output=True, text=True, timeout=120)


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, env=GIT_ENV)


def _commit(root: Path) -> None:
    _git(root, "add", "-A", "-f")
    _git(root, "commit", "-q", "-m", "x")


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """A git repository with the manifest and every listed record; origin/main is its first commit."""
    root = tmp_path / "repo"
    paths = [r["path"] for r in tomllib.loads((REPO / MANIFEST).read_text(encoding="utf-8"))["record"]]
    for rel in [MANIFEST, *paths]:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / rel, root / rel)
    _git(tmp_path, "init", "-q", str(root))
    _commit(root)
    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    return root


def _entry(root: Path, path: str) -> str:
    """The text of one [[record]] entry."""
    m = re.search(rf'\[\[record\]\]\npath = "{re.escape(path)}"\n(?:[^\n]+\n)+', (root / MANIFEST).read_text("utf-8"))
    assert m, path
    return m.group(0)


def _replace_entry(root: Path, path: str, change: Callable[[str], str]) -> None:
    text, entry = (root / MANIFEST).read_text("utf-8"), _entry(root, path)
    assert change(entry) != entry
    (root / MANIFEST).write_text(text.replace(entry, change(entry)), "utf-8")


def _record(root: Path, path: str, size: int | None = None) -> None:
    """Re-record an append_only entry for the first ``size`` bytes (default: the whole file)."""
    data = (root / path).read_bytes()[:size]
    _replace_entry(root, path, lambda e: re.sub(r'sha256 = ".*"', f'sha256 = "{hashlib.sha256(data).hexdigest()}"',
                                                re.sub(r"bytes = \d+", f"bytes = {len(data)}", e)))


def _fails(root: Path, *words: str) -> None:
    r = _run(FROZEN_CHECK, "--root", str(root))
    assert r.returncode == 1, r.stdout + r.stderr
    assert any(line.startswith("FINDING ") and all(w in line for w in words) for line in r.stdout.splitlines()), r.stdout


def _passes(root: Path, *args: str) -> str:
    r = _run(FROZEN_CHECK, "--root", str(root), *args)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


# ---------------------------------------------------------------------------
# check_frozen_records.py: the files
# ---------------------------------------------------------------------------
def test_frozen_records_of_this_repository_are_intact() -> None:
    r = _run(FROZEN_CHECK)
    assert r.returncode == 0, r.stdout + r.stderr
    assert " 0 finding(s)" in r.stdout


def test_untouched_copy_passes_and_is_compared_with_the_base(copy: Path) -> None:
    assert "compared with the base" in _passes(copy, "--require-base")


@pytest.mark.parametrize("path", [FROZEN, APPEND])
def test_edit_in_the_middle_fails(copy: Path, path: str) -> None:
    data = bytearray((copy / path).read_bytes())
    at = data.index(b"owner", len(data) // 3)
    data[at : at + 5] = b"agent"
    (copy / path).write_bytes(bytes(data))
    _fails(copy, path, "changed")


@pytest.mark.parametrize("path", [FROZEN, APPEND])
def test_inserted_line_fails(copy: Path, path: str) -> None:
    lines = (copy / path).read_bytes().splitlines(keepends=True)
    lines.insert(len(lines) // 2, b"inserted\n")
    (copy / path).write_bytes(b"".join(lines))
    _fails(copy, path, "changed")


@pytest.mark.parametrize(("path", "word"), [(FROZEN, "changed"), (APPEND, "cut")])
def test_truncation_fails(copy: Path, path: str, word: str) -> None:
    (copy / path).write_bytes((copy / path).read_bytes()[:-20])
    _fails(copy, path, word)


@pytest.mark.parametrize("path", [FROZEN, APPEND])
def test_deleted_or_renamed_record_fails(copy: Path, path: str) -> None:
    (copy / path).rename(copy / (path + ".old"))
    _fails(copy, path, "missing")


def test_append_passes_only_for_append_only_records(copy: Path) -> None:
    with (copy / APPEND).open("ab") as f:
        f.write(b"\n### 9. Appended section\n")
    _passes(copy)
    with (copy / FROZEN).open("ab") as f:
        f.write(b"\n### 12. Appended section\n")
    _fails(copy, FROZEN, "changed")


def test_appended_text_cannot_extend_the_last_recorded_line(copy: Path) -> None:
    size = len((copy / APPEND).read_bytes().rstrip(b"\n"))
    (copy / APPEND).write_bytes((copy / APPEND).read_bytes()[:size])
    _record(copy, APPEND)
    _commit(copy)
    _git(copy, "update-ref", "refs/remotes/origin/main", "HEAD")
    _passes(copy)
    with (copy / APPEND).open("ab") as f:
        f.write(b" unless stated otherwise\n")
    _fails(copy, APPEND, "new line")


def test_file_added_to_an_evidence_directory_fails(copy: Path) -> None:
    (copy / "docs/evidence/s01_owner_demo/run3.txt").write_text("PASS\n")
    _fails(copy, "s01_owner_demo/run3.txt", "no frozen entry")


@pytest.mark.parametrize("staged", [False, True])
def test_executable_record_fails(copy: Path, staged: bool) -> None:
    """SR-89: git mode 100644, in the working tree and in the index."""
    if staged:
        _git(copy, "update-index", "--chmod=+x", FROZEN)
    else:
        (copy / FROZEN).chmod(0o755)
    _fails(copy, FROZEN, "100644", "100755")


def test_untracked_record_fails(copy: Path) -> None:
    _git(copy, "rm", "-q", "--cached", FROZEN)
    _fails(copy, FROZEN, "not tracked")


@pytest.mark.parametrize("path", [FROZEN, "docs/evidence", "docs"])
def test_record_behind_a_symbolic_link_fails(copy: Path, path: str) -> None:
    """SR-89: a link to an identical copy, for the file or for any directory above it."""
    (copy / path).rename(copy / "moved")
    (copy / path).symlink_to(copy / "moved")
    r = _run(FROZEN_CHECK, "--root", str(copy))
    assert r.returncode in (1, 2) and "symbolic link" in r.stdout + r.stderr, r.stdout + r.stderr


# ---------------------------------------------------------------------------
# check_frozen_records.py: the manifest against the base
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("path", [FROZEN, APPEND])
def test_removed_manifest_entry_fails(copy: Path, path: str) -> None:
    _replace_entry(copy, path, lambda _: "")
    _commit(copy)
    _fails(copy, path, "entry was removed")


def test_removed_closed_directory_fails(copy: Path) -> None:
    text = (copy / MANIFEST).read_text("utf-8")
    cut = re.sub(r'\[\[closed_directory\]\][^\n]*\npath = "docs/evidence/s01_owner_demo"\n[^\n]+\n', "", text)
    assert cut != text
    (copy / MANIFEST).write_text(cut, "utf-8")
    _fails(copy, "s01_owner_demo", "closed directory was removed")


def test_shortened_prefix_fails(copy: Path) -> None:
    _record(copy, APPEND, size=1000)
    _fails(copy, APPEND, "shortened")


def test_edit_with_a_matching_new_hash_still_fails(copy: Path) -> None:
    """Changing the record and its manifest entry together does not get past the base comparison."""
    (copy / APPEND).write_bytes((copy / APPEND).read_bytes().replace(b"owner", b"agent", 1) + b"\nmore\n")
    _record(copy, APPEND)
    _commit(copy)
    _fails(copy, APPEND, "inside the prefix recorded at the base")
    (copy / FROZEN).write_bytes(b"new gate\n")
    new = hashlib.sha256(b"new gate\n").hexdigest()
    _replace_entry(copy, FROZEN, lambda e: re.sub(r'sha256 = ".*"', f'sha256 = "{new}"', e))
    _fails(copy, FROZEN, "sha256 of a frozen record was changed")


def test_frozen_entry_loosened_to_append_only_fails(copy: Path) -> None:
    size = (copy / FROZEN).stat().st_size
    _replace_entry(copy, FROZEN, lambda e: e.replace('mode = "frozen"\n', f'mode = "append_only"\nbytes = {size}\n'))
    _fails(copy, FROZEN, "loosened")


def test_append_after_the_prefix_is_protected_once_it_is_on_the_base(copy: Path) -> None:
    original = (copy / APPEND).read_bytes()
    (copy / APPEND).write_bytes(original + b"\n## Ruling: yes\n")
    _commit(copy)
    _git(copy, "update-ref", "refs/remotes/origin/main", "HEAD")
    _passes(copy)
    (copy / APPEND).write_bytes(original + b"\n## Ruling: no\n")
    _fails(copy, APPEND, "already on the base")


def test_prefix_moved_forward_after_an_append_passes(copy: Path) -> None:
    with (copy / APPEND).open("ab") as f:
        f.write(b"\n### 9. Appended section\n")
    _record(copy, APPEND)
    _commit(copy)
    _passes(copy)
    (copy / APPEND).write_bytes((copy / APPEND).read_bytes().replace(b"### 9. Appended", b"### 9. Reworded"))
    _fails(copy, APPEND, "changed inside its first")


def _adopt_on_a_branch(root: Path) -> None:
    """origin/main has the records but no manifest; HEAD is a later commit that adds the manifest."""
    text = (root / MANIFEST).read_text("utf-8")
    (root / MANIFEST).unlink()
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--amend", "-m", "records only")
    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    (root / MANIFEST).write_text(text, "utf-8")
    _commit(root)


def _remove_entry_and_edit(root: Path) -> None:
    _replace_entry(root, FROZEN, lambda _: "")
    (root / FROZEN).write_bytes((root / FROZEN).read_bytes().replace(b"owner", b"agent", 1))


def _head(root: Path) -> str:
    return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], check=True, capture_output=True,
                          text=True, env=GIT_ENV).stdout.strip()


def test_base_without_a_manifest_uses_the_commit_that_added_it(copy: Path) -> None:
    """SR-88: an entry removed and its record edited in one later commit, before the manifest is on main."""
    _adopt_on_a_branch(copy)
    first = _head(copy)
    _remove_entry_and_edit(copy)
    _commit(copy)
    _fails(copy, FROZEN, "entry was removed")
    assert f"compared with the base {first[:12]}" in _run(FROZEN_CHECK, "--root", str(copy), "--require-base").stdout


def test_deleting_and_adding_the_manifest_again_does_not_reset_the_base(copy: Path) -> None:
    _adopt_on_a_branch(copy)
    text = (copy / MANIFEST).read_text("utf-8")
    (copy / MANIFEST).unlink()
    _commit(copy)
    (copy / MANIFEST).write_text(text, "utf-8")
    _remove_entry_and_edit(copy)
    _commit(copy)
    _fails(copy, FROZEN, "entry was removed")


def test_merge_that_hides_the_first_manifest_does_not_reset_the_base(copy: Path) -> None:
    _adopt_on_a_branch(copy)
    text, first = (copy / MANIFEST).read_text("utf-8"), _head(copy)
    _git(copy, "checkout", "-q", "--detach", "origin/main")
    (copy / MANIFEST).parent.mkdir(parents=True, exist_ok=True)
    (copy / MANIFEST).write_text(text, "utf-8")
    _remove_entry_and_edit(copy)
    _commit(copy)
    _git(copy, "merge", "-q", "-s", "ours", "-m", "hide", first)
    _fails(copy, FROZEN, "entry was removed")


def test_rewritten_first_commit_fails_closed(copy: Path) -> None:
    """The commit that added the manifest is amended; a remote branch still holds the original."""
    _adopt_on_a_branch(copy)
    _git(copy, "update-ref", "refs/remotes/origin/work", "HEAD")
    _passes(copy, "--require-base")
    _remove_entry_and_edit(copy)
    _git(copy, "add", "-A")
    _git(copy, "commit", "-q", "--amend", "-m", "rewritten")
    r = _run(FROZEN_CHECK, "--root", str(copy))
    assert r.returncode == 2 and "not an ancestor of HEAD" in r.stderr, r.stdout + r.stderr


def test_manifest_never_committed_is_a_notice(copy: Path) -> None:
    _git(copy, "rm", "-q", "--cached", MANIFEST)
    _git(copy, "commit", "-q", "--amend", "-m", "records only")
    _git(copy, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert "NOTICE frozen-records: docs/process/FROZEN.toml was never committed" in _passes(copy, "--require-base")


def test_shallow_clone_is_not_mistaken_for_the_first_commit(copy: Path, tmp_path: Path) -> None:
    """The oldest commit of a shallow clone seems to add every file; it must not be used as the base."""
    _adopt_on_a_branch(copy)
    _git(copy, "branch", "work")
    _git(copy, "branch", "-f", "old", "origin/main")
    clone = tmp_path / "clone"
    _git(tmp_path, "clone", "-q", "--depth", "1", "--no-single-branch", copy.as_uri(), str(clone))
    _git(clone, "checkout", "-q", "--detach", "origin/work")
    _git(clone, "update-ref", "refs/remotes/origin/main", "origin/old")
    assert "SKIPPED, not passed" in _passes(clone)
    assert _run(FROZEN_CHECK, "--root", str(clone), "--require-base").returncode == 2


def test_missing_base_is_a_notice_unless_required(copy: Path) -> None:
    _git(copy, "update-ref", "-d", "refs/remotes/origin/main")
    assert "NOTICE" in (out := _passes(copy)) and "SKIPPED, not passed" in out
    assert _run(FROZEN_CHECK, "--root", str(copy), "--require-base").returncode == 2


@pytest.mark.parametrize("content", ["", "[[record]\n", '[[record]]\npath = "../x"\n'])
def test_unusable_manifest_fails(copy: Path, content: str) -> None:
    (copy / MANIFEST).write_text(content)
    assert _run(FROZEN_CHECK, "--root", str(copy)).returncode == 2
    (copy / MANIFEST).unlink()
    assert _run(FROZEN_CHECK, "--root", str(copy)).returncode == 2


# ---------------------------------------------------------------------------
# check_question_ids.py
# ---------------------------------------------------------------------------
def _ids(root: Path) -> subprocess.CompletedProcess[str]:
    _git(root, "add", "-A", "-f")  # the check scans tracked files
    return _run(ID_CHECK, "--root", str(root))


def _next_free(root: Path) -> int:
    return int(re.findall(r"next free ID is \*\*Q-(\d+)", (root / REGISTER).read_text("utf-8"))[-1])


def _append(root: Path, path: str, text: str) -> None:
    with (root / path).open("a", encoding="utf-8") as f:
        f.write(text)


def test_question_ids_of_this_repository_are_valid() -> None:
    r = _run(ID_CHECK)
    assert r.returncode == 0, r.stdout + r.stderr
    assert " 0 finding(s)" in r.stdout


def test_duplicate_question_id_fails(copy: Path) -> None:
    assert _ids(copy).returncode == 0
    _append(copy, REGISTER, "\n| Q-05 | another question |\n")
    r = _ids(copy)
    assert r.returncode == 1 and "Q-05 is registered twice" in r.stdout, r.stdout


def test_new_question_needs_a_new_next_free_note(copy: Path) -> None:
    n = _next_free(copy)
    _append(copy, REGISTER, f"\n| Q-{n} | a new question |\n")
    r = _ids(copy)
    assert r.returncode == 1 and f"it is Q-{n + 1}" in r.stdout, r.stdout
    _append(copy, REGISTER, f"\n**Next free ID.** next free ID is **Q-{n + 1}**.\n")
    assert _ids(copy).returncode == 0


def test_removed_question_row_fails(copy: Path) -> None:
    text = (copy / REGISTER).read_text("utf-8")
    cut = re.sub(rf"^\| Q-{_next_free(copy) - 1} \|.*\n", "", text, flags=re.M)
    assert cut != text
    (copy / REGISTER).write_text(cut, "utf-8")
    assert _ids(copy).returncode == 1


def test_unregistered_question_id_fails_in_any_tracked_file(copy: Path) -> None:
    n = _next_free(copy)
    (copy / "notes.md").write_text(f"first line\nsee Q-{n} and Q-{n + 40}a\n")
    r = _ids(copy)
    assert r.returncode == 1, r.stdout
    assert f"notes.md:2: Q-{n} is not registered" in r.stdout and f"Q-{n + 40} is not registered" in r.stdout


def test_aliases_ranges_and_next_free_mentions_pass(copy: Path) -> None:
    n = _next_free(copy)
    (copy / "notes.md").write_text(
        f"Q-1, Q-7, Q-11a, Q-12a, Q-70 (Q-8), Q-102…Q-123, Q-14x, ADR-Q2; next free ID is **Q-{n}**; next free Q-{n}\n"
    )
    r = _ids(copy)
    assert r.returncode == 0, r.stdout
    (copy / "notes.md").write_text(f"next free ID is Q-{n + 1}\n")
    assert _ids(copy).returncode == 1


def test_repeat_section_must_name_a_registered_question(copy: Path) -> None:
    n = _next_free(copy)
    _append(copy, REGISTER, "\n### Labels that name an existing question\n\n| Q-05 | repeated |\n")
    assert _ids(copy).returncode == 0
    _append(copy, REGISTER, f"| Q-{n} | not registered |\n")
    assert _ids(copy).returncode == 1


def test_gap_in_the_register_fails(copy: Path) -> None:
    """SR-90: a jump fails even with a matching next-free note."""
    n = _next_free(copy) + 5
    _append(copy, REGISTER, f"\n| Q-{n} | a new question |\n\n**Next free ID.** next free ID is **Q-{n + 1}**.\n")
    r = _ids(copy)
    assert r.returncode == 1 and f"5 ID(s) below the highest are not registered, first Q-{n - 5}" in r.stdout, r.stdout


@pytest.mark.parametrize("hyphen", ["\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2212", "\uff0d"])
def test_unicode_hyphens_are_read_as_hyphens(copy: Path, hyphen: str) -> None:
    n = _next_free(copy)
    (copy / "notes.md").write_text(f"registered: Q{hyphen}05\n", "utf-8")
    assert _ids(copy).returncode == 0
    (copy / "notes.md").write_text(f"see Q{hyphen}{n}\n", "utf-8")
    r = _ids(copy)
    assert r.returncode == 1 and f"notes.md:1: Q-{n} is not registered" in r.stdout, r.stdout
