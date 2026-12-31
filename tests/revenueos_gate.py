"""Named gate exclusions (Q-98 (SRQ-1), S01-ratified §8.5): loader, validator and run-context checks.

QA-owned; imports no implementation code. Used by the root ``conftest.py`` in gate mode
(``REVENUEOS_REQUIRE_IMPLEMENTATION=1``) only.

The owner ruled (S01-ratified §8.5, Q-98 (SRQ-1)) that the edge-413 rows (S01-SEC-80 / Q-71 (Q-9) N5) may be a
**named exclusion**, and extended it to S02 (S02-ratified §6, D-52), to S03 (S03-ratified §1, D-58) and to S04
(S04-ratified §1, D-67); it ends with the S05 gate record. The exact test IDs are listed in a gate configuration
file (``tests/gate_exclusions.toml``) and reported as **EXCLUDED, never as passed**. Compensating control:
the API's own byte-counted 64 KiB limit (S01-SEC-79). The exclusion **expires at the first non-local
deployment or at G5, whichever comes first**. Every other BLOCKED check still fails in gate mode
(SR-06 unchanged).

Fail-closed rules implemented here (each has a self-test in ``tests/ci/test_gate_exclusions.py``):

1. **Ruled scope only.** ``RULED_EXCLUSIONS`` is the hard-coded set of rows the owner has ruled
   excludable, each with the ONE test function it may name. Any other row or function is refused. A new
   exclusion therefore needs an owner ruling AND a reviewed code change here, never just a config edit.
2. **Exact node IDs.** An entry is ``<repo-relative path>.py::<function>[<param id>]`` (the parameter
   part is required when the function is parametrised). Wildcards (``*``, ``?``), whitespace, a bare
   module or function (prefix), ``::`` class paths and duplicates are refused.
3. **Every field present and meaningful.** ``id``, ``row``, ``ruling`` (must cite S01-ratified §8.5
   Q-98 (SRQ-1), S02-ratified D-52, S03-ratified D-58 and S04-ratified D-67; so must the file's own ``ruling``, and
   its ``stage`` must be ``S04``), ``compensating_control`` (must cite S01-SEC-79 and 64 KiB), ``expires`` (must name G5 and the
   first non-local deployment) and ``blocked_reason`` (the exact BLOCKED reason the test reports).
   Unknown keys are refused.
4. **Run context = local.** "Non-local deployment" is detected, and the file is then INVALID (usage
   error, exit 4), when any of these holds:
     * ``REVENUEOS_ENV`` is not exactly ``local`` or ``test`` (unset = production, D-12);
     * a target URL (``REVENUEOS_API_URL``, ``REVENUEOS_FAULTY_API_URL``, ``REVENUEOS_EDGE_URL``) or the
       host of any ``*DATABASE_URL`` is not loopback (``127.0.0.1``, ``::1``, ``localhost``) or a Unix
       socket.
5. **Expiry markers** (any one makes the file INVALID):
     * ``docs/evidence/G5_GATE.md`` exists (G5 reached; a later G gate counts too);
     * any ``docs/evidence/S<number>_GATE.md`` with a number >= 5 exists (``EXPIRES_AT_STAGE``; the exclusion is
       for S01 to S04 only, D-67). An evidence directory such as ``s05_gate_<commit>`` counts as well;
     * a name in ``docs/evidence`` looks like a gate record, but its stage cannot be read (SR-106);
     * a name in ``docs/evidence`` is not plain ASCII, or is a symbolic link (SR-108).
     Names are read at every level, in any case and with any number of digits: ``s5_gate.md`` is S05 (SR-106). Gate
     logs such as ``gate-fi.log`` or ``gate_logs`` are not records, unless they name S05, G5 or later (SR-108);
     * any directory under ``infra/`` other than ``infra/local`` exists (non-local deployment
       configuration has been added to the repository);
     * the environment variable ``REVENUEOS_DEPLOYMENT_TARGET`` is set to anything (an operator marker
       for a non-local deployment run).
6. **Collection match** (in ``conftest``): when the entry's module is part of the run, the exact ID must
   be collected (before any ``-k``/``-m`` deselection), otherwise the run fails (exit 4). A module that
   does not exist on disk fails the run too. A module that exists but is outside the run's paths makes
   the entry inactive for that run (listed in the summary).
7. **Outcome match** (in ``conftest``): an excluded test is reported EXCLUDED only if it reported
   ``BLOCKED`` through ``revenueos_testlib.report_blocked`` with exactly ``blocked_reason``. If it passed,
   failed for any other reason or was BLOCKED for another reason, it is a FAILURE.
"""

from __future__ import annotations

import hashlib
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

EXCLUSIONS_RELPATH = "tests/gate_exclusions.toml"

# Rows the owner has ruled excludable -> (ruling reference, the ONE test function the entry may name).
RULED_EXCLUSIONS: dict[str, tuple[str, str]] = {
    "S01-SEC-80": (
        "S01-ratified.md §8.5 SRQ-1; S02-ratified.md §6 D-52; S03-ratified.md §1 D-58; S04-ratified.md §1 D-67",
        "tests/acceptance/test_error_precedence.py::test_n5_edge_413_is_error_v1",
    ),
}

LAST_STAGE = "S04"  # D-67: the last stage the exclusion file is valid for
EXPIRES_AT_STAGE = 5  # the gate record of this stage, or of any later one, ends the exclusion
EXPIRES_AT_G = 5  # the same for the G gates
# The rulings that extended SRQ-1, one stage each. Every one must be cited.
EXTENSIONS = (("S02-ratified.md", "D-52"), ("S03-ratified.md", "D-58"), ("S04-ratified.md", "D-67"))
EXTENSIONS_TEXT = ", ".join(" ".join(pair) for pair in EXTENSIONS)

# Names in docs/evidence, in lower case (SR-106, SR-108). A name whose stage is read by GATE_RECORD_RE is judged by its
# number. GATE_LOG_RE is the log or log directory of a gate target ("gate-fi.log", "gate_logs", "fi_gate_s02.log"): each
# of its words that may name a stage is judged. Any other name that GATE_LOOKALIKE_RE finds is refused: "gate" as a word
# of its own (so not "investigate"), or directly after a short S or G prefix ("sxxgate").
GATE_RECORD_RE = re.compile(r"(?P<kind>[sg])(?P<number>\d+)[\W_]*gate")
GATE_LOG_RE = re.compile(r"(?:fi[-_])?gate(?P<words>(?:[-_][a-z][a-z0-9]*)+)(?:\.(?:log|txt)(?:\.gz)?)?")
GATE_LOOKALIKE_RE = re.compile(r"(?<![a-z])gates?(?![a-z])|^[sg][a-z0-9]{0,3}[\W_]*gates?(?![a-z])")

TOP_KEYS = {"schema", "stage", "ruling", "expiry", "exclusion"}
ENTRY_KEYS = {"id", "row", "ruling", "compensating_control", "expires", "blocked_reason"}
EXPIRY_KEYS = {"rule"}
ID_RE = re.compile(r"^(?P<module>tests/[A-Za-z0-9_/]+\.py)::(?P<func>test_[A-Za-z0-9_]+)(?P<param>\[[A-Za-z0-9_.\-]+\])?$")
LOCAL_PROFILES = ("local", "test")
LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}
URL_VARS = ("REVENUEOS_API_URL", "REVENUEOS_FAULTY_API_URL", "REVENUEOS_EDGE_URL")
DEPLOYMENT_MARKER_ENV = "REVENUEOS_DEPLOYMENT_TARGET"


class ExclusionError(Exception):
    """The exclusion file is invalid, expired or used outside a local run: the run must fail."""


@dataclass(frozen=True)
class Exclusion:
    id: str
    row: str
    ruling: str
    compensating_control: str
    expires: str
    blocked_reason: str

    @property
    def module(self) -> str:
        return self.id.split("::", 1)[0]


@dataclass(frozen=True)
class ExclusionSet:
    path: Path
    sha256: str
    entries: tuple[Exclusion, ...]

    def by_id(self) -> dict[str, Exclusion]:
        return {e.id: e for e in self.entries}


def _need_str(obj: dict, key: str, where: str) -> str:
    val = obj.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ExclusionError(f"{where}: '{key}' must be a non-empty string")
    return val


def parse_exclusions(path: Path) -> ExclusionSet:
    """Parse and validate the file's CONTENT (rules 1-3). Raises ``ExclusionError``."""
    raw = path.read_bytes()
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ExclusionError(f"{path}: not valid UTF-8 TOML ({exc})") from None
    unknown = set(data) - TOP_KEYS
    if unknown:
        raise ExclusionError(f"{path}: unknown top-level key(s) {sorted(unknown)}")
    if data.get("schema") != 1:
        raise ExclusionError(f"{path}: 'schema' must be 1")
    if data.get("stage") != LAST_STAGE:
        raise ExclusionError(f"{path}: 'stage' must be \"{LAST_STAGE}\" (the SRQ-1 exclusion is for S01 to S04 only, D-67)")
    top_ruling = _need_str(data, "ruling", str(path))
    if "S01-ratified.md" not in top_ruling or "§8.5" not in top_ruling:
        raise ExclusionError(f"{path}: 'ruling' must cite S01-ratified.md §8.5 (SRQ-1)")
    if not _cites_extensions(top_ruling):
        raise ExclusionError(f"{path}: 'ruling' must cite {EXTENSIONS_TEXT} (the extensions of SRQ-1)")
    expiry = data.get("expiry")
    if not isinstance(expiry, dict) or set(expiry) != EXPIRY_KEYS:
        raise ExclusionError(f"{path}: [expiry] must hold exactly {sorted(EXPIRY_KEYS)}")
    _check_expires_text(_need_str(expiry, "rule", f"{path} [expiry]"), f"{path} [expiry]")
    items = data.get("exclusion")
    if not isinstance(items, list) or not items:
        raise ExclusionError(f"{path}: at least one [[exclusion]] entry is required (delete the file instead)")
    entries: list[Exclusion] = []
    seen: set[str] = set()
    for n, item in enumerate(items, 1):
        where = f"{path} [[exclusion]] #{n}"
        if not isinstance(item, dict):
            raise ExclusionError(f"{where}: not a table")
        unknown = set(item) - ENTRY_KEYS
        missing = ENTRY_KEYS - set(item)
        if unknown or missing:
            raise ExclusionError(f"{where}: unknown key(s) {sorted(unknown)}, missing key(s) {sorted(missing)}")
        e = Exclusion(**{k: _need_str(item, k, where) for k in sorted(ENTRY_KEYS)})
        _check_id(e.id, where)
        if e.id in seen:
            raise ExclusionError(f"{where}: duplicate id {e.id}")
        seen.add(e.id)
        ruled = RULED_EXCLUSIONS.get(e.row.split()[0] if e.row.split() else "")
        if ruled is None:
            raise ExclusionError(
                f"{where}: row {e.row!r} has no owner ruling allowing an exclusion (ruled: {sorted(RULED_EXCLUSIONS)})"
            )
        ruling_ref, func = ruled
        if not e.id.startswith(func + "["):
            raise ExclusionError(f"{where}: id {e.id} is outside the ruled scope of {e.row.split()[0]} ({func}[...])")
        if (
            "S01-ratified.md" not in e.ruling
            or "§8.5" not in e.ruling
            or "SRQ-1" not in e.ruling
            or not _cites_extensions(e.ruling)
        ):
            raise ExclusionError(f"{where}: 'ruling' must cite {ruling_ref}")
        if "S01-SEC-79" not in e.compensating_control or "64 KiB" not in e.compensating_control:
            raise ExclusionError(f"{where}: 'compensating_control' must name S01-SEC-79 and the 64 KiB limit")
        _check_expires_text(e.expires, where)
        if e.blocked_reason.startswith("BLOCKED"):
            raise ExclusionError(f"{where}: 'blocked_reason' is the reason only, without the 'BLOCKED: ' prefix")
        entries.append(e)
    return ExclusionSet(path=path, sha256=hashlib.sha256(raw).hexdigest(), entries=tuple(entries))


def _cites_extensions(ruling: str) -> bool:
    """Every extension, each with its own record."""
    return all(record in ruling and re.search(rf"\b{ruled}\b", ruling) for record, ruled in EXTENSIONS)


def _check_id(nodeid: str, where: str) -> None:
    if any(ch in nodeid for ch in "*?") or any(ch.isspace() for ch in nodeid):
        raise ExclusionError(f"{where}: id {nodeid!r} contains a wildcard or whitespace; exact node IDs only")
    if not ID_RE.match(nodeid):
        raise ExclusionError(
            f"{where}: id {nodeid!r} is not an exact test node ID (<tests/...py>::<test_function>[<param>]); "
            "module, function or class prefixes are refused"
        )


def _check_expires_text(text: str, where: str) -> None:
    low = text.lower()
    if "g5" not in low or "non-local deployment" not in low:
        raise ExclusionError(f"{where}: expiry must read 'first non-local deployment or G5, whichever comes first'")


def _host(url: str) -> str | None:
    try:
        return urlsplit(url.strip()).hostname
    except ValueError:
        return "<unparseable>"


def _dsn_host(dsn: str) -> str | None:
    dsn = dsn.strip()
    if "://" in dsn:
        try:
            parts = urlsplit(dsn)
        except ValueError:
            return "<unparseable>"
        if parts.hostname:
            return parts.hostname
        m = re.search(r"(?:^|[?&])host=([^&]*)", parts.query)
        return m.group(1) if m else None
    m = re.search(r"(?:^|\s)host\s*=\s*(\S+)", dsn)
    return m.group(1).strip("'") if m else None


def _stage_problem(shown: str, kind: str, number: int) -> str | None:
    if kind == "g":
        return f"{shown} exists: G5 reached (expiry)" if number >= EXPIRES_AT_G else None
    if number >= EXPIRES_AT_STAGE:
        return f"{shown} exists: the exclusion is for S01 to S04 only (D-67) (expiry)"
    return None


def _gate_record_problem(path: Path, repo_root: Path) -> str | None:
    """Rule 5: why this entry of docs/evidence ends the exclusion, or None if it does not. Only its own name is judged."""
    shown = ascii(path.relative_to(repo_root).as_posix())[1:-1]
    if not path.name.isascii():
        return f"{shown} is not plain ASCII: a letter that only looks like another could hide a gate record (expiry)"
    if path.is_symlink():
        return f"{shown} is a symbolic link: what is behind it is not checked (expiry)"
    unreadable = f"{shown} looks like a gate record but its stage cannot be read: refused (expiry)"
    text = path.name.lower()
    if m := GATE_RECORD_RE.match(text):
        return _stage_problem(shown, m["kind"], int(m["number"]))
    if m := GATE_LOG_RE.fullmatch(text):
        for word in re.findall(r"(?<=[-_])[sg][a-z]*\d[a-z0-9]*", m["words"]):
            if not re.fullmatch(r"[sg]\d+", word):
                return unreadable
            if why := _stage_problem(shown, word[0], int(word[1:])):
                return why
        return None
    return unreadable if GATE_LOOKALIKE_RE.search(text) else None


def _raise(error: OSError) -> None:
    raise ExclusionError(f"docs/evidence cannot be read completely: {error.strerror}")


def context_problems(env: dict[str, str], repo_root: Path) -> list[str]:
    """Rules 4 and 5: why this run is not a local run of S01 to S04 (empty list = the exclusions may apply)."""
    problems: list[str] = []
    profile = env.get("REVENUEOS_ENV")
    if profile not in LOCAL_PROFILES:
        problems.append(
            f"REVENUEOS_ENV={profile!r}: exclusions apply only when it is exactly 'local' or 'test' "
            "(unset = production, D-12): non-local profile"
        )
    for var in URL_VARS:
        val = (env.get(var) or "").strip()
        if val and _host(val) not in LOOPBACK_HOSTS:
            problems.append(f"{var} does not point at a loopback host: non-local deployment target")
    for var, val in sorted(env.items()):
        if var.endswith("DATABASE_URL") and val.strip():
            host = _dsn_host(val)
            if host is not None and not host.startswith("/") and host not in LOOPBACK_HOSTS:
                problems.append(f"{var} does not point at a loopback host or Unix socket: non-local deployment target")
    if (env.get(DEPLOYMENT_MARKER_ENV) or "").strip():
        problems.append(f"{DEPLOYMENT_MARKER_ENV} is set: non-local deployment marker (expiry)")
    evidence = repo_root / "docs" / "evidence"
    if evidence.is_dir():
        entries = sorted(Path(d) / n for d, dirs, files in os.walk(evidence, onerror=_raise) for n in dirs + files)
        problems += [why for p in entries if (why := _gate_record_problem(p, repo_root))]
    infra = repo_root / "infra"
    if infra.is_dir():
        for p in sorted(infra.iterdir()):
            if p.is_dir() and p.name != "local":
                problems.append(f"infra/{p.name}/ exists: non-local deployment configuration (expiry)")
    return problems


def load_for_gate(repo_root: Path, env: dict[str, str] | None = None) -> ExclusionSet | None:
    """Gate mode: the validated exclusion set, ``None`` if the file is absent. Raises ``ExclusionError``
    (the conftest turns it into a usage error, exit 4) if the file is invalid or expired, or if the run is
    not local."""
    path = repo_root / EXCLUSIONS_RELPATH
    if not path.is_file():
        return None
    excl = parse_exclusions(path)
    problems = context_problems(dict(os.environ if env is None else env), repo_root)
    if problems:
        raise ExclusionError(
            f"{EXCLUSIONS_RELPATH} is INVALID for this run (SRQ-1 exclusions fail closed): " + "; ".join(problems)
        )
    for e in excl.entries:
        if not (repo_root / e.module).is_file():
            raise ExclusionError(f"{EXCLUSIONS_RELPATH}: entry {e.id} names a module that does not exist")
    return excl


def check_collection(excl: ExclusionSet, collected: dict[str, str]) -> tuple[dict[str, Exclusion], list[Exclusion]]:
    """Rule 6. ``collected`` maps every collected item's repo-relative id to its pytest node id (before
    deselection). Returns (pytest nodeid -> active entry, inactive entries). Raises ``ExclusionError``
    if an entry's module is in the run but the exact id is not collected."""
    modules = {rid.split("::", 1)[0] for rid in collected}
    active: dict[str, Exclusion] = {}
    inactive: list[Exclusion] = []
    for e in excl.entries:
        if e.module not in modules:
            inactive.append(e)
            continue
        if e.id not in collected:
            near = sorted(rid for rid in collected if rid.startswith(e.id.split("[", 1)[0]))
            raise ExclusionError(
                f"{EXCLUSIONS_RELPATH}: entry {e.id} matches no collected test (exact match required; "
                f"collected near it: {near or 'none'})"
            )
        active[collected[e.id]] = e
    return active, inactive
