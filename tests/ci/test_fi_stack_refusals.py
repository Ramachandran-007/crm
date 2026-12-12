"""Self-tests for ``tests/fixtures/fi_stack.sh`` refusals (S01-ratified §8.5 failure injection on a
THROWAWAY PostgreSQL; Q-100 (SRQ-3) probe chain only there).

The script must refuse (exit 2) BEFORE it calls Docker when it would touch the shared stacks: the
``revenueos-local`` / ``revenueos-gate`` projects (or any project not matching
``^revenueos-fi(-[a-z0-9]+)*$``), the dev/gate PostgreSQL ports (55432, 55433, and the port keys in
``infra/local/.env``), the dev/gate API ports (8000, 8001, 58000), equal ports, a profile other than
local/test, or CI without the explicit opt-in. A fake ``docker`` first on PATH records every call; a
refusal must leave that record empty. Positive controls: a valid throwaway configuration DOES reach
Docker (the fake then fails ``docker info``, so nothing is created).

No real Docker command runs here; the fake records and exits 1.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tests" / "fixtures" / "fi_stack.sh"
OK = ["--project", "revenueos-fi-ci", "--pg-port", "55491", "--api-port", "58191", "--faulty-port", "58192"]


def _local_env_ports() -> list[str]:
    f = ROOT / "infra" / "local" / ".env"
    if not f.is_file():
        return []
    ports = []
    for line in f.read_text().splitlines():  # only the two port keys are read
        m = re.fullmatch(r"(POSTGRES_HOST_PORT|REVENUEOS_GATE_PG_PORT)=(\d+)", line.strip())
        if m:
            ports.append(m.group(2))
    return ports


def _run(tmp_path: Path, args: list[str], env_extra: dict[str, str] | None = None) -> tuple[int, str, list[str]]:
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    record = tmp_path / "docker_calls"
    fake = bindir / "docker"
    fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{record}"\nexit 1\n')
    fake.chmod(0o755)
    env = {"PATH": f"{bindir}:/usr/bin:/bin", "HOME": str(tmp_path), "LANG": "C.UTF-8", "REVENUEOS_ENV": "test"}
    env.update(env_extra or {})
    p = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60, cwd=tmp_path)
    calls = record.read_text().splitlines() if record.exists() else []
    return p.returncode, p.stderr, calls


def _opts(**over: str) -> list[str]:
    d = dict(zip(OK[0::2], OK[1::2], strict=True))
    d.update({f"--{k.replace('_', '-')}": v for k, v in over.items()})
    return [x for kv in d.items() for x in kv]


REFUSALS = [
    ("project-local", _opts(project="revenueos-local"), {}, "shared stack"),
    ("project-gate", _opts(project="revenueos-gate"), {}, "shared stack"),
    ("project-other", _opts(project="revenueos-other"), {}, "project must match"),
    ("project-suffix-glued", _opts(project="revenueos-fix"), {}, "project must match"),
    ("project-underscore", _opts(project="revenueos-fi_x"), {}, "project must match"),
    ("project-trailing-dash", _opts(project="revenueos-fi-"), {}, "project must match"),
    ("project-uppercase", _opts(project="revenueos-fi-CI"), {}, "project must match"),
    ("project-env-local", OK[2:], {"REVENUEOS_FI_PROJECT": "revenueos-local"}, "shared stack"),
    ("pg-port-dev", _opts(pg_port="55432"), {}, "refusing port 55432"),
    ("pg-port-gate", _opts(pg_port="55433"), {}, "refusing port 55433"),
    ("api-port-8000", _opts(api_port="8000"), {}, "refusing port 8000"),
    ("api-port-8001", _opts(api_port="8001"), {}, "refusing port 8001"),
    ("faulty-port-58000", _opts(faulty_port="58000"), {}, "refusing port 58000"),
    ("faulty-port-dev-pg", _opts(faulty_port="55432"), {}, "refusing port 55432"),
    ("ports-equal", _opts(api_port="55491"), {}, "ports must differ"),
    ("port-privileged", _opts(pg_port="80"), {}, "ports must be numeric"),
    ("port-not-numeric", _opts(pg_port="5543x"), {}, "ports must be numeric"),
    ("profile-production", OK, {"REVENUEOS_ENV": "production"}, "REVENUEOS_ENV must be local or test"),
    ("profile-staging", OK, {"REVENUEOS_ENV": "staging"}, "REVENUEOS_ENV must be local or test"),
    ("ci-without-opt-in", OK, {"CI": "true"}, "refusing in CI"),
    ("unknown-option", [*OK, "--volume", "x"], {}, "unknown option"),
] + [(f"infra-env-port-{p}", _opts(pg_port=p), {}, f"refusing port {p}") for p in _local_env_ports()]

COMMANDS = ["up", "down", "pg-stop", "pg-start", "restart", "status"]


@pytest.mark.parametrize("cmd", COMMANDS)
@pytest.mark.parametrize("case,args,env,expect", REFUSALS, ids=[r[0] for r in REFUSALS])
def test_fi_stack_refuses_before_docker(tmp_path, case, args, env, expect, cmd) -> None:
    rc, err, calls = _run(tmp_path, [*args, cmd], env)
    assert rc == 2, f"{case}/{cmd}: expected exit 2, got {rc} ({err[-300:]!r})"
    assert expect in err, f"{case}/{cmd}: expected {expect!r} in stderr, got {err[-300:]!r}"
    assert calls == [], f"{case}/{cmd}: docker was called before the refusal: {calls}"


def test_fi_stack_unknown_command_refused(tmp_path) -> None:
    rc, err, calls = _run(tmp_path, [*OK, "wipe"])
    assert rc == 2 and "usage" in err and calls == []


@pytest.mark.parametrize("env", [{}, {"CI": "true", "REVENUEOS_FI_ALLOW_CI": "1"}, {"REVENUEOS_ENV": "local"}],
                         ids=["plain", "ci-opt-in", "profile-local"])
def test_fi_stack_valid_config_reaches_docker(tmp_path, env) -> None:
    """Positive control (non-vacuity): a valid throwaway configuration passes every refusal and calls
    Docker (the fake fails ``docker info``, so the script stops with 'docker daemon not reachable')."""
    rc, err, calls = _run(tmp_path, [*OK, "up"], env)
    assert rc == 2 and "docker daemon not reachable" in err, err[-300:]
    assert calls == ["info"], calls


def test_fi_stack_never_uses_down_v_or_wildcard_volume_removal() -> None:
    """Static guard: teardown never runs ``compose down -v`` (the base file declares the DEVELOPER volumes
    revenueos_local_pgdata / revenueos_local_temporal) and removes only the exact project volume."""
    text = SCRIPT.read_text()
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert not re.search(r"down[^\n]*\s(-v|--volumes)\b", code), "compose down -v found"
    assert "volume prune" not in code and "system prune" not in code
    rms = re.findall(r"docker volume rm[^\n]*", code)
    assert rms and all('"$VOLUME"' in r for r in rms), rms
    assert 'VOLUME="${PROJECT}_pgdata"' in code
