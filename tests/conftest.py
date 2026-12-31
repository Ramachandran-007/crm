"""Root pytest configuration for the Revenue OS S01 acceptance suite.

Skip policy (never xfail-as-pass):
  * Tests marked ``needs_impl`` (acceptance, failure_injection, restart, HTTP
    security rows) need REVENUEOS_API_URL, REVENUEOS_INSPECTOR_DATABASE_URL,
    REVENUEOS_TOKEN_TENANT_A and REVENUEOS_TOKEN_TENANT_B. If any is unset they
    are SKIPPED with the reason "S01 implementation not available".
  * Tests marked ``needs_db`` (DB-level security rows, e.g. the A-07 gate) need
    REVENUEOS_INSPECTOR_DATABASE_URL and REVENUEOS_APP_DATABASE_URL; same skip rule.
  * ``@pytest.mark.requires_env("VAR", ...)`` adds per-test hooks (seed command,
    run command, signing key, tenant ids ...): unset -> skip with the names, or a
    FAILURE in gate mode (never a silent skip in a gate run).
  * ``@pytest.mark.blocked("reason")`` marks a row that cannot run in S01 by design
    (e.g. N5: no edge in S01). Dev mode: skipped with "BLOCKED: <reason>".
    Gate mode: FAILED with "BLOCKED: <reason>" (SR-06), never skipped, never PASS.

SR-06 (S01-ratified §8.4, S01-SEC-87): in gate mode (REVENUEOS_REQUIRE_IMPLEMENTATION=1)
nothing can be green by skipping or by printing BLOCKED:
  * a ``blocked`` marker, or a ``requires_env`` variable that is unset, FAILS the test
    before any fixture is set up (the summary shows ``failed``, not ``error``/``skipped``);
  * any skip in any phase (``pytest.skip``, a skip marker, a fixture that skips) is
    turned into a FAILURE; a gate run shows 0 skipped (TEST_PLAN §10.1);
  * a gate-mode ``require_env`` failure raised while a fixture is set up is reported as
    ``failed`` (not ``error``);
  * a passing test whose captured stdout/stderr contains ``BLOCKED`` is a FAILURE in gate
    mode and a SKIP in dev mode (never PASS). Partial checks call
    ``revenueos_testlib.report_blocked`` / ``require_env`` instead of printing.

SR-15 (closes the two SR-06 gaps the reviewer reproduced):
  * a skip raised while COLLECTING a module (module-level ``pytest.skip(..., allow_module_level=True)``,
    an unguarded ``pytest.importorskip``) is a collection FAILURE in gate mode
    (``pytest_make_collect_report``); a ``pytest_sessionfinish`` backstop makes any gate run whose
    summary counts a skip exit non-zero;
  * BLOCKED is a STRUCTURED signal: ``revenueos_testlib.report_blocked`` (the single BLOCKED helper;
    the ``blocked`` marker goes through it too) records the node id, so a test that signalled BLOCKED is
    never passed, even if it caught the exception or ran under ``-s``;
  * gate mode refuses ``-s`` / ``--capture=no`` (usage error, exit 4): nothing printed can escape the
    report. In dev mode a write-through tee still sees a printed BLOCKED under ``-s`` (-> skip).

Q-98 (SRQ-1) named exclusions (S01-ratified §8.5; ``tests/gate_exclusions.toml``, ``revenueos_gate.py``): in
gate mode the exact node IDs listed there are reported **EXCLUDED** (never passed) when, and only when,
they report BLOCKED with exactly their recorded reason. The summary prints the EXCLUDED count and list.
The file fails closed: an entry that matches no collected test, a wildcard or prefix, a row without an
owner ruling, a non-local profile or target, or an expiry marker makes the run a usage error (exit 4).

DSN variables are named by ROLE only (S01-ratified §8.2): REVENUEOS_APP_DATABASE_URL,
REVENUEOS_MIGRATION_DATABASE_URL, REVENUEOS_INSPECTOR_DATABASE_URL. The retired
REVENUEOS_TEST_DATABASE_URL / REVENUEOS_TEST_MIGRATION_DATABASE_URL are a usage
error (after the superuser guard has run), not aliases.
  * With REVENUEOS_REQUIRE_IMPLEMENTATION=1 (CI gate mode) a missing variable or
    a missing contracts package is a hard error instead of a skip, so a gate run
    can never be green by skipping.
  * Any use of ``pytest.mark.xfail`` in this suite is rejected at collection, and any xfail outcome
    at run time (imperative ``pytest.xfail()``, a marker added late) is reported as a FAILURE.

Superuser guard (S01-SEC-18, A-13, S01-ratified §5.1(4)), cannot be skipped:
  * At session start, before any connection, the user of every env var whose
    name ends in DATABASE_URL is parsed; a user in REVENUEOS_FORBIDDEN_DB_USERS
    (default revenueos_local_superuser,postgres) ends the run with exit code 3.
  * Every connection the suite opens is identity-checked
    (``revenueos_testlib.checked_connect``); a mismatch also exits with code 3.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from revenueos_testlib import (  # noqa: E402
    BLOCKED_PREFIX,
    BLOCKED_SIGNALS,
    INSPECTOR_DSN_ENV,
    RETIRED_DSN_ENVS,
    SUPERUSER_GUARD_EXIT_CODE,
    Api,
    blocked_message,
    ConnectionRoleError,
    Db,
    Env,
    database_url_env_users,
    exit_on_role_error,
    forbidden_db_users,
    missing_env,
    report_blocked,
    require_env,
    retired_dsn_envs_set,
)
from revenueos_tokens import renew_tokens  # noqa: E402


def _superuser_guard() -> None:
    """S01-SEC-18 step 1: runs on parsed DSNs only; no TCP connection is attempted."""
    import getpass

    forbidden = forbidden_db_users()
    fallback = os.environ.get("PGUSER") or getpass.getuser()
    offenders = sorted(
        name for name, user in database_url_env_users().items() if (user or fallback) in forbidden
    )
    if offenders:
        pytest.exit(
            "A-13 superuser guard: these env vars name a forbidden DB user "
            f"({', '.join(sorted(forbidden))}): {', '.join(offenders)}. The app and the tests must never "
            "connect as the local superuser (S01-ratified §5.1(4)).",
            returncode=SUPERUSER_GUARD_EXIT_CODE,
        )


ENV = Env.load()
SKIP_REASON = "S01 implementation not available"

MARKERS = {
    "needs_impl": "requires a running S01 API + PostgreSQL + synthetic tokens (skipped otherwise)",
    "acceptance": "black-box HTTP acceptance test with DB inspection",
    "security": "authentication / tenant isolation / input-trust negative test",
    "concurrency": "parallel-request race test",
    "failure_injection": "forced-failure transaction test (needs REVENUEOS_FAULTY_API_URL)",
    "restart": "restart-persistence test (needs REVENUEOS_RESTART_CMD)",
    "contract": "revenueos_contracts package unit/contract test",
    "needs_db": "requires migrated PostgreSQL + inspector and app-role DSNs (skipped otherwise)",
    "a07_gate": "A-07 GATE row (S01-SEC-01..08): blocks every tenant-data PR until it passes",
    "ci_check": "static repository check with a negative self-test (CI job)",
    "requires_env(*names)": "per-test hook variables; unset -> skip (gate mode: fail)",
    "blocked(reason)": "cannot run in S01 by design; dev: skipped BLOCKED; gate mode: FAILED BLOCKED (SR-06)",
    "q9": "Q-71 (Q-9) error-precedence adjacent-pair / N-property test (HTTP_ERRORS.md §2.5)",
    "number_rule": "contract-wide number rule over HTTP (S01-ratified §8.2)",
    "boot": "starts the API with REVENUEOS_API_RUN_CMD in a subprocess (integration)",
    **{f"S01_SEC_{n:02d}": f"S01_SECURITY_TEST_LIST row S01-SEC-{n:02d}" for n in range(1, 89)},
    **{f"S02_SEC_{n:02d}": f"S02_SECURITY_TEST_LIST row S02-SEC-{n:02d}" for n in range(1, 63)},
    **{f"S03_SEC_{n:02d}": f"S03_SECURITY_TEST_LIST row S03-SEC-{n:02d}" for n in range(1, 69)},
    **{f"S04_SEC_{n:02d}": f"S04_SECURITY_TEST_LIST row S04-SEC-{n:02d}" for n in range(1, 20)},
    **{f"S04_SPEND_{n:02d}": f"S04_SECURITY_TEST_LIST row S04-SPEND-{n:02d}" for n in range(1, 8)},
}


def pytest_configure(config: pytest.Config) -> None:
    for name, doc in MARKERS.items():
        config.addinivalue_line("markers", f"{name}: {doc}")
    _superuser_guard()
    retired = retired_dsn_envs_set()
    if retired:
        raise pytest.UsageError(
            f"retired DSN variable(s) set: {', '.join(retired)}. S01-ratified §8.2: DSN variables are named by "
            "role only (REVENUEOS_APP_DATABASE_URL, REVENUEOS_MIGRATION_DATABASE_URL, "
            f"REVENUEOS_INSPECTOR_DATABASE_URL); {', '.join(RETIRED_DSN_ENVS)} are retired, not aliases. Unset them."
        )
    missing = ENV.missing + tuple(k for k in ENV.missing_db if k not in ENV.missing)
    if ENV.require_implementation and missing:
        raise pytest.UsageError(
            "REVENUEOS_REQUIRE_IMPLEMENTATION=1 but required env vars are unset: " + ", ".join(missing)
        )
    if ENV.require_implementation and config.getoption("capture") == "no":
        # SR-15 (b): without capture a printed BLOCKED (or anything written straight to fd 1/2) is invisible
        # to the report. A gate run therefore never runs uncaptured.
        raise pytest.UsageError(
            "gate mode (SR-15): -s / --capture=no is refused; a gate run must capture output "
            "(use the default capture, or --capture=tee-sys to also see it live)"
        )
    if ENV.require_implementation:
        from revenueos_gate import ExclusionError, load_for_gate

        try:
            _GATE["excl"] = load_for_gate(Path(str(config.rootpath)))
        except ExclusionError as exc:
            raise pytest.UsageError(f"gate mode (SRQ-1): {exc}") from None


def _match_exclusions(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Q-98 (SRQ-1) rule 6: called BEFORE any -k/-m deselection. Every exclusion whose module is part of this run
    must match a collected test exactly, otherwise the run fails (exit 4)."""
    excl = _GATE["excl"]
    if not ENV.require_implementation or excl is None:
        return
    from revenueos_gate import ExclusionError, check_collection

    root = Path(str(config.rootpath)).resolve()
    collected: dict[str, str] = {}
    for item in items:
        try:
            rel = item.path.resolve().relative_to(root).as_posix()
        except ValueError:
            continue
        rest = item.nodeid.split("::", 1)[1] if "::" in item.nodeid else ""
        collected[f"{rel}::{rest}"] = item.nodeid
    try:
        _GATE["active"], _GATE["inactive"] = check_collection(excl, collected)
    except ExclusionError as exc:
        raise pytest.UsageError(f"gate mode (SRQ-1): {exc}") from None


GATE_FAIL_MARKERS = ("gate mode (REVENUEOS_REQUIRE_IMPLEMENTATION=1)", BLOCKED_PREFIX)
REPO_ROOT = Path(__file__).resolve().parents[1]

# Q-98 (SRQ-1) named exclusions (S01-ratified §8.5), gate mode only. Filled by pytest_configure /
# pytest_collection_modifyitems; read by the report hooks and the terminal summary.
_GATE: dict = {"excl": None, "active": {}, "inactive": [], "excluded": [], "skipped_collect": []}


def _blocked_reason(item: pytest.Item) -> str | None:
    marker = item.get_closest_marker("blocked")
    if marker is None:
        return None
    return marker.args[0] if marker.args else marker.kwargs.get("reason", "")


def _gate_refusal(item: pytest.Item) -> tuple[str, str | None] | None:
    """SR-06: (failure text, BLOCKED reason or None) if a gate-mode run must fail this item without
    running it, else None."""
    reason = _blocked_reason(item)
    if reason is not None:
        return blocked_message(reason), reason
    names = [n for m in item.iter_markers("requires_env") for n in m.args]
    missing = missing_env(names)
    if missing:
        return (
            f"{GATE_FAIL_MARKERS[0]}: S01 implementation not available: unset {', '.join(sorted(set(missing)))}",
            None,
        )
    return None


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None):
    """SR-06 (gate mode only): a ``blocked`` row, or a row whose ``requires_env`` variables are
    unset, is reported FAILED ("BLOCKED: <reason>") without setting up any fixture (no API
    instance, no DB connection). Setup is logged as passed and the call as failed, so the
    summary shows ``failed``, not ``error`` or ``skipped``. The setup stack is torn down
    exactly as the default protocol would (``teardown_exact(nextitem)``). A ``blocked`` row goes
    through the single BLOCKED helper (``report_blocked``), so the Q-98 (SRQ-1) exclusion logic applies to it
    exactly as to a run-time BLOCKED (SR-15)."""
    if not ENV.require_implementation:
        return None
    refusal = _gate_refusal(item)
    if refusal is None:
        return None
    text, reason = refusal
    from _pytest.outcomes import Exit
    from _pytest.runner import CallInfo

    ihook = item.ihook
    ihook.pytest_runtest_logstart(nodeid=item.nodeid, location=item.location)

    def _fail() -> None:
        if reason is not None:
            BLOCKED_SIGNALS[item.nodeid] = reason
            report_blocked(reason)
        pytest.fail(text, pytrace=False)

    for when, func in (
        ("setup", lambda: None),
        ("call", _fail),
        ("teardown", lambda: item.session._setupstate.teardown_exact(nextitem)),
    ):
        call = CallInfo.from_call(func, when=when, reraise=(Exit, KeyboardInterrupt))
        ihook.pytest_runtest_logreport(report=ihook.pytest_runtest_makereport(item=item, call=call))
    ihook.pytest_runtest_logfinish(nodeid=item.nodeid, location=item.location)
    return True


def _longrepr_text(rep) -> str:
    lr = rep.longrepr
    if isinstance(lr, tuple) and len(lr) == 3:  # skip: (path, lineno, message)
        return str(lr[2])
    return str(lr) if lr is not None else ""


class _Tee:
    """SR-15 (b): with ``-s`` (no capture) a print is invisible to the report; this write-through tee
    (sys level) keeps a copy so a passing test that printed BLOCKED is still caught (dev mode; gate mode
    refuses ``-s`` outright)."""

    def __init__(self, stream) -> None:
        self._stream = stream
        self.buf: list[str] = []

    def write(self, s: str) -> int:
        self.buf.append(s)
        return self._stream.write(s)

    def __getattr__(self, name: str):
        return getattr(self._stream, name)


_TEED_KEY = pytest.StashKey[str]()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item: pytest.Item):
    if item.config.getoption("capture") != "no":
        yield
        return
    out, err = _Tee(sys.stdout), _Tee(sys.stderr)
    sys.stdout, sys.stderr = out, err
    try:
        yield
    finally:
        sys.stdout, sys.stderr = out._stream, err._stream
        item.stash[_TEED_KEY] = "".join(out.buf) + "".join(err.buf)


def _excluded(rep, item: pytest.Item, entry, reason: str) -> None:
    """Q-98 (SRQ-1): report as EXCLUDED (outcome ``skipped`` for pytest's bookkeeping, so it never counts as
    passed; category ``excluded`` in the summary; never a gate-mode skip)."""
    rep.outcome = "skipped"
    rep.longrepr = (
        str(item.path),
        item.location[1] or 0,
        f"EXCLUDED ({entry.row.split()[0]}, {entry.ruling}): {blocked_message(reason)}",
    )
    rep.user_properties.append(("gate_excluded", entry.id))
    _GATE["excluded"].append(entry)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    """SR-07: the collection-time ban cannot see an imperative ``pytest.xfail()`` (or a marker added
    at run time). Any xfail outcome, in any phase, is turned into a FAILURE, so nothing in this
    suite can ever be reported as xfailed or xpassed.

    SR-06 / SR-15 (see the module docstring): BLOCKED is a structured signal (``report_blocked`` records
    it); a test that signalled BLOCKED is never passed, even if it caught the exception. Gate mode turns
    every skip into a failure, reports a gate-mode env failure during setup as ``failed``, and turns a
    passing test that printed BLOCKED into a failure (dev mode: a skip).

    Q-98 (SRQ-1): a named exclusion (``tests/gate_exclusions.toml``) that reported exactly its recorded BLOCKED
    reason is reported EXCLUDED; any other outcome of an excluded test is a FAILURE."""
    outcome = yield
    rep = outcome.get_result()
    if hasattr(rep, "wasxfail"):
        reason = rep.wasxfail
        del rep.wasxfail
        rep.outcome = "failed"
        rep.longrepr = f"xfail is forbidden in the S01 suite (never xfail-as-pass); xfail reason was: {reason!r}"
        return
    gate = ENV.require_implementation
    entry = _GATE["active"].get(item.nodeid) if gate else None
    signal = BLOCKED_SIGNALS.get(item.nodeid)
    if signal is not None and rep.when != "teardown" and not rep.skipped:
        if entry is not None and rep.when == "call" and signal == entry.blocked_reason and rep.failed:
            _excluded(rep, item, entry, signal)
            return
        if gate:
            if rep.passed:  # the test caught the BLOCKED exception: still BLOCKED
                rep.outcome = "failed"
                rep.longrepr = f"gate mode (SR-15): the test signalled {blocked_message(signal)} and must not pass"
            if rep.when == "setup":
                rep.when = "call"
        elif rep.passed:
            rep.outcome = "skipped"
            rep.longrepr = (str(item.path), item.location[1] or 0, f"{blocked_message(signal)} (signalled by a passing test)")
        if entry is not None and rep.when == "call" and rep.failed:
            rep.longrepr = (
                f"SRQ-1: excluded test {entry.id} reported {blocked_message(signal)!r}, not the recorded reason "
                f"{entry.blocked_reason!r}; only the exact recorded reason is EXCLUDED.\n{_longrepr_text(rep)}"
            )
        return
    if gate and rep.skipped:
        msg = _longrepr_text(rep)
        rep.outcome = "failed"
        rep.longrepr = f"gate mode (SR-06): a skip is a failure; skip reason was: {msg}"
        if rep.when == "setup":
            rep.when = "call"  # count as failed, not error: the test itself could not run
        return
    if gate and rep.when == "setup" and rep.failed and any(m in _longrepr_text(rep) for m in GATE_FAIL_MARKERS):
        rep.when = "call"
        return
    if rep.when == "call" and rep.passed:
        printed = "\n".join(content for name, content in rep.sections if "Captured std" in name)
        printed += "\n" + item.stash.get(_TEED_KEY, "")
        if "BLOCKED" in printed:
            line = next(ln for ln in printed.splitlines() if "BLOCKED" in ln)
            if gate:
                rep.outcome = "failed"
                rep.longrepr = f"gate mode (SR-06): the test passed but reported BLOCKED: {line.strip()}"
            else:
                rep.outcome = "skipped"
                rep.longrepr = (str(item.path), item.location[1] or 0, f"BLOCKED (reported by a passing test): {line.strip()}")
            return
    if entry is not None and rep.when == "call":
        if rep.passed:
            rep.outcome = "failed"
            rep.longrepr = (
                f"SRQ-1: {entry.id} is a named gate exclusion but did not report BLOCKED "
                f"({entry.blocked_reason!r}); the exclusion is stale and must be removed from "
                f"tests/gate_exclusions.toml. A named exclusion is never reported as passed."
            )
        elif rep.failed:
            rep.longrepr = f"SRQ-1: excluded test {entry.id} FAILED for a reason other than its recorded BLOCKED reason (not excluded).\n{_longrepr_text(rep)}"


def pytest_report_teststatus(report, config):
    if report.when == "call" and any(k == "gate_excluded" for k, _ in report.user_properties):
        return "excluded", "e", "EXCLUDED"
    return None


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    """SR-15 (a): a skip raised while COLLECTING a module (module-level ``pytest.skip(...,
    allow_module_level=True)``, an unguarded ``pytest.importorskip``) produces a collect report that the
    runtest hooks never see. In gate mode it is turned into a collection FAILURE (the run fails)."""
    outcome = yield
    rep = outcome.get_result()
    if ENV.require_implementation and rep.skipped:
        msg = _longrepr_text(rep)
        _GATE["skipped_collect"].append(collector.nodeid)
        rep.outcome = "failed"
        rep.longrepr = f"gate mode (SR-15): a skip raised while collecting {collector.nodeid or '<root>'} is a failure; skip reason was: {msg}"


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session, exitstatus) -> None:
    """SR-15 backstop: a gate run whose summary counts any ``skipped`` can never exit 0."""
    if not ENV.require_implementation:
        return
    tr = session.config.pluginmanager.get_plugin("terminalreporter")
    skipped = len(tr.stats.get("skipped", [])) if tr is not None else 0
    if (skipped or _GATE["skipped_collect"]) and session.exitstatus == 0:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter, exitstatus, config) -> None:
    """Q-98 (SRQ-1): every gate run prints the EXCLUDED count and list (with ruling, control and expiry)."""
    excl = _GATE["excl"]
    if not ENV.require_implementation or excl is None:
        return
    tr = terminalreporter
    tr.section("gate exclusions (Q-98 (SRQ-1), S01-ratified §8.5): EXCLUDED, never passed", sep="=")
    tr.write_line(f"file: {excl.path} sha256={excl.sha256}")
    tr.write_line(f"EXCLUDED: {len(_GATE['excluded'])}")
    for e in _GATE["excluded"]:
        tr.write_line(f"EXCLUDED {e.id}")
        tr.write_line(f"    row: {e.row}")
        tr.write_line(f"    ruling: {e.ruling}")
        tr.write_line(f"    compensating control: {e.compensating_control}")
        tr.write_line(f"    expires: {e.expires}")
    not_excluded = [e for nid, e in _GATE["active"].items() if e not in _GATE["excluded"]]
    for e in not_excluded:
        tr.write_line(f"NOT EXCLUDED (did not report its recorded BLOCKED reason; counted as its real outcome): {e.id}")
    for e in _GATE["inactive"]:
        tr.write_line(f"inactive (module not part of this run): {e.id}")


@pytest.hookimpl(tryfirst=True)  # before the -k/-m deselection, so Q-98 (SRQ-1) matching sees every collected item
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    _match_exclusions(config, items)
    offenders = [i.nodeid for i in items if i.get_closest_marker("xfail")]
    if offenders:
        raise pytest.UsageError("xfail is forbidden in the S01 suite (never xfail-as-pass): " + ", ".join(offenders))
    if ENV.missing:
        skip = pytest.mark.skip(reason=f"{SKIP_REASON}: unset {', '.join(ENV.missing)}")
        for item in items:
            if item.get_closest_marker("needs_impl"):
                item.add_marker(skip)
    if ENV.missing_db:
        skip_db = pytest.mark.skip(reason=f"{SKIP_REASON}: unset {', '.join(ENV.missing_db)}")
        for item in items:
            if item.get_closest_marker("needs_db") and not item.get_closest_marker("needs_impl"):
                item.add_marker(skip_db)
    if not ENV.require_implementation:
        # Skip at COLLECTION time, so no (session-scoped) fixture is set up for a test whose hook
        # variables are unset. In gate mode the autouse ``_requires_env`` fixture FAILS instead.
        for item in items:
            names = [n for m in item.iter_markers("requires_env") for n in m.args]
            missing = missing_env(names)
            if missing:
                item.add_marker(pytest.mark.skip(reason=f"{SKIP_REASON}: unset {', '.join(sorted(set(missing)))}"))
    if not ENV.require_implementation:
        # Dev mode: a blocked row is skipped (BLOCKED). Gate mode: ``pytest_runtest_protocol`` FAILS it.
        for item in items:
            reason = _blocked_reason(item)
            if reason is not None:
                item.add_marker(pytest.mark.skip(reason=f"BLOCKED: {reason}"))


@pytest.fixture(autouse=True)
def _requires_env(request: pytest.FixtureRequest) -> None:
    """``@pytest.mark.requires_env(...)``: skip with the names (dev mode). In gate mode the item is
    already FAILED by ``pytest_runtest_protocol`` before this fixture could run; kept as a backstop."""
    names: list[str] = []
    for marker in request.node.iter_markers("requires_env"):
        names.extend(marker.args)
    require_env(*names)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    """Before the fixtures of each test, never during a test."""
    renew_tokens()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def env() -> Env:
    return ENV


@pytest.fixture(scope="session")
def api_a(env: Env) -> Api:
    return Api(env.api_url, lambda: env.token_a)


@pytest.fixture(scope="session")
def api_b(env: Env) -> Api:
    return Api(env.api_url, lambda: env.token_b)


@pytest.fixture(scope="session")
def api_anon(env: Env) -> Api:
    return Api(env.api_url, None)


@pytest.fixture(scope="session")
def db(env: Env) -> Db:
    inspector = Db(env.database_url)
    try:
        for table in ("tenants", "goals", "goal_requests", "outbox_events"):
            assert inspector.table_exists(table), f"S01 table {table!r} not found via {INSPECTOR_DSN_ENV}"
        blind = inspector.rls_blind_tables()
    except ConnectionRoleError as exc:
        exit_on_role_error(exc)
    if blind:
        pytest.fail(
            f"{INSPECTOR_DSN_ENV} role is subject to row-level security on "
            f"{blind}; row-count evidence would be blind to other tenants' rows. Use the "
            "local-only read-only inspection role (BYPASSRLS, SELECT only) described in "
            "docs/evidence/S01_TEST_PLAN.md section 4.",
            pytrace=False,
        )
    return inspector


@pytest.fixture
def make_api(env: Env):
    """Build an Api with an arbitrary Authorization value (or none)."""

    def _make(token: str | None, base_url: str | None = None) -> Api:
        return Api(base_url or env.api_url, token)

    return _make


@pytest.fixture
def principals():
    """Synthetic principals minted at test time (S01_SECURITY_TEST_LIST §3.2); function-scoped so
    the env check below runs (skip, or fail in gate mode) before the key file is read."""
    from revenueos_e2e import MINT_ENV, TENANT_A_B_ENV, Principals

    require_env(*MINT_ENV, *TENANT_A_B_ENV)
    return Principals.load()
