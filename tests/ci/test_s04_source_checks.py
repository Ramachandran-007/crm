"""Self-tests of the S04 source checks: each rule must be able to fail (S04 design sections 4.1, 4.2 and 18; D-62).

Written with the checks (S04-A1, A10); QA-owned since A11. Everything runs on small trees in temporary folders. The checks of the repository itself are ``make scan-source``. No container is started.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

pytestmark = [pytest.mark.ci_check, pytest.mark.security]

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def _tree(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def _check(name: str, root: Path, *args: str) -> tuple[int, str]:
    r = subprocess.run([sys.executable, "-I", str(HERE / f"check_{name}.py"), "--root", str(root), *args],
                       capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


# ---- who may import whom -------------------------------------------------------------------------------------------
USAGE, POLICY, AGENTS = (f"packages/{n}/src/revenueos_{n}/x.py" for n in ("usage", "policy", "agents"))
AGENTS_TEST, WORKERS, API = "packages/agents/tests/x.py", "apps/workers/src/revenueos_workers/x.py", "apps/api/src/revenueos_api/x.py"
ORCH, CONTRACTS = "packages/orchestrator/src/revenueos_orchestrator/x.py", "packages/contracts/src/revenueos_contracts/x.py"
WORKFLOW = {"packages/orchestrator/src/revenueos_orchestrator/w.py": "from temporalio import workflow\n@workflow.defn\nclass W: ...\n"}
ALLOWED = [
    (USAGE, "import revenueos_contracts, revenueos_persistence, sqlalchemy"), (USAGE, "from revenueos_usage import y"),
    (POLICY, "from . import y"), (AGENTS, "from temporalio import activity"), (AGENTS, "from temporalio.exceptions import ApplicationError"),
    (AGENTS_TEST, "from temporalio.testing import ActivityEnvironment"), (AGENTS_TEST, "import revenueos_agents.port"),
    (WORKERS, "from revenueos_agents import CallModel"), (WORKERS, "import revenueos_policy"),
    (ORCH, "import revenueos_usage, revenueos_policy"), (API, "import revenueos_usage"),
]
REFUSED = [
    *((path, line) for path in (USAGE, POLICY, CONTRACTS) for line in
      ("import temporalio", "from temporalio import activity", "from temporalio.exceptions import ApplicationError",
       "import revenueos_orchestrator", "import revenueos_agents")),
    (USAGE, "import revenueos_policy"), (USAGE, "def f():\n    from revenueos_policy.gateway import run_tool"),
    (USAGE, "import importlib\nimportlib.import_module('revenueos_policy')"), (USAGE.replace("/src/revenueos_usage", "/tests"), "import revenueos_policy"),
    (POLICY, "import revenueos_usage"), (POLICY, "from revenueos_usage import settle"),
    *((AGENTS, line) for line in
      ("import temporalio", "from temporalio import *", "from temporalio import client", "from temporalio import workflow",
       "from temporalio.worker import Worker", "from temporalio.client import Client", "from temporalio.testing import ActivityEnvironment",
       "import revenueos_orchestrator", "import revenueos_usage", "import revenueos_policy")),
    (AGENTS_TEST, "from temporalio.client import Client"),
    (ORCH, "import revenueos_agents"), (API, "import revenueos_agents"), (API, "import revenueos_policy"), (WORKERS, "import revenueos_usage"),
]


@pytest.mark.parametrize("path,line", ALLOWED)
@pytest.mark.S04_SEC_03
def test_imports_where_a_package_belongs_pass(tmp_path: Path, path: str, line: str) -> None:
    _tree(tmp_path, WORKFLOW | {path: line + "\n"})
    code, out = _check("imports", tmp_path)
    assert code == 0 and "2 file(s)" in out, out


@pytest.mark.parametrize("path,line", REFUSED)
@pytest.mark.S04_SEC_03
def test_imports_out_of_place_fail(tmp_path: Path, path: str, line: str) -> None:
    _tree(tmp_path, WORKFLOW | {path: line + "\n"})
    code, out = _check("imports", tmp_path)
    assert code == 1 and f"FINDING {path}:" in out and "may be imported only in" in out, out


@pytest.mark.S04_SEC_03
def test_the_members_that_may_import_a_package_are_those_that_declare_it() -> None:
    text = (HERE / "check_imports.py").read_text(encoding="utf-8")
    rules = dict(re.findall(r'(?m)^    "revenueos_(usage|policy|agents)": \((.+)\),$', text))
    declared: dict[str, set[str]] = {name: set() for name in rules}
    for path in [*REPO.glob("apps/*/pyproject.toml"), *REPO.glob("packages/*/pyproject.toml")]:
        for requirement in tomllib.loads(path.read_text(encoding="utf-8"))["project"]["dependencies"]:
            if (m := re.match(r"revenueos-(\w+)==", requirement)) and m[1] in declared:
                declared[m[1]].add(path.parent.relative_to(REPO).as_posix())
    assert {name: set(re.findall(r'"([^"]+)"', members)) for name, members in rules.items()} == declared and len(rules) == 3


# ---- no library of an AI provider ----------------------------------------------------------------------------------
LOCK = '[[package]]\nname = "{}"\nversion = "1"\n'
CLEAN = {"uv.lock": LOCK.format("sqlalchemy"), "apps/api/src/a/x.py": "import sqlalchemy\n"}


@pytest.mark.parametrize(
    "path,text",
    [("packages/agents/src/a/x.py", "from . import agents\nfrom .openai import x\nimport revenueos_agents, agents_testkit"),
     ("packages/orchestrator/src/a/x.py", "from temporalio.contrib.pydantic import pydantic_data_converter"),
     ("packages/agents/pyproject.toml", '[project]\nname = "openai"\ndescription = "openai"\ndependencies = ["togetherness==1"]'),
     ("tests/requirements-test.txt", "# openai==1\npytest==9.2.0"), (".venv/lib/openai/x.py", "import openai")],
)
@pytest.mark.S04_SEC_01
def test_model_sdk_what_is_no_library_of_a_provider_passes(tmp_path: Path, path: str, text: str) -> None:
    _tree(tmp_path, CLEAN | {path: text + "\n"})
    code, out = _check("model_sdk", tmp_path)
    assert code == 0 and "1 locked package(s)" in out and "0 finding(s)" in out, out


@pytest.mark.parametrize("name", ["openai", "openai-agents", "anthropic", "google-genai", "mistralai", "langchain_openai", "LiteLLM", "llama.index"])
@pytest.mark.S04_SEC_01
def test_model_sdk_in_the_lock_file_fails(tmp_path: Path, name: str) -> None:
    _tree(tmp_path, CLEAN | {"uv.lock": CLEAN["uv.lock"] + LOCK.format(name)})
    code, out = _check("model_sdk", tmp_path)
    assert code == 1 and f"FINDING uv.lock:5: {name}: library of an AI provider in the lock file" in out, out


@pytest.mark.parametrize(
    "path,text",
    [("packages/agents/pyproject.toml", '[project]\nname = "a"\ndependencies = [\n "openai==1"]'),
     ("apps/api/pyproject.toml", '[project]\nname = "a"\n[project.optional-dependencies]\nx = ["anthropic[bedrock]>=1"]'),
     ("pyproject.toml", '[dependency-groups]\n\n\ndev = ["ruff", "tiktoken"]'), ("pyproject.toml", '[build-system]\n\n\nrequires = ["ollama"]'),
     ("pyproject.toml", '[tool.uv]\n\n\nconstraint-dependencies = ["groq<2"]'),
     ("tests/requirements-test.txt", "pytest\n\n\ncohere==5")],
)
@pytest.mark.S04_SEC_01
def test_model_sdk_as_a_requirement_fails(tmp_path: Path, path: str, text: str) -> None:
    _tree(tmp_path, CLEAN | {path: text + "\n"})
    code, out = _check("model_sdk", tmp_path)
    assert code == 1 and f"FINDING {path}:4: " in out, out


@pytest.mark.parametrize("path", ["packages/agents/src/a/x.py", "packages/agents/tests/x.py", "infra/local/x.py"])
@pytest.mark.parametrize(
    "line",
    ["import openai", "import os, anthropic", "from anthropic import Anthropic", "from agents import Agent", "from google import genai",
     "import google.generativeai as g", "from langchain_openai import ChatOpenAI", "def f():\n    import litellm",
     "import importlib\nimportlib.import_module('openai')", "__import__('ollama')", "from temporalio.contrib import openai_agents",
     "import temporalio.contrib.openai_agents"],
)
@pytest.mark.S04_SEC_01
def test_model_sdk_as_an_import_fails(tmp_path: Path, path: str, line: str) -> None:
    _tree(tmp_path, CLEAN | {path: line + "\n"})
    code, out = _check("model_sdk", tmp_path)
    assert code == 1 and f"FINDING {path}:" in out, out


@pytest.mark.parametrize(
    "files", [{"uv.lock": ""}, {"apps/api/src/a/x.py": "x = ("}, {"uv.lock": "["}, {"pyproject.toml": "["}, None],
    ids=["no-package", "bad-python", "bad-lock", "bad-pyproject", "no-files"],
)
@pytest.mark.S04_SEC_01
def test_model_sdk_nothing_to_look_at_is_no_pass(tmp_path: Path, files: dict[str, str] | None) -> None:
    _tree(tmp_path, {} if files is None else CLEAN | files)
    assert _check("model_sdk", tmp_path)[0] == 2


# ---- the three spend caps (N4-32) ----------------------------------------------------------------------------------
CAPS = "packages/contracts/src/revenueos_contracts/spend_caps.py"
CAPS_TEXT = (REPO / CAPS).read_text(encoding="utf-8")
SRC = ("apps/api/src/a/x.py", "packages/usage/src/a/x.py")


def _caps(root: Path, files: dict[str, str]) -> tuple[int, str]:
    _tree(root, {CAPS: CAPS_TEXT} | files)
    return _check("spend_caps", root)


@pytest.mark.S04_SPEND_07
def test_caps_the_real_module_and_honest_use_pass(tmp_path: Path) -> None:
    init = "packages/contracts/src/revenueos_contracts/__init__.py"
    code, out = _caps(tmp_path, {
        init: (REPO / init).read_text(encoding="utf-8"),
        SRC[0]: '"""SPEND_CAP in words."""\nCODE = "spend_cap_reached"\nclass Reason:\n    SPEND_CAP_REACHED = CODE\nPATH = "/v1/goals/{goal_id}/commands"\nWHAT = "/v1/capabilities"\n'
                "f(**kw)\nf(SPEND_CAP_REACHED=1, reason='forced_spend_cap_reached')\nspend_cap_reached = 2\n",
        SRC[1]: "from revenueos_contracts import SPEND_CAP_PER_GOAL_MINOR as SPEND_CAP_PER_GOAL_MINOR\ncap = min(SPEND_CAP_PER_GOAL_MINOR, 7)\n",
        "packages/usage/tests/x.py": "import a\na.SPEND_CAP_PER_GOAL_MINOR = 1\n"})
    assert code == 0 and "3 caps, 4 file(s), 0 finding(s)" in out, out


@pytest.mark.parametrize("old,new", [
    ("GOAL_MINOR: Final = 50_000", "GOAL_MINOR: Final = 50_001"), ("DAY_MINOR: Final = 200_000", "DAY_MINOR: Final = 2_000_000"),
    ("MONTH_MINOR: Final = 2_500_000", "MONTH_MINOR: Final = 2_499_999"), ("GOAL_MINOR: Final = 50_000", "GOAL_MINOR: Final = 50_000.0"),
    ("GOAL_MINOR: Final = 50_000", "GOAL_MINOR: Final = int(os.environ['X'])"), ("GOAL_MINOR: Final = 50_000", "GOAL_MINOR: Final = 50_000 * 2"),
    ("SPEND_CAP_PER_GOAL_MINOR: Final = 50_000", "SPEND_CAP_PER_GOAL_MINOR: int"), ("GOAL_MINOR: Final = 50_000", "GOAL: Final = 50_000"),
    ("SPEND_CAP_PER_GOAL_MINOR: Final = 50_000", "if True:\n    SPEND_CAP_PER_GOAL_MINOR: Final = 50_000"),
    ("GOAL_MINOR: Final = 50_000", "GOAL_MINOR: Final = 50_000; SPEND_CAP_PER_GOAL_MINOR = 9"),
])
@pytest.mark.S04_SPEND_07
def test_caps_another_value_fails(tmp_path: Path, old: str, new: str) -> None:
    assert CAPS_TEXT.count(old) == 1, "the module has changed: update this case"
    code, out = _caps(tmp_path, {CAPS: CAPS_TEXT.replace(old, new)})
    assert code == 1 and f"FINDING {CAPS}:" in out, out


@pytest.mark.parametrize("line", [
    "SPEND_CAP_PER_GOAL_MINOR += 1", "def f():\n    global SPEND_CAP_PER_GOAL_MINOR\n    SPEND_CAP_PER_GOAL_MINOR = 9",
    "SPEND_CAP_GLOBAL_MONTH_MINOR = 9", "del SPEND_CAP_GLOBAL_MONTH_MINOR", "globals()['SPEND_CAP_PER_GOAL_MINOR'] = 9",
    "spend_cap_per_goal_minor = 9",
])
@pytest.mark.S04_SPEND_07
def test_caps_set_a_second_time_in_their_module_fails(tmp_path: Path, line: str) -> None:
    code, out = _caps(tmp_path, {CAPS: f"{CAPS_TEXT}\n{line}\n"})
    assert code == 1 and f"FINDING {CAPS}:" in out, out


@pytest.mark.parametrize("path", SRC)
@pytest.mark.parametrize("line", [
    "import revenueos_contracts as c\nc.spend_caps.SPEND_CAP_PER_GOAL_MINOR = 9", "SPEND_CAP_PER_GOAL_MINOR = 60_000",
    "SPEND_CAP_PER_GOAL_MINOR: int = 60_000", "SPEND_CAP_OF_MY_OWN = 1", "from x import limit as SPEND_CAP_PER_GOAL_MINOR",
    "def f(SPEND_CAP_PER_GOAL_MINOR): ...", "setattr(caps, 'SPEND_CAP_PER_GOAL_MINOR', 9)", "vars(caps).update({'SPEND_CAP_PER_GOAL_MINOR': 9})",
    "import os\nlimit = os.environ.get('REVENUEOS_SPEND_CAP_PER_GOAL')", "for SPEND_CAP_PER_GOAL_MINOR in (1, 2): ...",
    # SR-144: other capitals, a keyword argument, a text
    "class Settings(BaseSettings):\n    spend_cap_per_goal_minor: int = 50_000", "Spend_Cap_Of_Mine = 1",
    "spend_caps.__dict__.update(SPEND_CAP_PER_GOAL_MINOR=1)", "f(spend_cap_per_goal_minor=1)", "x = Field(alias='spend_cap_per_goal_minor')",
    "setattr(caps, 'spend_cap_x', 9)",
])
@pytest.mark.S04_SPEND_07
def test_caps_changed_elsewhere_fails(tmp_path: Path, path: str, line: str) -> None:
    code, out = _caps(tmp_path, {path: line + "\n"})
    assert code == 1 and f"FINDING {path}:" in out, out


@pytest.mark.parametrize("route", ["/v1/spend-caps", "/v1/tenants/{tenant_id}/budget", "/v1/caps/{name}", "/v1/spending"])
@pytest.mark.S04_SPEND_07
def test_caps_a_route_about_them_fails(tmp_path: Path, route: str) -> None:
    code, out = _caps(tmp_path, {SRC[0]: f'app.put("{route}")(f)\n'})
    assert code == 1 and f"FINDING {SRC[0]}:1: a path of the API" in out, out


@pytest.mark.S04_SPEND_07
def test_caps_nothing_to_look_at_is_no_pass(tmp_path: Path) -> None:
    assert _check("spend_caps", tmp_path)[0] == 2
    assert _caps(tmp_path, {SRC[0]: "x = ("})[0] == 2


@pytest.mark.S04_SEC_05
def test_no_tracing_library_is_installed_that_could_send_anything() -> None:
    """Q-13. FastAPI brings ``opentelemetry-api``: names without a function, unless an SDK is installed as well. None is, and no exporter."""
    names = {p["name"] for p in tomllib.loads((REPO / "uv.lock").read_text(encoding="utf-8"))["package"]}
    assert {n for n in names if "telemetry" in n or "tracing" in n or "otel" in n} == {"opentelemetry-api"}
    assert not names & {"ddtrace", "langsmith", "langfuse", "logfire", "sentry-sdk", "newrelic", "traceloop-sdk", "arize-phoenix", "jaeger-client"}


def test_the_checks_run_in_the_hosted_job() -> None:
    recipe = (REPO / "Makefile").read_text(encoding="utf-8").partition("\nscan-source:")[2].partition("\n\n")[0]
    for name in ("imports", "model_sdk", "spend_caps"):
        assert f"check_{name}.py\n" in recipe, name
    assert "run: make scan-source REQUIRE_BASE=1" in (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")


# ---- S04-SEC-14: the second pin of the release ------------------------------------------------------------------------
# Typed here, not read from the product: a new release needs a change in two places, and one of them is reviewed as a test.
RELEASE_SHA256 = "1468fe1d86fcbf178f372058d9b1c8d6c6e0f5f42bf02343a56a7dc463dd1e13"


@pytest.mark.S04_SEC_14
def test_the_release_file_is_the_reviewed_one() -> None:
    """S04_PLANNER_DESIGN.md section 7.1: the hash of the file is a constant in the code and a second one here."""
    package = REPO / "packages" / "policy" / "src" / "revenueos_policy"
    assert hashlib.sha256((package / "release.json").read_bytes()).hexdigest() == RELEASE_SHA256
    pinned = re.findall(r'^RELEASE_SHA256: Final = "([0-9a-f]{64})"$', (package / "release.py").read_text(encoding="utf-8"), re.M)
    assert pinned == [RELEASE_SHA256]
