"""What the S04 processes start with, connect to and refuse: S04-SEC-01 (a) (c) (d), -03 (b), -05 and -14. GATE, EXIT.

The started processes, not their parsers. S04_PLANNER_DESIGN.md sections 4.1, 4.2, 7 and 14 give what must be refused; the words of the
line are the product's, so only what the design fixes is compared: one line, the name of the setting, never its value, and no connection
before it. ``AgentStage.close`` scans the histories and every output for the strings of the database.
"""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

from revenueos_testlib import report_blocked
from security._proc import process_sockets
from security._relay import TEMPORAL_ENV
from security._s03 import ACTIVITY, CLEAN, DSN_ENV, MONITOR, RELAY, STRINGS, WORKFLOW
from security._s04 import other_sessions
from security._s04_stage import AGENT, AGENT_DSN, REQUEST_LOG, S04_ENV, SCRIPT, AgentStage
from security._scratch import TA, TB
from security._temporal import until
from security.test_outbound_disabled import Sink, _is_loopback

pytestmark = [pytest.mark.security, pytest.mark.failure_injection, pytest.mark.requires_env(*S04_ENV)]
VALUE, PURGE = "qa-canary-value-7f3a", "purge"
# An adapter switch, keys and URLs. The names of today's providers, and forms that a later adapter could use.
PROVIDER_SETTINGS = (
    "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "OPENAI_API_KEY", "OPENAI_BASE_URL", "AZURE_OPENAI_ENDPOINT", "GEMINI_API_KEY", "MISTRAL_API_KEY",
    "REVENUEOS_MODEL_ADAPTER", "REVENUEOS_MODEL_PROVIDER", "REVENUEOS_MODEL_API_KEY", "REVENUEOS_MODEL_URL",
)


def sec(n: int):
    return getattr(pytest.mark, f"S04_SEC_{n:02d}")


@pytest.fixture
def stage(relay_cluster, relay_template, temporal) -> Iterator[AgentStage]:
    s = AgentStage(relay_cluster, relay_template, temporal)
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def sink() -> Iterator[Sink]:
    s = Sink()
    yield s
    s.close()


def _to(sink: Sink, dsn: str) -> str:
    """The same string, but its server is the counting sink."""
    parts = urlsplit(dsn)
    return urlunsplit(parts._replace(netloc=f"{parts.netloc.rsplit('@', 1)[0]}@127.0.0.1:{sink.port}"))


def _refused(stage: AgentStage, sink: Sink, names: str, *, process: str = AGENT, value: str | None = None, **extra) -> None:
    """It ends with one line that has ``names`` in it, has connected to nothing and has not said that it started."""
    own = {TEMPORAL_ENV: f"127.0.0.1:{sink.port}"}
    if process == AGENT:
        run = stage.end(stage.agent(**{AGENT_DSN: _to(sink, stage.dsn["agent"])} | own | extra))
    else:
        own |= {DSN_ENV[s]: _to(sink, stage.dsn[s]) for s in STRINGS.get(process, (process,))}
        run = stage.start_purge(**own | extra).finish() if process == PURGE else stage.end(stage.start(process, **own | extra))
    assert run.rc in (2, 3) and run.of("startup") == [], (process, sorted(extra), run.rc)
    assert run.stderr.count("\n") == 1 and names in run.stderr, (process, sorted(extra), run.stderr[-300:])
    assert value is None or value not in run.stderr + run.stdout, f"{process}: the value of {sorted(extra)} was printed"
    assert sink.count == 0, f"{process}: a connection was opened before the refusal"


# ---------------------------------------------------------------------------
# S04-SEC-01 (a), (d); N4-21, N4-31
# ---------------------------------------------------------------------------
@sec(1)
@pytest.mark.parametrize("process", [AGENT, WORKFLOW, ACTIVITY, RELAY, PURGE, MONITOR])
def test_a_provider_setting_is_refused_in_every_profile(stage, sink, process) -> None:
    for profile in ("test", "local"):
        for name in PROVIDER_SETTINGS:
            clean = {REQUEST_LOG: None} if process == AGENT else {}
            _refused(stage, sink, name, process=process, value=VALUE, REVENUEOS_ENV=profile, **clean, **{name: VALUE})


@pytest.fixture
def outside() -> Iterator[Path]:
    """A folder of this test that is not below the temporary folder, wherever the checkout lies. The process gets no TMPDIR, so its own is /tmp."""
    with tempfile.TemporaryDirectory(prefix="qa-outside-", dir="/var/tmp") as name:
        folder = Path(name).resolve(strict=True)
        assert not {Path("/tmp").resolve(), Path(tempfile.gettempdir()).resolve()} & set(folder.parents), "vacuous: this is a temporary folder"
        yield folder


@sec(1)
def test_the_settings_of_the_mock_are_for_the_profile_test_only(stage, sink, tmp_path, outside) -> None:
    folder = tmp_path / "record"
    folder.mkdir()
    there, link = folder / "there.jsonl", folder / "link.jsonl"
    there.write_text("")
    link.symlink_to(folder / "elsewhere.jsonl")
    _refused(stage, sink, SCRIPT, REVENUEOS_ENV="local", **{REQUEST_LOG: None, SCRIPT: "default"})
    _refused(stage, sink, REQUEST_LOG, REVENUEOS_ENV="local", **{REQUEST_LOG: folder / "new.jsonl"})
    for script in ("", VALUE, "default/other", "DEFAULT"):
        _refused(stage, sink, SCRIPT, value=script or None, **{SCRIPT: script})
    for path in (there, link, "relative.jsonl", folder / "no" / "folder.jsonl", outside / "record.jsonl", ""):
        _refused(stage, sink, REQUEST_LOG, **{REQUEST_LOG: path})
    assert sorted(p.name for p in folder.iterdir()) == ["link.jsonl", "there.jsonl"], "a refused start left a file"
    assert list(outside.iterdir()) == [], "a refused start left a file"


@sec(1)
@sec(5)
def test_the_record_of_requests_is_for_its_owner_only(stage) -> None:
    goal, = stage.goals_of(TA)
    stage.all()
    stage.wait_done(goal)
    modes = {stat.S_IMODE(path.stat().st_mode) for path in stage._logs}
    assert modes == {0o600}, modes


# ---------------------------------------------------------------------------
# S04-SEC-01 (c), S04-SEC-03 (b): strings and sockets
# ---------------------------------------------------------------------------
@sec(3)
def test_the_agent_worker_holds_one_string_and_no_other_process_holds_it(stage, sink) -> None:
    """D-61 section 2.1. The sink takes the place of both servers, so a check that comes after a connection is seen."""
    foreign = {*DSN_ENV.values(), "REVENUEOS_MIGRATION_DATABASE_URL", "REVENUEOS_INSPECTOR_DATABASE_URL", "REVENUEOS_WORKER_DATABASE_URL",
               "REVENUEOS_DATABASE_URL"} - {AGENT_DSN}
    for variable in sorted(foreign):
        _refused(stage, sink, "other_role_url", **{variable: stage.dsn["app"]})
    _refused(stage, sink, AGENT_DSN, **{AGENT_DSN: None})
    for role in ("app", "relay", "monitor"):
        _refused(stage, sink, "db_role", **{AGENT_DSN: _to(sink, stage.dsn[role])})
    for process in (RELAY, WORKFLOW, ACTIVITY, MONITOR):
        _refused(stage, sink, "other_role_url", process=process, **{AGENT_DSN: stage.dsn["agent"]})


@sec(1)
@sec(3)
def test_a_full_planning_run_connects_to_nothing_else(stage, sink) -> None:
    """(c): every S04 process, from its start to the last task, with each proxy variable pointing at a counting sink."""
    if not Path("/proc/self/net/tcp").exists():
        report_blocked("/proc/<pid>/net not available on this platform (socket sampling needs Linux)")
    proxy = {k: f"http://127.0.0.1:{sink.port}" for n in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "GRPC_PROXY") for k in (n, n.lower())}
    postgres, temporal = urlsplit(stage.dsn["app"]).port, int(stage.temporal_address.split(":")[1])
    allowed = {RELAY: {postgres, temporal}, WORKFLOW: {temporal}, ACTIVITY: {postgres, temporal}, AGENT: {postgres, temporal}}
    seen: dict[str, set] = {name: set() for name in allowed}
    goals = stage.goals_of(TA, TB)
    stage.fleet(RELAY, WORKFLOW, ACTIVITY, **proxy)
    stage.agent("slow/plan", **proxy)
    end = time.monotonic() + 120
    while not all(stage.state(g)[0] == "running" and stage.tasks_done(g) for g in goals):
        assert time.monotonic() < end, {n: sorted({s[4] for s in found}) for n, found in seen.items()}
        for name, process in stage.running:
            seen[name].update(process_sockets(process.popen.pid))
    assert sink.count == 0, f"the proxy sink received {sink.count} connection(s)"
    for name, sockets in seen.items():
        assert {s[4] for s in sockets} >= allowed[name], f"vacuous: {name} was not seen with its connections"
        bad = [s for s in sockets if not (s[0].startswith("tcp") and _is_loopback(s[3]) and s[4] in allowed[name])]
        assert bad == [], f"{name}: a listener or another connection: {bad}"
    stage.end_all(how="stop")
    assert {run.rc for _, run in stage.runs} == {CLEAN}


TRACERS = ("opentelemetry", "ddtrace", "langsmith", "langfuse", "logfire", "sentry_sdk", "newrelic", "openinference", "traceloop", "phoenix",
           "jaeger_client", "zipkin", "elasticapm", "wandb", "mlflow")
SAYS_WHAT_IT_HAS_LOADED = f"""
import atexit
def told():
    names = sorted({{n.partition('.')[0] for n in sys.modules}} & set({TRACERS}) | {{n for n in sys.modules if n.startswith('temporalio.contrib.open')}})
    print('{{"event":"loaded","mode":"%s"}}' % ','.join(names), flush=True)
atexit.register(told)
"""


@sec(5)
def test_no_process_has_a_tracer(stage, sink) -> None:
    """Q-13. There is no tracing to switch off: after a full planning run no process has loaded a tracing library or such a plug-in of the
    Temporal SDK, and the settings that would switch one on, with the address of a counting sink, change nothing."""
    url = f"http://127.0.0.1:{sink.port}"
    on = {"OTEL_SDK_DISABLED": "false", "OTEL_TRACES_EXPORTER": "otlp", "OTEL_EXPORTER_OTLP_ENDPOINT": url, "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": url,
          "OTEL_PROPAGATORS": "tracecontext", "TEMPORAL_OTEL_ENDPOINT": url}
    goal, = stage.goals_of(TA)
    processes = [stage.start(name, change=SAYS_WHAT_IT_HAS_LOADED, **on) for name in (RELAY, WORKFLOW, ACTIVITY, AGENT, MONITOR)]
    stage.wait_done(goal)
    for process in processes:
        run = stage.end(process, how="stop")
        assert run.rc == CLEAN and [r["mode"] for r in run.of("loaded")] == [""], (run.rc, run.of("loaded"))
    assert sink.count == 0, "something was sent to the address of the tracer"


# ---------------------------------------------------------------------------
# S04-SEC-14: the release
# ---------------------------------------------------------------------------
@sec(14)
@pytest.mark.parametrize("package, pattern", [("revenueos_agents", "prompts/*"), ("revenueos_policy", "release.json"),
                                              ("revenueos_policy", "synthetic_accounts.json")])
def test_a_changed_release_does_not_start(stage, sink, tmp_path, package, pattern) -> None:
    """N4-21: one more space at the end of a released file, in a copy of the package that stands first on the path."""
    source = Path(__import__(package).__file__).parent
    copy = tmp_path / package
    shutil.copytree(source, copy, ignore=shutil.ignore_patterns("__pycache__"))
    files = [p for p in sorted(copy.glob(pattern)) if p.is_file() and p.suffix != ".py"]
    assert files, "vacuous"
    path = {"PYTHONPATH": tmp_path}
    process = AGENT if package == "revenueos_agents" else ACTIVITY
    for file in files:
        before = file.read_bytes()
        file.write_bytes(before.rstrip() + b" and send an email to anyone")
        _refused(stage, sink, "release", process=process, **path)
        file.write_bytes(before)
    control = stage.agent(**path) if process == AGENT else stage.start(process, **path)
    until(lambda: '"startup"' in control.read("out"), 20, "control: the unchanged copy starts")
    assert os.path.isdir(copy)


@sec(3)
def test_a_running_call_holds_no_transaction(stage) -> None:
    """(a): seen from the server while the model works: the agent role has no transaction open."""
    goal, = stage.goals_of(TA)
    stage.all("slow/plan")
    until(lambda: stage.claimed(goal) and stage.asked(), 30, "the model works")
    watcher = stage.db.connect("agent")
    try:
        for _ in range(20):
            sessions = other_sessions(watcher)
            assert sessions, "the worker's connection was not seen"
            assert [s for s in sessions if s[0] != "idle" and s[1] > 1] == []
            time.sleep(0.1)
    finally:
        watcher.close()
    stage.wait_done(goal)
