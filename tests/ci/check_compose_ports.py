#!/usr/bin/env python3
"""What the compose files publish (S03-SEC-50, N3-30; SR-118).

Asks ``docker compose config`` (no daemon is needed) for both stacks, local and gate, with each profile, and checks:
  * every published port is bound to 127.0.0.1;
  * the port of the Temporal UI (8233) is published by profile ``workflow-ui`` of the local stack only, and there it is;
    every other Temporal server runs with ``--headless``;
  * each image is pinned by digest;
  * the gate stack's ports lie below those that Linux uses for outgoing connections (SR-131; the numbers: check_ports.py);
  * the gate stack mounts no named volume, so it never touches the data of the local stack.

It reads the values of ``infra/local/.env.example``, never ``.env``.
Exit codes: 0 clean; 1 findings; 2 docker compose missing or a file it refuses.
Usage: check_compose_ports.py [--root DIR]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
BASE = "infra/local/docker-compose.yml"
GATE = "infra/local/docker-compose.gate.yml"
ENV = "infra/local/.env.example"
UI_PORT = 8233
LOWEST_OUTGOING = 32768
PROFILES: tuple[str | None, ...] = (None, "workflow", "workflow-ui")


def config(root: Path, files: tuple[str, ...], profile: str | None) -> dict[str, Any]:
    command = ["docker", "compose", "--env-file", ENV, *(x for f in files for x in ("-f", f))]
    command += [*(("--profile", profile) if profile else ()), "config", "--format", "json"]
    # Only what docker needs: a variable of the caller's shell must not change the result.
    env = {k: v for k, v in os.environ.items() if k in {"PATH", "HOME"} or k.startswith("DOCKER_")}
    done = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True, check=True)
    result: dict[str, Any] = json.loads(done.stdout)
    return result


def check(where: str, doc: dict[str, Any], *, ui: bool, gate: bool) -> list[str]:
    findings = []
    ui_published = False
    for name, service in doc.get("services", {}).items():
        at = f"{where}: service {name}"
        for port in service.get("ports", []):
            if port.get("host_ip") != "127.0.0.1":
                findings.append(f"{at}: port {port['target']} is published beyond 127.0.0.1")
            if gate and int(port.get("published") or 0) >= LOWEST_OUTGOING:
                findings.append(f"{at}: port {port['published']} may be taken by an outgoing connection (SR-131)")
            if port["target"] == UI_PORT:
                ui_published = True
                if not ui:
                    findings.append(f"{at}: the Temporal UI port {UI_PORT} is published")
        command = service.get("command") or []
        if "start-dev" in command and "--headless" not in command and not ui:
            findings.append(f"{at}: the Temporal server runs with its UI")
        if service.get("network_mode") == "host":
            findings.append(f"{at}: network_mode host publishes every port")
        if not re.search(r"@sha256:[0-9a-f]{64}$", service.get("image", "")):
            findings.append(f"{at}: the image is not pinned by digest")
        if gate and any(v.get("type") == "volume" for v in service.get("volumes", [])):
            findings.append(f"{at}: the gate stack mounts a named volume")
    if ui and not ui_published:
        findings.append(f"{where}: the UI port {UI_PORT} is not published, so the profile is of no use")
    return findings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO)
    root = ap.parse_args(argv).root.resolve()
    findings: list[str] = []
    temporal = 0
    for stack, files in (("local", (BASE,)), ("gate", (BASE, GATE))):
        for profile in PROFILES:
            try:
                doc = config(root, files, profile)
            except (OSError, subprocess.CalledProcessError, ValueError) as exc:
                why = exc.stderr.strip().splitlines()[-1:] if isinstance(exc, subprocess.CalledProcessError) else [exc]
                print(f"compose-ports: docker compose config failed ({stack}, {profile}): {why}", file=sys.stderr)
                return 2
            ui = stack == "local" and profile == "workflow-ui"
            findings += check(f"{stack} stack, profile {profile or 'none'}", doc, ui=ui, gate=stack == "gate")
            temporal += sum("start-dev" in (s.get("command") or []) for s in doc.get("services", {}).values())
    for f in findings:
        print(f"FINDING {f}")
    print(f"compose-ports: 6 configurations, {temporal} with a Temporal server, {len(findings)} finding(s)")
    if temporal < 3:  # local workflow, local workflow-ui, gate workflow
        print("compose-ports: a Temporal server is missing; refusing to pass", file=sys.stderr)
        return 2
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
