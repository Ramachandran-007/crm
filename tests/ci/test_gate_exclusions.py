"""Q-98 (SRQ-1) named gate exclusions (S01-ratified §8.5, extended to S02 by S02-ratified §6 D-52, to S03 by
S03-ratified §1 D-58 and to S04 by S04-ratified §1 D-67): self-tests for ``tests/gate_exclusions.toml``, ``tests/revenueos_gate.py`` and
the root conftest's EXCLUDED reporting.

Each behavioural case runs a CHILD pytest in gate mode (``REVENUEOS_REQUIRE_IMPLEMENTATION=1``) with the
repository conftest, in a scratch tree that mirrors the repository layout:

    <d>/tests/gate_exclusions.toml                    (the repository file, or a mutation of it)
    <d>/tests/acceptance/test_error_precedence.py     (a stand-in N5 module with the SAME node ids)

The stand-in N5 test calls ``report_blocked`` with the recorded reason, exactly as the real N5 does
without an edge. Gate-mode variables are ``example-*`` placeholders on port 1 and are never contacted.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.ci_check, pytest.mark.security, pytest.mark.S01_SEC_80, pytest.mark.S01_SEC_87]

REPO = Path(__file__).resolve().parents[2]
TESTS = REPO / "tests"
EXCL_FILE = TESTS / "gate_exclusions.toml"
N5_MODULE = "tests/acceptance/test_error_precedence.py"
N5_FUNC = "test_n5_edge_413_is_error_v1"
N5_PARAMS = ("content-length", "chunked", "chunked-lying-content-length")
N5_IDS = tuple(f"{N5_MODULE}::{N5_FUNC}[{p}]" for p in N5_PARAMS)

sys.path.insert(0, str(TESTS))
import revenueos_gate as rg  # noqa: E402


def _reason() -> str:
    return rg.parse_exclusions(EXCL_FILE).entries[0].blocked_reason


def _n5_module(body: str = "report_blocked(REASON)", extra: str = "") -> str:
    return (
        "import pytest\n"
        "from revenueos_testlib import report_blocked\n\n"
        f"REASON = {_reason()!r}\n\n"
        f"@pytest.mark.parametrize('framing', {list(N5_PARAMS)!r})\n"
        f"def {N5_FUNC}(framing):\n"
        f"    {body}\n"
        f"{extra}"
    )


def _child(
    tmp_path: Path,
    *,
    toml: str | None = None,
    module: str | None = None,
    env: dict[str, str] | None = None,
    extra_files: dict[str, str] | None = None,
    args: tuple[str, ...] = (),
    gate: bool = True,
    write_n5: bool = True,
) -> tuple[subprocess.CompletedProcess, str]:
    d = tmp_path / "tree"
    (d / "tests" / "acceptance").mkdir(parents=True)
    (d / "tests" / "gate_exclusions.toml").write_text(EXCL_FILE.read_text() if toml is None else toml)
    if write_n5:
        (d / N5_MODULE).write_text(_n5_module() if module is None else module)
    for rel, text in (extra_files or {}).items():
        target = d / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if text.endswith("/"):
            target.mkdir(exist_ok=True)
        else:
            target.write_text(text)
    child_env = {
        k: v
        for k, v in os.environ.items()
        if not k.endswith("DATABASE_URL") and not k.startswith("PYTEST_") and not k.startswith("REVENUEOS_")
    }
    child_env["PYTHONPATH"] = str(TESTS)
    if gate:
        dsn = "postgresql" + "://example-user:example-pw@127.0.0.1:1/example_db"
        child_env.update(
            REVENUEOS_REQUIRE_IMPLEMENTATION="1",
            REVENUEOS_ENV="test",
            REVENUEOS_API_URL="http://127.0.0.1:1",
            REVENUEOS_INSPECTOR_DATABASE_URL=dsn,
            REVENUEOS_APP_DATABASE_URL=dsn,
            REVENUEOS_TOKEN_TENANT_A="example-token-a",
            REVENUEOS_TOKEN_TENANT_B="example-token-b",
        )
    for k, v in (env or {}).items():
        if v is None:
            child_env.pop(k, None)
        else:
            child_env[k] = v
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rA", "-p", "no:cacheprovider", "-p", "conftest",
         "--basetemp", str(tmp_path / "bt"), "--rootdir", str(d), *args, str(d / "tests")],
        cwd=d,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return r, r.stdout + r.stderr


def _summary(out: str) -> str:
    rx = re.compile(r"^=*\s*(\d+ [a-z]+(, \d+ [a-z]+)*) in [\d.]+s\b")
    lines = [m.group(1) for ln in out.splitlines() if (m := rx.match(ln.strip()))]
    return lines[-1] if lines else out[-500:]


# ---------------------------------------------------------------------------
# The repository file
# ---------------------------------------------------------------------------
@pytest.mark.S04_SEC_18
def test_repository_file_lists_exactly_the_three_n5_ids() -> None:
    """The committed file is valid and names exactly the three N5 parametrisations, each with the
    ruling reference, the compensating control (S01-SEC-79, 64 KiB) and the expiry."""
    excl = rg.parse_exclusions(EXCL_FILE)
    assert tuple(e.id for e in excl.entries) == N5_IDS
    for e in excl.entries:
        assert e.row.startswith("S01-SEC-80")
        assert "S01-ratified.md §8.5 SRQ-1" in e.ruling and "S02-ratified.md §6 D-52" in e.ruling
        assert "S03-ratified.md §1 D-58" in e.ruling and "S04-ratified.md §1 D-67" in e.ruling
        assert "S01-SEC-79" in e.compensating_control and "64 KiB" in e.compensating_control
        assert e.expires == "first non-local deployment or G5, whichever comes first"


@pytest.mark.S04_SEC_18
def test_the_quoted_ruling_is_the_one_in_the_decision_record() -> None:
    """D-67: the file quotes the rule. The quote is the "Rule for the work" cell of the ratified record, word for word."""
    header = " ".join(ln.removeprefix("#").strip() for ln in EXCL_FILE.read_text().splitlines() if ln.startswith("#"))
    record = (REPO / "docs" / "decisions" / "S04-ratified.md").read_text()
    rows = [ln for ln in record.splitlines() if ln.startswith("| **D-67**")]
    assert len(rows) == 1
    rule = rows[0].strip("| ").rsplit(" | ", 1)[1]
    assert rule.startswith("The same three tests") and rule.endswith("unless the owner rules again."), rule
    assert f'"{rule}"' in header


def test_repository_reason_equals_the_real_n5_reason() -> None:
    """The recorded BLOCKED reason is byte-for-byte the one the real N5 test reports, so the real test
    (not only the stand-in) is the one excluded."""
    src = (REPO / N5_MODULE).read_text()
    m = re.search(r'^BLOCKED_EDGE = "(.*)"$', src, re.M)
    assert m, "BLOCKED_EDGE constant not found in the real N5 module"
    assert {e.blocked_reason for e in rg.parse_exclusions(EXCL_FILE).entries} == {m.group(1)}


def test_repository_ids_are_collected_from_the_real_module() -> None:
    """The three ids are exactly the parametrisations pytest collects from the real module (dev mode,
    collect only; nothing runs)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("REVENUEOS_") and not k.endswith("DATABASE_URL")}
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", N5_MODULE],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=120,
    )
    got = tuple(ln for ln in r.stdout.splitlines() if f"::{N5_FUNC}[" in ln)
    assert got == N5_IDS, r.stdout[-1500:]


def test_repository_context_is_local_today() -> None:
    """With a local profile and loopback targets, today's repository has no expiry marker. This row FAILS
    once G5_GATE.md, S05_GATE.md or a non-local infra directory appears: remove the exclusion then."""
    assert rg.context_problems({"REVENUEOS_ENV": "test", "REVENUEOS_API_URL": "http://127.0.0.1:8000"}, REPO) == []


GITHUB_HOSTED = {"CI": "true", "GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted"}
LOOPBACK_DSN = "postgresql" + "://example-user:example-pw@127.0.0.1:25433/revenueos_test"


def test_github_hosted_ci_run_on_loopback_is_a_local_run() -> None:
    """S01-ratified §8.6: CI uses the SAME gate configuration. A GitHub-hosted CI run (``make gate-s01``:
    test profile, API and DSNs on 127.0.0.1) is a local run for the exclusion file: the CI variables are not
    an invalidation reason (the ephemeral runner VM is not a deployment)."""
    env = {**GITHUB_HOSTED, "REVENUEOS_ENV": "test", "REVENUEOS_API_URL": "http://127.0.0.1:28100",
           "REVENUEOS_APP_DATABASE_URL": LOOPBACK_DSN, "REVENUEOS_INSPECTOR_DATABASE_URL": LOOPBACK_DSN,
           "REVENUEOS_MIGRATION_DATABASE_URL": LOOPBACK_DSN}
    assert rg.context_problems(env, REPO) == []


@pytest.mark.parametrize(
    "over,why",
    [({"REVENUEOS_ENV": None}, "non-local profile"),
     ({"REVENUEOS_API_URL": "https://api.example.com"}, "non-local deployment target"),
     ({"REVENUEOS_APP_DATABASE_URL": "postgresql" + "://u:p@db.example.com/x"}, "non-local deployment target"),
     ({"REVENUEOS_DEPLOYMENT_TARGET": "staging"}, "non-local deployment marker")],
    ids=["profile-unset", "api-remote", "dsn-remote", "deployment-marker"],
)
def test_github_hosted_ci_does_not_relax_the_invalidation(over: dict, why: str) -> None:
    """Negative control: being in CI changes nothing else; every non-local signal still invalidates the file."""
    env = {**GITHUB_HOSTED, "REVENUEOS_ENV": "test", "REVENUEOS_API_URL": "http://127.0.0.1:28100"}
    for k, v in over.items():
        if v is None:
            env.pop(k, None)
        else:
            env[k] = v
    problems = rg.context_problems(env, REPO)
    assert any(why in p for p in problems), problems


# ---------------------------------------------------------------------------
# Behaviour in a gate run
# ---------------------------------------------------------------------------
def test_excluded_reported_excluded_never_passed(tmp_path: Path) -> None:
    """The three N5 ids report BLOCKED with the recorded reason -> ``3 excluded``, exit 0, never ``passed``;
    the summary section shows the EXCLUDED count and each id with ruling, control and expiry."""
    r, out = _child(tmp_path)
    summary = _summary(out)
    assert r.returncode == 0, out[-3000:]
    assert summary.startswith("3 excluded"), summary
    assert "passed" not in summary and "skipped" not in summary and "failed" not in summary, summary
    assert "EXCLUDED: 3" in out, out[-3000:]
    for nid in N5_IDS:
        assert f"EXCLUDED {nid}" in out, out[-3000:]
    assert "compensating control: S01-SEC-79" in out and "expires: first non-local deployment or G5" in out


def test_excluded_reported_excluded_in_github_hosted_ci(tmp_path: Path) -> None:
    """The same child gate run with the GitHub-hosted CI variables set: still ``3 excluded``, exit 0, never
    passed (CI and the local gate use one configuration, S01-ratified §8.6)."""
    r, out = _child(tmp_path, env=GITHUB_HOSTED)
    summary = _summary(out)
    assert r.returncode == 0 and summary.startswith("3 excluded"), out[-3000:]
    assert "passed" not in summary and "EXCLUDED: 3" in out and "INVALID" not in out, out[-3000:]


def test_unlisted_blocked_still_fails(tmp_path: Path) -> None:
    """Any test NOT listed still fails when BLOCKED (SR-06 unchanged), in the same run."""
    module = _n5_module(extra="\n\ndef test_other_blocked():\n    report_blocked('another check')\n")
    r, out = _child(tmp_path, module=module)
    assert r.returncode == 1, out[-3000:]
    assert _summary(out).startswith("1 failed, 3 excluded"), _summary(out)
    assert "FAILED" in out and "test_other_blocked" in out and "BLOCKED: another check" in out


def test_unlisted_parametrisation_of_the_same_function_still_fails(tmp_path: Path) -> None:
    """A fourth parametrisation of the N5 function is not listed -> it fails when BLOCKED."""
    module = _n5_module().replace(repr(list(N5_PARAMS)), repr([*N5_PARAMS, "te-cl"]))
    r, out = _child(tmp_path, module=module)
    assert r.returncode == 1 and _summary(out).startswith("1 failed, 3 excluded"), out[-3000:]


@pytest.mark.parametrize(
    "body,why",
    [
        ("pass", "did not report BLOCKED"),
        ("report_blocked('a different reason')", "not the recorded reason"),
        ("assert False, 'real failure'", "other than its recorded BLOCKED reason"),
    ],
    ids=["passes-stale", "other-blocked-reason", "real-failure"],
)
def test_excluded_test_with_any_other_outcome_fails(tmp_path: Path, body: str, why: str) -> None:
    """An excluded test is EXCLUDED only for its exact recorded BLOCKED reason. A pass (stale exclusion),
    another BLOCKED reason or a real failure is a FAILURE, never EXCLUDED and never passed."""
    r, out = _child(tmp_path, module=_n5_module(body=body))
    summary = _summary(out)
    assert r.returncode == 1, out[-3000:]
    assert summary.startswith("3 failed") and "excluded" not in summary and "passed" not in summary, summary
    assert why in out, out[-3000:]
    assert "EXCLUDED: 0" in out


def test_caught_blocked_in_excluded_test_is_not_a_pass(tmp_path: Path) -> None:
    """The excluded test catches the BLOCKED exception and passes: the structured signal still makes it
    EXCLUDED-or-failed, never passed (here: failed, since a caught exception is not the BLOCKED outcome)."""
    body = "try:\n        report_blocked(REASON)\n    except BaseException:\n        pass"
    r, out = _child(tmp_path, module=_n5_module(body=body))
    assert r.returncode == 1 and "passed" not in _summary(out), out[-3000:]


# ---------------------------------------------------------------------------
# Fail closed: the file
# ---------------------------------------------------------------------------
def _mutate(old: str, new: str, count: int = 1) -> str:
    text = EXCL_FILE.read_text()
    assert old in text, old
    return text.replace(old, new, count)


ENTRY_RULING = (
    "docs/decisions/S01-ratified.md §8.5 SRQ-1: named exclusion for S01; S02-ratified.md §6 D-52: extended to S02; "
    "S03-ratified.md §1 D-58: extended to S03; S04-ratified.md §1 D-67: extended to S04 only"
)
TOP_D52 = "; extended to S02 by docs/decisions/S02-ratified.md §6 D-52 (owner, 2026-12-25)"
TOP_D58 = ", to S03 by docs/decisions/S03-ratified.md §1 D-58 (owner, 2026-12-26)"
TOP_D67 = " and to S04 by docs/decisions/S04-ratified.md §1 D-67 (owner, 2026-12-27)"


@pytest.mark.parametrize(
    "old,new,why",
    [
        (f"{N5_FUNC}[content-length]\"", f"{N5_FUNC}[bogus]\"", "matches no collected test"),
        (f"{N5_FUNC}[content-length]\"", f"{N5_FUNC}[*]\"", "wildcard"),
        (f"{N5_FUNC}[content-length]\"", f"{N5_FUNC}[content-*]\"", "wildcard"),
        (f"{N5_FUNC}[content-length]\"", f"{N5_FUNC}?\"", "wildcard"),
        (f"::{N5_FUNC}[content-length]\"", f"::{N5_FUNC}\"", "outside the ruled scope"),
        (f"{N5_MODULE}::{N5_FUNC}[content-length]\"", f"{N5_MODULE}\"", "prefixes are refused"),
        ("tests/acceptance/test_error_precedence.py::", "tests/acceptance/::", "prefixes are refused"),
        (f"{N5_MODULE}::{N5_FUNC}[content-length]\"", "tests/acceptance/test_nope.py::test_x[a]\"", "outside the ruled scope"),
        ('row = "S01-SEC-80 (Q-9 N5, Q-10 edge 413): accurate', 'row = "S01-SEC-79 (no ruling): accurate', "no owner ruling"),
        (ENTRY_RULING, "owner said so", "must cite"),
        *((ENTRY_RULING, "docs/decisions/" + "; ".join(p for p in ENTRY_RULING.split("; ") if ruled not in p), "must cite")
          for ruled in ("D-52", "D-58", "D-67", "SRQ-1")),
        *((top, "", "'ruling' must cite S02-ratified.md D-52, S03-ratified.md D-58, S04-ratified.md D-67")
          for top in (TOP_D52, TOP_D58, TOP_D67)),
        ('compensating_control = "S01-SEC-79: the API', 'compensating_control = "none: the API', "S01-SEC-79"),
        ('expires = "first non-local deployment or G5, whichever comes first"', 'expires = "never"', "expiry must read"),
        *(('stage = "S04"', f'stage = "{s}"', "S01 to S04 only") for s in ("S01", "S02", "S03", "S05")),
        ("[expiry]", "extra = 1\n[expiry]", "unknown top-level key"),
        ('blocked_reason = "no edge', 'note = "x"\nblocked_reason = "no edge', "unknown key"),
    ],
    ids=[
        "no-match", "wildcard-star", "wildcard-partial", "wildcard-qmark", "function-prefix", "module-prefix",
        "directory-prefix", "other-function", "unruled-row", "no-ruling-ref",
        "entry-without-d52", "entry-without-d58", "entry-without-d67", "entry-without-s01-ruling", "top-ruling-without-d52",
        "top-ruling-without-d58", "top-ruling-without-d67", "no-control", "no-expiry", "stage-s01", "stage-s02", "stage-s03",
        "stage-s05",
        "unknown-top-key", "unknown-entry-key",
    ],
)
def test_invalid_file_fails_the_run(tmp_path: Path, old: str, new: str, why: str) -> None:
    """Every malformed, widened or unruled exclusion file fails the run (usage error, exit 4) before any
    test runs."""
    r, out = _child(tmp_path, toml=_mutate(old, new))
    assert r.returncode == 4, out[-3000:]
    assert why in out and "SRQ-1" in out, out[-3000:]


def test_duplicate_entry_fails_the_run(tmp_path: Path) -> None:
    text = EXCL_FILE.read_text()
    first = text[text.index("[[exclusion]]") : text.index("[[exclusion]]", text.index("[[exclusion]]") + 1)]
    r, out = _child(tmp_path, toml=text + "\n" + first)
    assert r.returncode == 4 and "duplicate id" in out, out[-3000:]


# ---------------------------------------------------------------------------
# Fail closed: non-local run and expiry markers
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "env,files,why",
    [
        ({"REVENUEOS_ENV": None}, {}, "non-local profile"),
        ({"REVENUEOS_ENV": "production"}, {}, "non-local profile"),
        ({"REVENUEOS_ENV": "staging"}, {}, "non-local profile"),
        ({"REVENUEOS_ENV": "Test"}, {}, "non-local profile"),
        ({"REVENUEOS_API_URL": "https://api.example.com"}, {}, "non-local deployment target"),
        ({"REVENUEOS_EDGE_URL": "https://edge.example.net"}, {}, "non-local deployment target"),
        ({"REVENUEOS_APP_DATABASE_URL": "postgresql" + "://example-user:example-pw@db.example.com:5432/x"}, {},
         "non-local deployment target"),
        ({"REVENUEOS_DEPLOYMENT_TARGET": "staging"}, {}, "non-local deployment marker"),
        ({}, {"docs/evidence/G5_GATE.md": "# G5\n"}, "G5 reached"),
        ({}, {"docs/evidence/S05_GATE.md": "# S05\n"}, "for S01 to S04 only (D-67)"),
        ({}, {"docs/evidence/S10_GATE.md": "# S10\n"}, "for S01 to S04 only (D-67)"),
        ({}, {"docs/evidence/s5_gate.md": "# S05\n"}, "for S01 to S04 only (D-67)"),
        ({}, {"docs/evidence/SXX_GATE.md": "# ?\n"}, "stage cannot be read"),
        ({}, {"infra/cloud/": "/"}, "non-local deployment configuration"),
    ],
    ids=[
        "profile-unset", "profile-production", "profile-staging", "profile-miscased", "api-url-remote",
        "edge-url-remote", "dsn-remote", "deployment-marker-env", "g5-gate-record", "s05-gate-record",
        "s10-gate-record", "s5-lower-case-gate-record", "unreadable-gate-record", "infra-non-local-dir",
    ],
)
@pytest.mark.S04_SEC_18
def test_non_local_or_expired_invalidates_the_file(tmp_path: Path, env: dict, files: dict, why: str) -> None:
    """A non-local profile, a non-loopback target, or any expiry marker makes the exclusion file INVALID:
    the run fails (exit 4) and N5 is never reported EXCLUDED."""
    r, out = _child(tmp_path, env=env, extra_files=files)
    assert r.returncode == 4, out[-3000:]
    assert why in out and "INVALID" in out and "EXCLUDED: 3" not in out, out[-3000:]


@pytest.mark.S04_SEC_18
def test_the_s04_gate_record_does_not_end_the_exclusion(tmp_path: Path) -> None:
    """D-67: the exclusion is valid until the S05 gate record, so with the gate records of S01 to S04 and nothing else the
    three ids are still EXCLUDED (never passed). Same layout as ``s05-gate-record`` above, which fails."""
    r, out = _child(tmp_path, extra_files={f"docs/evidence/S0{n}_GATE.md": f"# S0{n}\n" for n in (1, 2, 3, 4)})
    summary = _summary(out)
    assert r.returncode == 0 and summary.startswith("3 excluded") and "passed" not in summary, out[-3000:]
    assert "EXCLUDED: 3" in out and "INVALID" not in out, out[-3000:]


def _evidence_problems(tmp_path: Path, *names: str) -> list[str]:
    """``context_problems`` of a local run in a temporary tree whose docs/evidence holds exactly ``names``."""
    for name in names:
        (tmp_path / "docs" / "evidence" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "docs" / "evidence" / name).touch()
    return rg.context_problems({"REVENUEOS_ENV": "test"}, tmp_path)


@pytest.mark.parametrize(
    "name,why",
    [
        *((n, "for S01 to S04 only (D-67)") for n in (
            "S05_GATE.md", "S5_GATE.md", "s05_gate.md", "S05_Gate.MD", "S005_GATE.md", "S100_GATE.md", "s12_gate.md",
            "S05-GATE.md", "S05GATE.md", "S05_GATE_v2.md", "S05_GATE", "s05_gate_0123abc")),
        *((n, "G5 reached") for n in ("G5_GATE.md", "g5_gate.md", "G5_Gate.md", "G05_GATE.md", "G6_GATE.md")),
        *((n, "stage cannot be read") for n in (
            "SXX_GATE.md", "S_GATE.md", "SGATE.md", "SXXGATE.md", "S05a_GATE.md", "S4b_GATE.md", "GATE.md", "GATE_S03.md",
            "stage-5-gate.md", "S-5_GATE.md", "Sprint5_GATE.md", "G_GATE.md")),
        *((n, "is not plain ASCII") for n in ("\uff33\uff10\uff14_GATE.md", "\u040504_GATE.md")),
    ],
)
@pytest.mark.S04_SEC_18
def test_sr106_gate_record_in_any_spelling_ends_the_exclusion(tmp_path: Path, name: str, why: str) -> None:
    """SR-106: any case, any number of digits; a gate record whose stage cannot be read is refused (fail closed). The S01
    to S04 records beside it do not hide it, and it is the only problem reported."""
    problems = _evidence_problems(tmp_path, *(f"S0{n}_GATE.md" for n in (1, 2, 3, 4)), name)
    assert len(problems) == 1 and why in problems[0] and f"docs/evidence/{ascii(name)[1:-1]} " in problems[0], problems


@pytest.mark.parametrize(
    "name,why",
    [
        # the two ways around the check: a record below the top level, and a letter that only looks like ours
        ("s05_owner/S05_GATE.md", "for S01 to S04 only (D-67)"),
        ("s04_gate_0123abc/deep/s5_gate.md", "for S01 to S04 only (D-67)"),
        ("s04_owner/G5_GATE.md", "G5 reached"),
        ("s04_owner/GATE.md", "stage cannot be read"),
        ("S05_G\u0410TE.md", "is not plain ASCII"),
        ("s05_owner/S05_G\u0410TE.md", "is not plain ASCII"),
        ("notes_\u0410.md", "is not plain ASCII"),
        # names like the harmless ones below, which must stay refused
        ("gate_s05.log", "for S01 to S04 only (D-67)"),
        ("fi_gate_s05.log", "for S01 to S04 only (D-67)"),
        ("gate-g1-g5.log", "G5 reached"),
        ("gate-stage5.log", "stage cannot be read"),
        ("gate_5.log", "stage cannot be read"),
        ("gate-fi.md", "stage cannot be read"),
    ],
)
def test_sr108_gate_record_below_the_top_level_or_with_foreign_letters(tmp_path: Path, name: str, why: str) -> None:
    """SR-108: the whole tree is read, and a name that is not plain ASCII is refused whatever it seems to say."""
    problems = _evidence_problems(tmp_path, *(f"S0{n}_GATE.md" for n in (1, 2, 3, 4)), name)
    assert len(problems) == 1 and why in problems[0] and f"docs/evidence/{ascii(name)[1:-1]} " in problems[0], problems


def test_sr108_a_symbolic_link_in_the_evidence_is_refused(tmp_path: Path) -> None:
    """A linked directory is not walked, so a record behind it would not be seen."""
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "S05_GATE.md").touch()
    (tmp_path / "docs" / "evidence").mkdir(parents=True)
    (tmp_path / "docs" / "evidence" / "s03_more").symlink_to(tmp_path / "elsewhere")
    problems = _evidence_problems(tmp_path, "S03_GATE.md")
    assert len(problems) == 1 and "docs/evidence/s03_more is a symbolic link" in problems[0], problems


@pytest.mark.parametrize(
    "name",
    [
        "gate-fi.log", "gate_logs/run.log", "fi_gate_s02.log",  # the mistaken refusals that SR-108 lists
        # logs that the S01 and S02 evidence directories hold, and the S03 review file
        *(f"s02_gate_0123abc/{n}" for n in (
            "gate-a07.log", "gate-fi.log", "gate-s01.log", "gate-full.log", "gate-exclusions-report.txt", "gate-g1-g3.log",
            "gate-g4-failure-injection.log", "SHA256SUMS")),
        "s02_gate_0123abc/api8000.log.gz", "S03_SECURITY_REVIEW.md",
        # refused until D-58 moved the end from the S03 to the S04 gate record
        "S03_GATE.md", "S3_GATE.md", "s3_gate.md", "s03_gate.md", "S03_Gate.MD", "S003_GATE.md", "S03-GATE.md", "S03GATE.md",
        "S03_GATE_v2.md", "S03_GATE", "s03_gate_0123abc", "s03_owner/S03_GATE.md", "s02_gate_0123abc/deep/s3_gate.md",
        "gate_s03.log", "fi_gate_s03.log", "S04_SECURITY_REVIEW.md",
        # refused until D-67 moved the end from the S04 to the S05 gate record
        "S04_GATE.md", "S4_GATE.md", "s4_gate.md", "s04_gate.md", "S04_Gate.MD", "S004_GATE.md", "S04-GATE.md", "S04GATE.md",
        "S04_GATE_v2.md", "S04_GATE", "s04_gate_0123abc", "s04_owner/S04_GATE.md", "s03_gate_0123abc/deep/s4_gate.md",
        "gate_s04.log", "fi_gate_s04.log", "S05_SECURITY_REVIEW.md",
    ],
)
def test_sr108_harmless_names_do_not_end_the_exclusion(tmp_path: Path, name: str) -> None:
    assert _evidence_problems(tmp_path, "S01_GATE.md", "S02_GATE.md", name) == []


@pytest.mark.S04_SEC_18
def test_sr106_records_up_to_s04_and_other_files_do_not_end_the_exclusion(tmp_path: Path) -> None:
    """Negative control: S00 to S04 in every spelling, G gates before G5, and names that only contain the letters."""
    assert _evidence_problems(
        tmp_path,
        *(f"{s}{n}_{g}" for s in "Ss" for n in ("0", "00", "1", "01", "2", "02", "002", "3", "03", "003", "4", "04", "004") for g in ("GATE.md", "gate.md")),
        "S02GATE.md", "s02_gate_0123abc", "s01_gate_hosted_78668fe", "S03_GATE_NOTES.md", "G4_GATE.md", "g0_gate.md",
        "S03_SECURITY_REVIEW.md", "S03_TEST_PLAN.md", "investigate.md", "s03_aggregate.json", "s02_baseline",
    ) == []


# ---------------------------------------------------------------------------
# Scope
# ---------------------------------------------------------------------------
def test_module_outside_the_run_is_inactive(tmp_path: Path) -> None:
    """A gate run of other paths (e.g. ``tests/failure_injection``) does not collect the N5 module: its
    entries are listed as inactive and nothing is excluded."""
    r, out = _child(tmp_path, extra_files={"tests/other/test_ok.py": "def test_ok():\n    pass\n"},
                    args=("--ignore", str(tmp_path / "tree" / "tests" / "acceptance")))
    assert r.returncode == 0 and _summary(out) == "1 passed", out[-3000:]
    assert "EXCLUDED: 0" in out and out.count("inactive (module not part of this run)") == 3


@pytest.mark.S04_SEC_18
def test_missing_module_fails_the_run(tmp_path: Path) -> None:
    """An entry whose module file does not exist fails the run (a typo cannot make it silently inactive).
    Control: ``test_module_outside_the_run_is_inactive`` (same layout, module present) exits 0."""
    r, out = _child(tmp_path, write_n5=False, extra_files={"tests/other/test_ok.py": "def test_ok():\n    pass\n"})
    assert r.returncode == 4 and "names a module that does not exist" in out, out[-3000:]


def test_deselection_does_not_hide_a_bad_entry(tmp_path: Path) -> None:
    """Matching runs BEFORE ``-k`` deselection: a bogus id still fails the run even when ``-k`` would have
    deselected the module's tests."""
    toml = _mutate(f"{N5_FUNC}[content-length]\"", f"{N5_FUNC}[bogus]\"")
    r, out = _child(tmp_path, toml=toml, args=("-k", "nothing_matches_this"))
    assert r.returncode == 4 and "matches no collected test" in out, out[-3000:]


def test_dev_mode_ignores_the_file(tmp_path: Path) -> None:
    """Dev mode: the file is not read; N5 is skipped as BLOCKED (never EXCLUDED, never passed)."""
    r, out = _child(tmp_path, gate=False)
    summary = _summary(out)
    assert r.returncode == 0 and summary.startswith("3 skipped") and "EXCLUDED" not in out, out[-3000:]
