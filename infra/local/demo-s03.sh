#!/usr/bin/env bash
# Revenue OS - S03 one-command demo for the owner: a goal is worked on by itself, and a crash, an outage, a pause and a
# deadline do what they should. Same frame as demo-s02.sh, on a THROWAWAY stack of its own, because steps 2 and 3 are
# crash tests: those never run on the shared local, gate or fi stacks.
# Since S04 a goal does real steps (a plan and its tasks, from a mock model) in place of the three placeholders of S03.
# What this demo shows is the same. What is new in S04 is in demo-s04.sh.
#
#   make demo-s03                     # == infra/local/demo-s03.sh
#
# Stack    compose project `revenueos-demo-s03` (docker-compose.yml + docker-compose.gate.yml: pinned images, data
#          in memory, connection log): PostgreSQL and a Temporal dev server. Random free 127.0.0.1 ports that no other
#          stack uses, synthetic tenants.
#          All passwords are generated for this run. infra/local/.env is not needed; if it is there, only its
#          port numbers are read, to stay away from them. A running local stack and its volumes are not touched.
# Setup    blank PostgreSQL and Temporal -> operator steps (relay, purge, monitor and agent roles) -> migrate -> operator steps ->
#          seed -> read-only inspector -> API (`revenueos-api`, app role only).
# Steps    1-7, the Python part below. It starts the real relay, workflow worker, activity worker, agent worker and monitor,
#          each with its own credentials only, and stops them at the end. Goals and commands go through the real API over
#          HTTP. Rows are read as the read-only inspector. No step is the superuser.
#          Test-profile-only fault points, each limited to one goal: `run_tool_kill_after_commit` (step 2) and
#          `run_tool_slow` (steps 4 and 6: 2 s per lookup, so that there is time to pause or to move the deadline).
#          Step 3 freezes the container of this demo's own Temporal for some seconds (`docker pause`).
#          Step 6 moves the deadline of one goal as the owner role, because the API accepts none under 5 minutes. That is
#          the only row this demo writes by itself.
# After    the operator check `s02-operator.sh check-events` (an operator step over the container socket, with
#          its SR-12 window), then the S01-SEC-19 superuser audit, then ALWAYS the clean-up (also after a
#          failed start, a failed check or Ctrl-C). There is no KEEP option.
#
# Two processes. The outer one only waits, obeys Ctrl-C and cleans up. The demo itself is this script started again
# with the argument `body`, in a session of its own, which the outer one stops as a whole. In one process an
# interrupt could be lost: bash mishandles a trap that fires inside $(...) (SR-107).
# A third one, the guard (argument `guard`), does nothing until the outer one is killed the hard way (kill -9). Then the
# kernel ends the body too, and the guard cleans up and prints the result line (SR-114). If all of them are cut off at
# once (a power cut), the next start removes what is left.
#
# Every expected value is written by hand in this file. None is computed from an answer.
# While its project exists, it removes only a stack that is provably left over from an earlier run in this folder (see
# stack_is_ours) and says so. Any other one is left alone and it refuses to start (exit 2).
#
# Exit codes: 0 PASS; 1 FAIL (a setup step, a check, the operator check, the audit or the clean-up);
#             2 prerequisite missing.
# Outputs (git-ignored): build/demo-s03/*. No secret is printed. The generated passwords are in stack.env there
# (mode 600), which the clean-up deletes. Tokens live only in the environment of the Python part.
set -euo pipefail

MODE="${1:-demo}"
# The body and the guard need their outer process, which holds the lock on descriptor 9 and names the run ($2).
[[ $# -eq 0 || ( $# -eq 2 && "$MODE" =~ ^(body|guard)$ && -e "/proc/$$/fd/9" ) ]] || { echo "usage: infra/local/demo-s03.sh" >&2; exit 2; }
RUN="${2:-$$-$EPOCHREALTIME}"   # this run: the process id of the outer process, and the time
SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
PROJECT=revenueos-demo-s03
BASE=infra/local/docker-compose.yml
ART=build/demo-s03
STACK_ENV="$ART/stack.env"
SEED_ENV="$ART/seed.env"
STARTED="$ART/started"   # written by the body when it starts the stack: the run, the PostgreSQL port, the body's process id, the Temporal port
OPWIN="$ART/operator-windows.txt"
ALL_CHECKS="31 as expected, 0 different from expected"   # a check that did not run is a FAIL too

if [[ "$MODE" == demo ]]; then
  # A program started in the background by a script begins with Ctrl-C ignored, and bash cannot trap a signal that
  # was ignored when it started. Then start again, once, with the normal behaviour (SR-107).
  ignored=0
  while read -r name value; do [[ "$name" != SigIgn: ]] || ignored="$value"; done <"/proc/$$/status"
  if ((16#$ignored & 2)); then   # 2 = SIGINT; python itself ignores SIGPIPE and SIGXFSZ, so those are put back too
    exec python3 -I -c 'import os, signal, sys
for s in (signal.SIGINT, signal.SIGPIPE, signal.SIGXFSZ): signal.signal(s, signal.SIG_DFL)
os.execvp("bash", ["bash", sys.argv[1]])' "$SELF"
  fi
  # Settings from the caller's shell could name another stack, and compose prefers them to its env file.
  while IFS= read -r var; do unset "$var"; done < <(compgen -e | grep -E '^(REVENUEOS_|COMPOSE_|POSTGRES_|PG)' || true)
fi

need() { echo "demo: prerequisite missing: $*" >&2; exit 2; }
# Docker does not answer: $1 = its own error. Only the case is named and never the text: that can repeat a login from the
# caller's settings (DOCKER_HOST, a proxy) in many forms, and people paste terminal output (SR-125).
docker_unusable() {
  local what todo
  if grep -qE 'permission denied while trying to connect|connect: permission denied' <<<"$1"; then
    what="this terminal has no permission to use Docker"
    todo="open a new terminal and try again; if it still fails, run: sudo usermod -aG docker \"\$USER\"   then log out and in again"
  else
    what="docker daemon not reachable"
    todo="start Docker (Docker Desktop, or: sudo systemctl start docker), wait until it runs, then run 'make demo-s03' again"
  fi
  need "$what"$'\n'"  What to do: $todo"$'\n'"  Docker's own message is not shown here. To see it, run: docker info   (it can contain your settings: check it before you share it)"
}
compose() { docker compose -p "$PROJECT" -f "$BASE" -f infra/local/docker-compose.gate.yml --env-file "$STACK_ENV" "$@"; }
# What the project still has: containers in any state, and networks.
project_left() {
  docker ps -aq --filter "label=com.docker.compose.project=$PROJECT" \
    && docker network ls -q --filter "label=com.docker.compose.project=$PROJECT"
}
# Remove the stack of this project. $1, $2 = its ports. By name only, so it needs neither stack.env nor the compose files.
remove_stack() {
  local left=something clean=0
  # In a session of its own: docker does not ignore a second Ctrl-C, and it would stop half-way. 3 s are enough:
  # the data is thrown away, and a PostgreSQL that is still being set up would not stop by itself.
  for _ in 1 2 3 4 5; do   # twice empty in a row: a start that was cut off may still have been creating
    setsid --wait docker compose -p "$PROJECT" down --remove-orphans --timeout 3 >>"$ART/setup.log" 2>&1 8>&- || true
    if left="$(project_left)" && [[ -z "$left" ]]; then clean=$((clean + 1)); else clean=0; fi
    ((clean < 2)) || break
  done
  ((clean == 2)) && port_free "$1" && { [[ -z "${2:-}" ]] || port_free "$2"; }
}
# Ask everything in the body's process group to stop (the API too), then after 5 s force it.
stop_body() {
  kill -TERM -- "-$1" 2>/dev/null
  for _ in $(seq 1 50); do kill -0 -- "-$1" 2>/dev/null || break; sleep 0.1; done
  kill -KILL -- "-$1" 2>/dev/null
}
# Is the stack that exists the one that a run of this copy of the repository left behind? Only if that run's note is still
# here, and every container was started from this folder with a port in the note (random ones for each run).
# A network alone does not say who made it, so it is no proof. $1, $2 = the ports in the note; $2 is empty in a note
# from before the demo had a Temporal.
stack_is_ours() {
  local id ids found
  [[ "$1" =~ ^[0-9]+$ ]] && ids="$(docker ps -aq --filter "label=com.docker.compose.project=$PROJECT")" && [[ -n "$ids" ]] || return 1
  [[ -z "${2:-}" || "$2" =~ ^[0-9]+$ ]] || return 1
  for id in $ids; do
    found="$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}|{{range .HostConfig.PortBindings}}{{range .}}{{.HostIp}}:{{.HostPort}}|{{end}}{{end}}' "$id")"
    [[ "$found" == "$ROOT/infra/local|127.0.0.1:$1|" || ( -n "${2:-}" && "$found" == "$ROOT/infra/local|127.0.0.1:$2|" ) ]] || return 1
  done
}
container_now() { compose exec -T postgres date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }
port_free() { python3 -I -c "import socket,sys; s=socket.socket(); sys.exit(0 if s.connect_ex(('127.0.0.1',$1)) else 1)"; }
# The ports of the local, gate and fi stacks and of the APIs, also when those are stopped.
. infra/local/test-ports.sh
reserved=("${SHARED_STACK_PORTS[@]}" "${FI_STACK_PORTS[@]}")
if [[ -f infra/local/.env ]]; then   # the port numbers only, never a password
  while IFS='=' read -r _ port; do [[ "$port" =~ ^[0-9]+$ ]] && reserved+=("$port"); done \
    < <(grep -E '^[A-Z_]*PORT=' infra/local/.env || true)
fi
# Become one command that has only the credentials it needs: $1 = comma list of app, migration, inspector,
# relay, monitor, agent, operator. They travel in the environment, never in an argument list.
become() {
  local creds=",$1,"; shift
  db() { printf 'postgresql://%s:%s@127.0.0.1:%s/revenueos_test' "$1" "$2" "$pg_port"; }
  export REVENUEOS_ENV=test REVENUEOS_MIGRATION_DB_ROLE=revenueos_owner
  [[ "$creds" != *,app,* ]] || export REVENUEOS_APP_DATABASE_URL="$(db revenueos_app "$app_pw")"
  [[ "$creds" != *,migration,* ]] || export REVENUEOS_MIGRATION_DATABASE_URL="$(db revenueos_owner "$owner_pw")"
  [[ "$creds" != *,relay,* ]] || export REVENUEOS_RELAY_DATABASE_URL="$(db revenueos_relay "$relay_pw")" \
    REVENUEOS_TEMPORAL_ADDRESS="127.0.0.1:$temporal_port"
  [[ "$creds" != *,monitor,* ]] || export REVENUEOS_MONITOR_DATABASE_URL="$(db revenueos_monitor "$monitor_pw")"
  [[ "$creds" != *,agent,* ]] || export REVENUEOS_AGENT_DATABASE_URL="$(db revenueos_agent "$agent_pw")"
  [[ "$creds" != *,inspector,* ]] || export REVENUEOS_INSPECTOR_DATABASE_URL="$(db revenueos_qa_inspector "$inspector_pw")"
  if [[ "$creds" == *,operator,* ]]; then
    export COMPOSE_PROJECT_NAME="$PROJECT" REVENUEOS_COMPOSE_FILE="$BASE" REVENUEOS_COMPOSE_ENV_FILE="$STACK_ENV" \
      REVENUEOS_DB=revenueos REVENUEOS_TEST_DB=revenueos_test REVENUEOS_OPERATOR_DB=revenueos_test \
      REVENUEOS_RELAY_PASSWORD="$relay_pw" REVENUEOS_PURGE_PASSWORD="$purge_pw" REVENUEOS_INSPECTOR_PASSWORD="$inspector_pw" \
      REVENUEOS_MONITOR_PASSWORD="$monitor_pw" REVENUEOS_AGENT_PASSWORD="$agent_pw"
  fi
  exec "$@" 4>&- 9>&-   # the lock stays with this script
}
as() { (become "$@"); }
# One line per setup step; the command's own output goes to setup.log (shown only if the step fails).
setup() {
  local label="$1"; shift
  if "$@" >>"$ART/setup.log" 2>&1; then echo "  [ok] $label"; return 0; fi
  echo "  [FAILED] $label (last lines of $ART/setup.log follow)" >&2
  tail -n 20 "$ART/setup.log" | sed -E 's#://[^/@[:space:]]+@#://(login)@#g' >&2
  exit 1
}
# An operator step (superuser over the container socket) with its SR-12 window. $1 = window label.
operator() {
  local label="$1" t0 t1 op_rc=0; shift
  t0="$(container_now)" && is_time "$t0" || no_time "$label"
  "$@" || op_rc=$?
  t1="$(container_now)" && is_time "$t1" || no_time "$label"
  echo "$label $t0 $t1" >>"$OPWIN"
  return "$op_rc"
}
is_time() { [[ "$1" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}\.[0-9]{3}Z$ ]]; }
# Without both times the audit could not judge the operator step, so the demo stops here (SR-107).
no_time() { echo "  [FAILED] the time of operator step $1 could not be read from the database container" >&4; exit 1; }

# ---- the outer process: wait, obey Ctrl-C, ALWAYS clean up, print the result line ---------------
finish() {
  local end_rc=$? body="${!:-}" owner="" pg_port="" temporal_port=""
  trap - EXIT
  trap '' INT TERM HUP PIPE
  set +e
  [[ -z "$body" || "$body" == "${guard:-}" ]] || stop_body "$body"
  [[ ! -f "$STARTED" ]] || read -r owner pg_port _ temporal_port <"$STARTED"
  if [[ "$owner" == "$RUN" ]]; then   # this run started the stack; never remove the stack of another run
    echo
    if remove_stack "$pg_port" "$temporal_port"; then
      rm -f "$STARTED"
      echo "Clean-up: all programs stopped, throwaway stack $PROJECT removed (its data was in memory only). Nothing of this demo is left running."
    else   # the note stays: with it the next start can tell that the stack is its own
      echo "Clean-up: INCOMPLETE: $PROJECT is still there; remove it with: docker compose -p $PROJECT down" >&2
      ((end_rc == 130)) || end_rc=1
    fi
    rm -f "$STACK_ENV"   # it holds the generated passwords
  fi
  if [[ -n "${guard:-}" ]]; then   # from here on there is nothing left to guard
    echo done 2>/dev/null >&8
    exec 8>&-
    wait "$guard" 2>/dev/null
  fi
  [[ "$owner" == "$RUN" ]] || ((end_rc != 2)) || exit 2   # a prerequisite is missing: need() said which
  case "$end_rc" in
    0) echo "DEMO RESULT: PASS (every check gave the expected result)"; exit 0 ;;
    130) echo "DEMO RESULT: FAIL (interrupted before the end)"; exit 1 ;;
    *) echo "DEMO RESULT: FAIL (see the lines marked FAIL or FAILED above; details in $ART/)"; exit 1 ;;
  esac
}
if [[ "$MODE" == demo ]]; then
  command -v setsid >/dev/null && command -v flock >/dev/null && command -v setpriv >/dev/null \
    || need "flock, setsid and setpriv (Ubuntu package util-linux)"
  mkdir -p "$ART"
  exec 9>"$ART/lock"
  flock -n 9 || need "another 'make demo-s03' is running"
  trap finish EXIT
  trap 'exit 130' INT TERM HUP
  exec 8> >(exec setsid bash "$SELF" guard "$RUN")   # only this process holds descriptor 8: it closes when we end
  guard=$!
  setsid setpriv --pdeathsig KILL bash "$SELF" body "$RUN" </dev/null 8>&- &
  body_rc=0
  wait "$!" || body_rc=$?   # `wait` is the one thing that a trap interrupts at once
  exit "$body_rc"
fi

# ---- the guard: cleans up in place of the outer process if that is killed the hard way (kill -9; SR-114) ----------
# Its input ends when the outer process is gone, however that happened. It holds the lock until it has finished.
if [[ "$MODE" == guard ]]; then
  trap '' INT TERM HUP PIPE
  set +e
  answer="" owner="" pg_port="" body="" temporal_port=""
  read -r answer
  [[ "$answer" != done ]] || exit 0
  sleep 1   # the kernel ends the body together with the outer process: its note below is final now
  echo "demo: the demo's main process was killed; cleaning up in its place" >&2
  [[ ! -f "$STARTED" ]] || read -r owner pg_port body temporal_port <"$STARTED"
  if [[ "$owner" == "$RUN" ]]; then
    stop_body "$body"
    if remove_stack "$pg_port" "$temporal_port"; then
      echo "Clean-up: all programs stopped, throwaway stack $PROJECT removed. Nothing of this demo is left running."
      rm -f "$STARTED"
    else
      echo "Clean-up: INCOMPLETE: $PROJECT is still there; run 'make demo-s03' again, or: docker compose -p $PROJECT down" >&2
    fi
    rm -f "$STACK_ENV"
  fi
  echo "DEMO RESULT: FAIL (killed before the end)"
  exit 1
fi

# ==== the body: everything from here on runs in the inner process ================================
[[ "$PPID" == "${RUN%%-*}" ]] || exit 1   # the outer process ended before this one was tied to it
exec 4>&2
rc=0

# ---- prerequisites (exit 2; nothing is started or changed before they pass) ---------------------
command -v docker >/dev/null || need "docker (Engine + Compose v2)"
docker_error="$(docker info 2>&1 >/dev/null)" || docker_unusable "$docker_error"
for f in python revenueos-migrate revenueos-seed revenueos-api revenueos-dev-token revenueos-relay revenueos-workflow-worker \
  revenueos-activity-worker revenueos-agent-worker revenueos-monitor; do
  [[ -x ".venv/bin/$f" ]] || need ".venv/bin/$f is missing: run 'make bootstrap'"
done
for f in tests/fixtures/create_inspector_role.sh tests/fixtures/qa_gate_env.sh infra/local/s02-operator.sh infra/local/s03-operator.sh infra/local/s04-operator.sh; do
  [[ -x "$f" ]] || need "$f missing or not executable"
done
existing="$(project_left)" || need "docker cannot list containers and networks"
if [[ -n "$existing" ]]; then
  old_port="" old_temporal_port=""
  [[ ! -f "$STARTED" ]] || read -r _ old_port _ old_temporal_port <"$STARTED"
  stack_is_ours "$old_port" "$old_temporal_port" || need "the project $PROJECT already exists, and nothing proves that this copy of the repository started it, so it is left alone. Remove it with: docker compose -p $PROJECT down   then run 'make demo-s03' again"
  echo "An earlier demo from this folder was cut off. Removing what it left: project $PROJECT, 127.0.0.1:$old_port."
  remove_stack "$old_port" "$old_temporal_port" || need "the project $PROJECT could not be removed. Remove it with: docker compose -p $PROJECT down   then run 'make demo-s03' again"
fi
pg_port="$(free_test_port "${reserved[@]}")" && temporal_port="$(free_test_port "$pg_port" "${reserved[@]}")" \
  && api_port="$(free_test_port "$pg_port" "$temporal_port" "${reserved[@]}")" \
  && [[ "$pg_port" != "$temporal_port" && "$pg_port" != "$api_port" && "$temporal_port" != "$api_port" ]] \
  || need "no three free ports on 127.0.0.1; try again"
API_URL="http://127.0.0.1:$api_port"
rm -f "${ART:?}"/*.log "${ART:?}"/*.txt "${ART:?}"/*.env "${STARTED:?}"
printf '' >"$OPWIN"   # fresh per run (SR-22: bound to this run's container)

api_pid=""
stop_api() {
  if [[ -n "$api_pid" ]] && kill -0 "$api_pid" 2>/dev/null; then
    kill -TERM "$api_pid" 2>/dev/null || true
    for _ in $(seq 1 100); do kill -0 "$api_pid" 2>/dev/null || break; sleep 0.1; done
    kill -0 "$api_pid" 2>/dev/null && kill -KILL "$api_pid" 2>/dev/null || true
    wait "$api_pid" 2>/dev/null || true
  fi
  api_pid=""
}
start_api() {
  # --pdeathsig: the API ends with this script, also when the script is killed the hard way (kill -9).
  become app setpriv --pdeathsig KILL env REVENUEOS_API_HOST=127.0.0.1 REVENUEOS_API_PORT="$api_port" REVENUEOS_DB_POOL_SIZE=1 \
    .venv/bin/revenueos-api >>"$ART/api.log" 2>&1 &
  api_pid=$!
  for _ in $(seq 1 120); do
    kill -0 "$api_pid" 2>/dev/null || { echo "API exited during startup; see $ART/api.log"; return 1; }
    if python3 -I -c "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('$API_URL/health/ready', timeout=2).status == 200 else 1)" 2>/dev/null; then
      return 0
    fi
    sleep 0.5
  done
  echo "API not ready at $API_URL/health/ready after 60 s; see $ART/api.log"
  return 1
}

# ---- the demo steps -----------------------------------------------------------------------------
steps() {
  # The migration (owner) string is for the one row of step 6; none of the programs gets it.
  as inspector,relay,app,monitor,agent,migration setpriv --pdeathsig KILL tests/fixtures/qa_gate_env.sh --seed-env "$SEED_ENV" --api-url "$API_URL" \
    --api-log "$ART/api.log" --api-pid "$api_pid" --no-seed-cmd -- .venv/bin/python -I - "$ART" "$PROJECT" <<'PY'
from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import create_engine, text
from temporalio.api.enums.v1 import EventType
from temporalio.client import Client
from temporalio.service import RPCError

from revenueos_contracts.workflow import GOAL_STATE_QUERY, goal_workflow_id
from revenueos_persistence import tenant_transaction
from revenueos_persistence.dsn import to_sqlalchemy_url

ART, PROJECT = Path(sys.argv[1]), sys.argv[2]
URL = os.environ["REVENUEOS_API_URL"]
TOKEN = os.environ["REVENUEOS_TOKEN_TENANT_A"]
TENANT = uuid.UUID(os.environ["REVENUEOS_TENANT_A_ID"])
TEMPORAL = os.environ["REVENUEOS_TEMPORAL_ADDRESS"]
# The work of every goal here. The mock model always gives this plan: two tasks, and each looks something up and then ends.
ALL_STEPS = "saved: plan, lookup 1, task 1, lookup 2, task 2"
passed = failed = 0


class Fatal(Exception):
    """The demo cannot go on. The message is safe to print."""


# ---- report
def step(number: int, title: str, *why: str) -> None:
    print(f"\nStep {number}  {title}")
    for line in why:
        print(f"  {line}")


def check(label: str, did: str, expected: str | list[str], actual: str | list[str], note: str = "") -> None:
    global passed, failed
    ok = expected == actual
    passed, failed = passed + ok, failed + (not ok)

    def show(name: str, value: str | list[str]) -> None:
        first, *rest = [value] if isinstance(value, str) else value or ["(nothing)"]
        print(f"       {name:<9} {first}")
        for line in rest:
            print(f"                 {line}")

    print(f"  {label}  did:      {did}")
    show("expected:", expected)
    show("actual:", actual)
    if note:
        show("note:", note)
    print(f"       result:   {'PASS' if ok else 'FAIL (actual differs from expected)'}", flush=True)


def soon(expected: str, look: Callable[[], str], seconds: float = 30) -> str:
    """Look again and again until the answer is the expected one. After that time: the last answer, whatever it is."""
    end = time.monotonic() + seconds
    while (actual := look()) != expected and time.monotonic() < end:
        still_running()
        time.sleep(0.1)
    return actual


# ---- the five programs that work on goals, each with only the settings it needs
NEEDS = {"relay": ("RELAY", "APP"), "workflow-worker": (), "activity-worker": ("APP",), "agent-worker": ("AGENT",),
         "monitor": ("MONITOR",)}
running: dict[str, subprocess.Popen[bytes]] = {}


def environment(name: str, extra: dict[str, str]) -> dict[str, str]:
    names = ("PATH", "HOME", "LANG", "REVENUEOS_ENV", "REVENUEOS_MIGRATION_DB_ROLE", "REVENUEOS_TEMPORAL_ADDRESS",
             *(f"REVENUEOS_{role}_DATABASE_URL" for role in NEEDS[name]))
    return {k: os.environ[k] for k in names if k in os.environ} | extra


def start(name: str, **extra: str) -> None:
    """In the background. The program ends with this one, also when this one is killed the hard way (kill -9)."""
    with (ART / f"{name}.log").open("ab") as log:
        running[name] = subprocess.Popen(["setpriv", "--pdeathsig", "KILL", f".venv/bin/revenueos-{name}"],
                                         env=environment(name, extra), stdin=subprocess.DEVNULL, stdout=log, stderr=log)


def start_activity_worker(fault: str = "", goal: str = "") -> None:
    start("activity-worker", **({"REVENUEOS_FAULT_INJECT": fault, "REVENUEOS_FAULT_EVENT_ID": goal} if fault else {}))


def stop(name: str) -> int:
    """Ask it to stop, as Ctrl-C does, and wait. -> its exit code"""
    process = running.pop(name)
    process.terminate()
    try:
        return process.wait(20)
    except subprocess.TimeoutExpired:
        process.kill()
        return process.wait()


def still_running() -> None:
    for name, process in running.items():
        if process.poll() is not None:
            raise Fatal(f"the program {name} ended by itself with exit code {process.returncode}; see {ART}/{name}.log")


# ---- the API
def call(method: str, path: str, body: dict | None = None, key: str = "") -> tuple[int, dict]:
    """-> (HTTP status, JSON answer). Status 0 means no answer at all."""
    headers = {"Authorization": f"Bearer {TOKEN}"}
    if body is not None:
        headers |= {"Content-Type": "application/json", "Idempotency-Key": key}
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(URL + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=15) as r:
            status, raw = int(r.status), r.read()
    except urllib.error.HTTPError as exc:
        status, raw = int(exc.code), exc.read()
    except OSError:
        return 0, {}
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = {}
    return status, parsed if isinstance(parsed, dict) else {}


def said(status: int, answer: dict) -> str:
    """The answer in words. Used for actual values only."""
    if status in (200, 202):
        return f'yes (HTTP {status}), the goal is now "{answer.get("status")}"'
    return f"refused (HTTP {status}), reason {answer.get('code')}"


def create(number: int) -> tuple[str, str]:
    deadline = (dt.datetime.now(dt.UTC) + dt.timedelta(days=30)).replace(microsecond=0).isoformat()
    goal = json.loads(Path("docs/contracts/examples/goal_create.valid.json").read_text(encoding="utf-8"))
    goal["intent"] = f"S03 demo goal {number} (synthetic)"
    goal["execution"]["deadline"] = deadline
    status, answer = call("POST", "/v1/goals", goal, f"demo-s03-create-{number}")
    if status != 202 or not answer.get("goal_id"):
        raise Fatal(f"goal {number} was not accepted (HTTP {status})")
    return str(answer["goal_id"]), said(status, answer)


def command(goal: str, name: str, version: int) -> str:
    body = {"command": name, "expected_row_version": version, "reason_code": "operator_request"}
    return said(*call("POST", f"/v1/goals/{goal}/commands", body, f"demo-s03-{name}-{goal}"))


def events(goal: str) -> str:
    status, page = call("GET", f"/v1/goals/{goal}/events")
    if status != 200:
        return f"no event list (HTTP {status})"
    return ", ".join(e["event_type"] for e in page["events"]) or "(empty)"


# ---- the database (read-only inspector)
def engine(role: str):
    return create_engine(to_sqlalchemy_url(os.environ[f"REVENUEOS_{role}_DATABASE_URL"]), connect_args={"connect_timeout": 10})


INSPECTOR = engine("INSPECTOR").execution_options(isolation_level="AUTOCOMMIT")


def rows(sql: str, **params: object) -> list[tuple]:
    with INSPECTOR.connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql), params)]


def steps_of(goal: str) -> str:
    """What is saved of the work. Something saved twice would be listed twice."""
    found = rows("""
        SELECT 0, 0, 'plan' FROM goal_plans WHERE goal_id = CAST(:goal AS uuid)
        UNION ALL
        SELECT CAST(split_part(phase, ':', 2) AS integer), 0, 'lookup ' || split_part(phase, ':', 2) FROM tool_calls
         WHERE goal_id = CAST(:goal AS uuid)
        UNION ALL
        SELECT CAST(split_part(operation_key, ':', 3) AS integer), 1, 'task ' || split_part(operation_key, ':', 3) FROM goal_operations
         WHERE goal_id = CAST(:goal AS uuid) AND operation_key LIKE 'used:task:%'
         ORDER BY 1, 2""", goal=goal)
    return "saved: " + (", ".join(name for _, _, name in found) or "nothing")


def state(goal: str) -> str:
    status, answer = call("GET", f"/v1/goals/{goal}")
    if status != 200:
        return f"no goal (HTTP {status})"
    return f'"{answer.get("status")}", {steps_of(goal)}'


def lookup_begins(goal: str) -> None:
    """Wait until lookup 1 of a goal is running. The permission for it is recorded just before."""
    allowed = "SELECT count(*) FROM policy_decisions WHERE goal_id = CAST(:goal AS uuid) AND phase = 'task:1:1' AND decision = 'allow'"
    if soon("1", lambda: str(rows(allowed, goal=goal)[0][0])) != "1":
        raise Fatal("a goal did not come to its first lookup")
    time.sleep(0.7)


def move_deadline(goal: str, seconds: int) -> None:
    """The one row that this demo writes by itself, as the owner of the tables."""
    with tenant_transaction(engine("MIGRATION"), TENANT) as conn:
        done = conn.execute(text("UPDATE goals SET deadline = now() + make_interval(secs => :s) WHERE id = CAST(:goal AS uuid)"),
                            {"s": seconds, "goal": goal})
    if done.rowcount != 1:
        raise Fatal("the deadline could not be moved")


# ---- Temporal, the workflow service
def temporal(work: Callable) -> object:
    async def run() -> object:
        return await work(await Client.connect(TEMPORAL, identity="revenueos-demo"))

    return asyncio.run(asyncio.wait_for(run(), 20))


def attempts(goal: str) -> str:
    """How often lookup 1 was handed to a worker, from Temporal's own record, beside what PostgreSQL holds."""

    async def work(client: Client) -> int:
        history = await client.get_workflow_handle(goal_workflow_id(TENANT, uuid.UUID(goal))).fetch_history()
        first = next(e.event_id for e in history.events if e.event_type == EventType.EVENT_TYPE_ACTIVITY_TASK_SCHEDULED
                     and e.activity_task_scheduled_event_attributes.activity_type.name == "run_tool")
        started = (e.activity_task_started_event_attributes for e in history.events
                   if e.event_type == EventType.EVENT_TYPE_ACTIVITY_TASK_STARTED)
        return next(a.attempt for a in started if a.scheduled_event_id == first)

    saved = rows("SELECT count(*) FROM tool_calls WHERE goal_id = CAST(:g AS uuid) AND phase LIKE 'task:1:%'", g=goal)[0][0]
    return f"lookup 1 was started {temporal(work)} times and is saved {saved} time" + ("" if saved == 1 else "s")


def seen_by_the_workflow(goal: str) -> str:
    """The status that the workflow of this goal last read. It can read only through a running worker."""

    async def work(client: Client) -> str:
        try:
            answer = await client.get_workflow_handle(goal_workflow_id(TENANT, uuid.UUID(goal))).query(GOAL_STATE_QUERY)
        except RPCError:  # not there yet
            return "nothing"
        return str(answer["status"])

    return f"the work was about to begin and saw: {temporal(work)}"


def workflows() -> list[str]:
    """The ID of every workflow run there is, running or ended."""

    async def work(client: Client) -> list[str]:
        return [w.id async for w in client.list_workflows()]

    return temporal(work)  # type: ignore[return-value]


def freeze_temporal(command: str) -> None:
    """``pause`` or ``unpause`` the container of this demo's own Temporal. Frozen, it answers nobody and forgets nothing."""
    mine = [f"label=com.docker.compose.project={PROJECT}", "label=com.docker.compose.service=temporal"]
    found = subprocess.run(["docker", "ps", "-q", "--filter", mine[0], "--filter", mine[1]], capture_output=True, text=True, timeout=30, check=False)
    ids = found.stdout.split()
    if len(ids) != 1 or subprocess.run(["docker", command, ids[0]], capture_output=True, timeout=30, check=False).returncode:
        raise Fatal(f"docker {command} did not work on this demo's Temporal")


def workflows_of(goal: str) -> int:
    return workflows().count(goal_workflow_id(TENANT, uuid.UUID(goal)))


def records(name: str, event: str) -> list[dict]:
    lines = (ART / f"{name}.log").read_text(encoding="utf-8", errors="replace").splitlines()
    return [r for r in (json.loads(line) for line in lines if line.startswith("{")) if r.get("event") == event]


# ---- the seven steps
def main() -> None:
    for name in NEEDS:
        start(name)
    finished = f'"running", {ALL_STEPS}'

    step(1, "A goal is worked on by itself",
         "Shown:   somebody creates a goal, and the programs in the background do the rest.",
         "Matters: nobody has to start or watch the work.")
    goal1, answer = create(1)
    check("1.1", "create goal 1", 'yes (HTTP 202), the goal is now "accepted"', answer)
    check("1.2", "wait, and do nothing", finished, soon(finished, lambda: state(goal1)),
          "a mock model makes the plan: two tasks, and each looks something up in made-up data and then ends")
    check("1.3", "read its event list, the history that everybody can look up later",
          "goal.created, goal.planning_started, goal.plan_accepted", events(goal1))

    step(2, "The program that does the work is killed in the middle",
         "Shown:   it dies right after lookup 1 was saved, before it could say so. A new one goes on where it stopped.",
         "Matters: a crash loses nothing, and nothing is done twice.")
    stop("activity-worker")
    goal2, _ = create(2)
    start_activity_worker("run_tool_kill_after_commit", goal2)
    victim = running.pop("activity-worker")
    try:
        end = "was killed" if victim.wait(40) == -9 else f"ended with exit code {victim.returncode}"
    except subprocess.TimeoutExpired:
        victim.kill()
        end = "is still running"
    check("2.1", "create goal 2; its worker is killed after it saved lookup 1",
          'the worker was killed; goal 2 is "running", saved: plan, lookup 1', f"the worker {end}; goal 2 is {state(goal2)}")
    time.sleep(3)
    check("2.2", "wait 3 seconds: without a worker the goal stands still, and nothing is lost", '"running", saved: plan, lookup 1', state(goal2))
    print("       (now a new worker starts; the workflow service first waits until 10 seconds have passed without an answer)", flush=True)
    start_activity_worker()
    check("2.3", "start a new worker: the rest follows by itself", finished, soon(finished, lambda: state(goal2), 45))
    check("2.4", "count how often lookup 1 was started, and how often it is saved", "lookup 1 was started 2 times and is saved 1 time",
          attempts(goal2), "the second time the worker saw in the database that lookup 1 was done, and left it alone")
    history = events(goal2).split(", ")
    check("2.5", "count everything else of goal 2", ['"planning started" events: 1', '"plan accepted" events: 1', "workflows: 1"],
          [f'"planning started" events: {history.count("goal.planning_started")}',
           f'"plan accepted" events: {history.count("goal.plan_accepted")}', f"workflows: {workflows_of(goal2)}"])

    step(3, "The workflow service goes away and comes back",
         "Shown:   while it is away, a new goal is accepted and waits. When it is back, the work is done.",
         "Matters: an outage loses no goal, nobody has to start anything again, and nothing is done twice.")
    print("  Please note: the demo freezes its own throwaway copy of the service (Temporal), so that it answers nobody.", flush=True)
    freeze_temporal("pause")
    try:
        goal3, answer = create(3)
        check("3.1", "freeze the workflow service, and create goal 3", 'yes (HTTP 202), the goal is now "accepted"', answer)
        time.sleep(5)
        check("3.2", "wait 5 seconds: nothing can begin, and the goal is safe in the database", '"accepted", saved: nothing', state(goal3))
    finally:
        freeze_temporal("unpause")
    check("3.3", "let the service go on: the work begins by itself", finished, soon(finished, lambda: state(goal3), 90))
    check("3.4", "count what goal 3 has", ["its events: goal.created, goal.planning_started, goal.plan_accepted", "workflows: 1"],
          [f"its events: {events(goal3)}", f"workflows: {workflows_of(goal3)}"])

    step(4, "A goal is paused in the middle of its work",
         "Shown:   after the pause nothing more is saved. After the resume only the missing work follows.",
         "Matters: you can stop the work at any moment, and later go on without starting again.")
    stop("activity-worker")
    goal4, _ = create(4)
    start_activity_worker("run_tool_slow", goal4)  # each lookup of goal 4 takes 2 seconds
    lookup_begins(goal4)
    check("4.1", "create goal 4 (its lookups are slow, 2 seconds each) and pause it while lookup 1 is running",
          'yes (HTTP 200), the goal is now "paused"', command(goal4, "pause", 3))
    check("4.2", "look at once: the lookup that was running was allowed to end", '"paused", saved: plan, lookup 1', state(goal4))
    time.sleep(4)
    check("4.3", "wait 4 seconds, twice as long as a lookup takes: nothing was added", '"paused", saved: plan, lookup 1', state(goal4))
    check("4.4", "resume goal 4", 'yes (HTTP 200), the goal is now "running"', command(goal4, "resume", 4))
    check("4.5", "wait: only the missing work follows, and lookup 1 is not done again", finished, soon(finished, lambda: state(goal4)))
    check("4.6", "read its event list", "goal.created, goal.planning_started, goal.plan_accepted, goal.paused, goal.resumed", events(goal4))

    step(5, "A goal is paused before its work has begun",
         "Shown:   it waits, although all programs are running. After the resume it starts from the beginning.",
         "Matters: a pause holds from the first moment, and it is never a dead end.")
    stop("activity-worker")  # so that the work cannot begin before the pause
    goal5, _ = create(5)
    check("5.1", "create goal 5 and pause it before a worker can take it", 'yes (HTTP 200), the goal is now "paused"', command(goal5, "pause", 1))
    start_activity_worker()
    expected = "the work was about to begin and saw: paused"
    seen = soon(expected, lambda: seen_by_the_workflow(goal5))
    time.sleep(3)
    check("5.2", "start the worker, and wait 3 seconds longer than it needs: nothing begins", [expected, '"paused", saved: nothing'],
          [seen, state(goal5)])
    check("5.3", "resume goal 5", 'yes (HTTP 200), the goal is now "accepted"', command(goal5, "resume", 2),
          "it goes back to the status it had when it was paused (D-55)")
    check("5.4", "wait: now the work is done", finished, soon(finished, lambda: state(goal5)))
    check("5.5", "read its event list", "goal.created, goal.paused, goal.resumed, goal.planning_started, goal.plan_accepted", events(goal5))

    step(6, "The deadline of a goal passes",
         "Shown:   the goal is marked as failed by itself, with the reason.",
         "Matters: a late goal is not forgotten, and you can see why it ended.")
    print("  Please note: the API accepts no deadline under 5 minutes. To save you the wait, the demo itself moves the deadline of")
    print("  goal 6 in its own throwaway database, to 20 seconds from now. Everything after that is the real program.", flush=True)
    stop("activity-worker")
    goal6, _ = create(6)
    start_activity_worker("run_tool_slow", goal6)  # so that the work is not over before the deadline is moved
    lookup_begins(goal6)
    move_deadline(goal6, 20)
    expected = f'"failed", {ALL_STEPS}'
    check("6.1", "create goal 6, move its deadline while it is at work, and wait until it has passed", expected,
          soon(expected, lambda: state(goal6), 45))
    check("6.2", "read its event list", "goal.created, goal.planning_started, goal.plan_accepted, goal.failed", events(goal6))
    reason = rows("SELECT payload->>'reason_code' FROM domain_events WHERE aggregate_id = CAST(:g AS uuid) AND event_type = 'goal.failed'", g=goal6)
    check("6.3", "read the reason", "deadline_passed", ", ".join(r for (r,) in reason) or "no reason")

    step(7, "The final count",
         "Shown:   all six goals together, and what the monitor says about them.",
         "Matters: the monitor is the program that looks for goals that were forgotten or stand still. It should find none.")
    found = dict(rows("SELECT status, count(*) FROM goals GROUP BY status"))
    check("7.1", "count the goals by status", "running: 5, failed: 1, completed: 0, others: 0",
          ", ".join(f"{s}: {found.pop(s, 0)}" for s in ("running", "failed", "completed")) + f", others: {sum(found.values())}",
          'no goal shows "completed" yet (D-57): a goal stays in "running" after its last task, until a person or the deadline ends it')
    expected = "events: 23, delivered exactly once: 23"
    check("7.2", "count the events of all goals", expected, soon(expected, lambda: "events: {}, delivered exactly once: {}".format(*rows("""
        SELECT count(*), count(*) FILTER (WHERE o.published_at IS NOT NULL
                 AND (SELECT count(*) FROM consumer_inbox i WHERE i.tenant_id = e.tenant_id AND i.event_id = e.id) = 1)
          FROM domain_events e LEFT JOIN outbox_events o ON o.tenant_id = e.tenant_id AND o.id = e.id""")[0])))
    mine = [goal_workflow_id(TENANT, uuid.UUID(g)) for g in (goal1, goal2, goal3, goal4, goal5, goal6)]

    def one_each() -> str:
        there = workflows()
        return f"workflows: {len(there)}, goals with exactly one: {sum(there.count(w) == 1 for w in mine)}"

    expected = "workflows: 6, goals with exactly one: 6"
    check("7.3", "count the workflows; each goal has one of its own", expected, soon(expected, one_each))
    done = subprocess.run([".venv/bin/revenueos-monitor", "--once"], env=environment("monitor", {}), stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=60, check=False)
    (ART / "monitor-once.log").write_text(done.stdout + done.stderr, encoding="utf-8")
    earlier = len(records("monitor", "finding")) + len(records("monitor", "check_failed"))
    check("7.4", "ask the monitor", "findings now: 0, exit code 0; findings or failed checks since the start of the demo: 0",
          f"findings now: {len(records('monitor-once', 'finding'))}, exit code {done.returncode}; "
          f"findings or failed checks since the start of the demo: {earlier}")
    check("7.5", "ask the five programs to stop", "all five stopped normally",
          "all five stopped normally" if sorted(running) == sorted(NEEDS) and not any([stop(n) for n in list(running)]) else "not all did")


try:
    try:
        main()
    finally:
        for name in list(running):
            stop(name)
except Fatal as exc:
    sys.exit(f"demo: CANNOT CONTINUE: {exc}")
except KeyboardInterrupt:
    sys.exit(130)
except Exception as exc:  # the type only: a message could quote a connection string
    sys.exit(f"demo: CANNOT CONTINUE: {type(exc).__name__}")
total = f"{passed} as expected, {failed} different from expected"
print(f"\nChecks: {total}.")
(ART / "checks.txt").write_text(total + "\n", encoding="utf-8")
sys.exit(1 if failed else 0)
PY
}

echo "Revenue OS - S03 demo: goals are worked on by themselves, also after a crash, an outage, a pause or a passed deadline"
echo "Made-up customers only, on a throwaway stack of its own ($PROJECT, 127.0.0.1, data in memory):"
echo "PostgreSQL on port $pg_port and the workflow service Temporal on port $temporal_port."
echo "Your local database is not touched. Nothing is sent to anyone. No AI provider is asked: the model is a mock."
echo "It takes 2 to 4 minutes."

# ---- setup --------------------------------------------------------------------------------------
echo
echo "Setup (details in $ART/setup.log)"
echo "$RUN $pg_port $$ $temporal_port" >"$STARTED"
new_password() { python3 -I -c 'import secrets; print("demo-" + secrets.token_hex(20))'; }
superuser_pw="$(new_password)" owner_pw="$(new_password)" app_pw="$(new_password)"
relay_pw="$(new_password)" purge_pw="$(new_password)" inspector_pw="$(new_password)" monitor_pw="$(new_password)" agent_pw="$(new_password)"
for value in "$superuser_pw" "$owner_pw" "$app_pw" "$relay_pw" "$purge_pw" "$inspector_pw" "$monitor_pw" "$agent_pw"; do
  [[ "$value" =~ ^demo-[0-9a-f]{40}$ ]] || { echo "  [FAILED] python3 could not generate the passwords" >&2; exit 1; }
done
( umask 077; cat >"$STACK_ENV" <<ENV
REVENUEOS_GATE_PG_PORT=$pg_port
REVENUEOS_GATE_TEMPORAL_PORT=$temporal_port
POSTGRES_SUPERUSER=revenueos_local_superuser
POSTGRES_SUPERUSER_PASSWORD=$superuser_pw
REVENUEOS_OWNER_USER=revenueos_owner
REVENUEOS_OWNER_PASSWORD=$owner_pw
REVENUEOS_APP_USER=revenueos_app
REVENUEOS_APP_PASSWORD=$app_pw
REVENUEOS_DB=revenueos
REVENUEOS_TEST_DB=revenueos_test
ENV
)
setup "blank PostgreSQL started (first run downloads the image)" compose up -d --wait --wait-timeout 180 postgres
setup "blank Temporal started (first run downloads the image)" compose up -d --wait --wait-timeout 180 temporal
setup "relay and purge roles created (operator step, before the migration)" \
  operator s02-step-a as operator infra/local/s02-operator.sh before-migration
setup "monitor role created (operator step, before the migration)" \
  operator s03-before as operator infra/local/s03-operator.sh before-migration
setup "agent role created (operator step, before the migration)" \
  operator s04-before as operator infra/local/s04-operator.sh before-migration
setup "schema migrated from blank (owner role)" as migration .venv/bin/revenueos-migrate upgrade head
setup "purge role may delete expired keys (operator step, after the migration)" \
  operator s02-step-b as operator infra/local/s02-operator.sh after-migration
setup "roles and privileges equal the reviewed catalog (S03 operator step, after the migration)" \
  operator s03-after as operator infra/local/s03-operator.sh after-migration
setup "roles and privileges equal the reviewed catalog (S04 operator step, after the migration)" \
  operator s04-after as operator infra/local/s04-operator.sh after-migration
setup "synthetic tenants seeded" as migration .venv/bin/revenueos-seed --env-file "$SEED_ENV"
setup "read-only inspector role provisioned (used to count the rows)" \
  operator inspector as operator tests/fixtures/create_inspector_role.sh
setup "API started on $API_URL (app role only)" start_api

# ---- steps 1-7 ----------------------------------------------------------------------------------
steps_rc=0
steps || steps_rc=$?
((steps_rc == 0)) || rc=1
if [[ "$(cat "$ART/checks.txt" 2>/dev/null)" != "$ALL_CHECKS" ]]; then
  echo "Not every check ran and passed (needed: $ALL_CHECKS)."
  rc=1
fi
stop_api

# ---- the operator check and the S01-SEC-19 superuser-use audit of this run's connection log -----
echo
echo "Safety checks after the demo steps"
echo "  did:      run the operator check for stuck events (s02-operator.sh check-events, all tenants)"
echo "  expected: 0 finding(s), exit code 0"
op_rc=0
operator s02-check-events as operator infra/local/s02-operator.sh check-events >"$ART/check-events.log" 2>&1 || op_rc=$?
op_actual="$(grep -oE '[0-9]+ finding\(s\)' "$ART/check-events.log" || echo "no result"), exit code $op_rc"
echo "  actual:   $op_actual"
if [[ "$op_actual" == "0 finding(s), exit code 0" ]]; then echo "  result:   PASS"; else echo "  result:   FAIL (see $ART/check-events.log)"; rc=1; fi
echo
compose logs --no-color --no-log-prefix postgres >"$ART/postgres.log" 2>&1
if .venv/bin/python -I infra/local/audit_pg_connections.py "$ART/postgres.log" --app-user revenueos_app --forbidden-users revenueos_local_superuser,postgres \
     --operator-windows "$OPWIN" --operator-app-names psql >"$ART/audit.log" 2>&1; then
  echo "  [ok] superuser audit: no superuser session over the network, and none in the container outside the operator steps"
else
  echo "  [FAILED] superuser-use audit (last lines of $ART/audit.log follow)" >&2
  tail -n 20 "$ART/audit.log" >&2
  rc=1
fi
exit "$rc"
