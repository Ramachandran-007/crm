#!/usr/bin/env bash
# Revenue OS — S01 full gate run (local G1-G3 of docs/evidence/S01_GATE.md §1) on the DEDICATED,
# EPHEMERAL gate database. Developer and CI run the same thing (S01-ratified §8.6: CI uses the same gate
# configuration as the local gate, incl. the Q-98 (SRQ-1) exclusion file).
#
#   make gate-s01                     # == infra/local/gate-s01.sh
#   make gate-down                    # afterwards: stop the gate stack (tmpfs data discarded)
#
# Steps
#   1  fresh gate PostgreSQL: compose project `revenueos-gate`, tmpfs data, port REVENUEOS_GATE_PG_PORT
#      (25433), connection logging on. `down` first, so the cluster is initialised from blank. Never the
#      developer stack (revenueos-local, 55432) or its volume.
#   2  before-migration of s02-, s03- and s04-operator.sh, migrate from blank as the owner (downgrade base;
#      upgrade head; current), after-migration of the same three; SR-12 windows recorded                [G1]
#   3  seed the synthetic tenants as the owner -> infra/local/.state/gate-s01-seed.env  [G1]
#   4  inspector: tests/fixtures/create_inspector_role.sh (Q-61 (ADR-Q2) operator step, Unix socket);
#      SR-12 window recorded from the container clock                                   [G1]
#   5  API: `revenueos-api` (console script), test profile, app URL only, pool size 1, 127.0.0.1    [G2]
#   6  QA suite in GATE MODE, wrapped exactly as G3:
#        run-with-env.sh --dsns app,inspector,migration -- create_probe_roles.sh --run --
#        qa_gate_env.sh ... -- pytest tests --ignore=tests/failure_injection --ignore=tests/throwaway -rA
#      probe roles (Q-84 (PROBE-01)) exist only for the run; their create/drop windows are recorded too.
#      JUnit -> build/gate-s01/s01-gate-junit.xml, log -> build/gate-s01/s01-gate-pytest.log      [G3]
#   7  stop the API
#   8  S01-SEC-19 superuser-use audit of the gate connection log (SR-12 operator windows: inspector,
#      probe-create, probe-drop)
#   9  result check (tests/ci/check_gate_report.py s01): 0 failed / errors / skipped, and EXACTLY the
#      EXCLUDED ids of tests/gate_exclusions.toml, as `skipped` with an `EXCLUDED (...)` message in the
#      JUnit and in the log's EXCLUDED section, never passed. Writes build/gate-s01/gate-exclusions-report.txt.
#
# Exit codes: 0 PASS; 1 FAIL (any step, any row, the audit or the result check); 2 prerequisite missing.
# Outputs (git-ignored): build/gate-s01/*, infra/local/.state/gate-s01-seed.env (tenant ids only).
# No secret is written: tokens are minted into the pytest process environment only (qa_gate_env.sh).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

RUN="infra/local/run-with-env.sh --stack gate --db test --profile test"
ART=build/gate-s01
STATE=infra/local/.state
SEED_ENV="$STATE/gate-s01-seed.env"
. infra/local/test-ports.sh
API_PORT="${REVENUEOS_GATE_API_PORT:-$GATE_API_PORT}"
API_URL="http://127.0.0.1:${API_PORT}"
OPWIN="$ART/operator-windows.txt"
JUNIT="$ART/s01-gate-junit.xml"
PYLOG="$ART/s01-gate-pytest.log"

die() { echo "gate-s01: FAIL: $*" >&2; exit 1; }
need() { echo "gate-s01: prerequisite missing: $*" >&2; exit 2; }
step() { printf '\n== gate-s01 [%s] %s\n' "$(date -u +%H:%M:%SZ)" "$*"; }
compose() { $RUN compose "$@"; }
container_now() { compose exec -T postgres date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }

# ---- 0. prerequisites (fail loudly, exit 2) -----------------------------------------------------
step "0. prerequisites"
[[ "$API_PORT" =~ ^[0-9]{4,5}$ ]] || need "REVENUEOS_GATE_API_PORT must be numeric"
command -v docker >/dev/null || need "docker"
docker info >/dev/null 2>&1 || need "docker daemon not reachable"
[[ -x .venv/bin/revenueos-migrate && -x .venv/bin/revenueos-seed && -x .venv/bin/revenueos-api && -x .venv/bin/revenueos-dev-token ]] \
  || need "root .venv incomplete (revenueos-migrate/-seed/-api/-dev-token): run 'make bootstrap'"
[[ -x tests/.venv/bin/pytest ]] || need "tests/.venv missing: run 'make bootstrap'"
for f in tests/fixtures/create_inspector_role.sh tests/fixtures/create_probe_roles.sh tests/fixtures/qa_gate_env.sh; do
  [[ -x "$f" ]] || need "$f missing or not executable"
done
[[ -f tests/gate_exclusions.toml ]] || need "tests/gate_exclusions.toml missing"
if python3 -I -c "import socket,sys; s=socket.socket(); sys.exit(0 if s.connect_ex(('127.0.0.1',$API_PORT)) else 1)"; then :; else
  need "port $API_PORT is already in use (set REVENUEOS_GATE_API_PORT)"
fi
mkdir -p "$ART" "$STATE"
chmod 700 "$STATE"
rm -f "$ART"/*.log "$ART"/*.xml "$ART"/*.txt
printf '' >"$OPWIN"   # fresh per run (SR-22: bound to this run's container)
echo "commit: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
echo "context: CI=${CI:-} GITHUB_ACTIONS=${GITHUB_ACTIONS:-} RUNNER_ENVIRONMENT=${RUNNER_ENVIRONMENT:-} (profile: test, loopback only)"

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
trap stop_api EXIT

# ---- 1. fresh gate database ---------------------------------------------------------------------
step "1. fresh gate PostgreSQL (project revenueos-gate, tmpfs data, connection logging); never the dev stack"
compose down --remove-orphans >/dev/null 2>&1 || true   # tmpfs: data is discarded with the container
compose up -d --wait --wait-timeout 180 postgres
compose ps postgres

# An operator step with its SR-12 window (container clock). $1 = label, $2 = script (s02-, s03- or s04-operator), $3 = step.
operator() {
  local t0; t0="$(container_now)"
  $RUN --dsns "$2" "infra/local/$2.sh" "$3"
  echo "$1 $t0 $(container_now)" >>"$OPWIN"
}

# ---- 2. migrate from blank (G1) -----------------------------------------------------------------
step "2. S02, S03 and S04 roles, migrate from blank as the owner (migration URL only), purge grant, role catalog"
operator s02-step-a s02-operator before-migration
operator s03-before s03-operator before-migration
operator s04-before s04-operator before-migration
$RUN --dsns migration .venv/bin/revenueos-migrate downgrade base
$RUN --dsns migration .venv/bin/revenueos-migrate upgrade head
$RUN --dsns migration .venv/bin/revenueos-migrate current
operator s02-step-b s02-operator after-migration
operator s03-after s03-operator after-migration
operator s04-after s04-operator after-migration

# ---- 3. seed (G1) -------------------------------------------------------------------------------
step "3. seed synthetic tenants (owner) -> $SEED_ENV"
$RUN --dsns migration .venv/bin/revenueos-seed --env-file "$SEED_ENV"
chmod 600 "$SEED_ENV"

# ---- 4. inspector (G1; Q-61 (ADR-Q2) operator step) --------------------------------------------------
step "4. provision the D-06 inspector (operator step over the container socket; after the last migration)"
op_start="$(container_now)"
$RUN --dsns inspector tests/fixtures/create_inspector_role.sh
echo "inspector $op_start $(container_now)" >>"$OPWIN"
echo "SR-12 operator window recorded (container clock): $(tail -n 1 "$OPWIN")"

# ---- 5. API (G2) --------------------------------------------------------------------------------
step "5. start the API: console script, test profile, app URL only, pool size 1, $API_URL"
$RUN --dsns app env REVENUEOS_API_HOST=127.0.0.1 REVENUEOS_API_PORT="$API_PORT" REVENUEOS_DB_POOL_SIZE=1 \
  .venv/bin/revenueos-api >"$ART/api.log" 2>&1 &
api_pid=$!
ready=0
for _ in $(seq 1 120); do
  kill -0 "$api_pid" 2>/dev/null || { tail -n 20 "$ART/api.log" >&2; die "API exited during startup (log above)"; }
  if python3 -I -c "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('$API_URL/health/ready', timeout=2).status == 200 else 1)" 2>/dev/null; then
    ready=1; break
  fi
  sleep 0.5
done
((ready)) || { tail -n 20 "$ART/api.log" >&2; die "API not ready at $API_URL/health/ready after 60 s"; }
echo "API ready (pid $api_pid): $(python3 -I -c "import urllib.request; print(urllib.request.urlopen('$API_URL/health/ready', timeout=2).read().decode())")"

# ---- 6. QA suite, gate mode (G3) ----------------------------------------------------------------
step "6. QA suite in GATE MODE (probe roles for the run only; SRQ-1 exclusion file in force)"
rc=0
set +e
$RUN --dsns app,inspector,migration,relay,purge -- \
  env REVENUEOS_OPERATOR_WINDOWS_FILE="$OPWIN" tests/fixtures/create_probe_roles.sh --run -- \
  tests/fixtures/qa_gate_env.sh --seed-env "$SEED_ENV" --api-url "$API_URL" --api-log "$ART/api.log" --api-pid "$api_pid" -- \
  tests/.venv/bin/pytest tests --ignore=tests/failure_injection --ignore=tests/throwaway -rA -p no:cacheprovider \
    -o junit_suite_name=revenueos-s01-gate --junitxml="$JUNIT" 2>&1 | tee "$PYLOG"
suite_rc=${PIPESTATUS[0]}
set -e
echo "gate-s01: suite exit status $suite_rc"
((suite_rc == 0)) || rc=1

# ---- 7. stop the API ----------------------------------------------------------------------------
step "7. stop the API"
stop_api
echo "API stopped"

# ---- 8. superuser-use audit (S01-SEC-19, SR-12) -------------------------------------------------
step "8. S01-SEC-19 superuser-use audit of the gate connection log (operator windows: $(cut -d' ' -f1 "$OPWIN" | sort | uniq -c | tr -s ' ' | tr '\n' ',' | sed 's/,$//'))"
compose logs --no-color --no-log-prefix postgres >"$ART/postgres.log" 2>&1
.venv/bin/python -I infra/local/audit_pg_connections.py "$ART/postgres.log" --app-user revenueos_app \
  --operator-windows "$OPWIN" --operator-app-names psql || rc=1

# ---- 9. result check: exactly the SRQ-1 EXCLUDED ids, nothing skipped/failed --------------------
step "9. result check (EXCLUDED == tests/gate_exclusions.toml; 0 failed, 0 errors, 0 skipped)"
tests/.venv/bin/python -I tests/ci/check_gate_report.py s01 --junit "$JUNIT" --log "$PYLOG" \
  --exclusions tests/gate_exclusions.toml --report "$ART/gate-exclusions-report.txt" || rc=1

if ((rc)); then step "RESULT: FAIL (see $ART/)"; exit 1; fi
step "RESULT: PASS (gate stack left running for inspection; stop it with 'make gate-down')"
