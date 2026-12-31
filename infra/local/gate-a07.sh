#!/usr/bin/env bash
# Revenue OS — A-07 gate harness on a DEDICATED, EPHEMERAL database (ROS-001).
# Run order: docs/architecture/A07_RLS_DESIGN.md §8.2; rows: docs/security/S01_SECURITY_TEST_LIST.md §4.1.
#
#   make gate-a07                     # == infra/local/gate-a07.sh
#
# Steps
#   1  fresh gate PostgreSQL: compose project `revenueos-gate`, tmpfs data (docker-compose.gate.yml),
#      port REVENUEOS_GATE_PG_PORT (25433), connection logging on. `down` first, so the cluster is
#      initialised from blank every run. Never touches the developer stack or its volume.
#   2  S01-SEC-16 (1)(2): no inspector and no non-superuser BYPASSRLS role before migrations
#   3  before-migration of s02-, s03- and s04-operator.sh (superuser over the container Unix socket only), migrate
#      from blank (revenueos-migrate downgrade base; upgrade head) as the owner, after-migration of the same three
#   4  S01-SEC-16 (1)(2) again, after migrations
#   5  seed synthetic tenants (revenueos-seed) as the owner -> infra/local/.state/gate-seed.env
#   6  provision the inspector: tests/fixtures/create_inspector_role.sh (Q-61 (ADR-Q2) operator step,
#      superuser over the container Unix socket only, AFTER the last migration)
#   7  S01-SEC-16 (3): exactly revenueos_qa_inspector has BYPASSRLS
#   8  S01-SEC-16 (4): no inspector provisioning in migrations, db/init, apps/api, apps/workers/src, packages/{orchestrator,usage,policy,agents}/src or Dockerfiles
#   9  API (if runnable): synthetic tokens; start `revenueos-api` (its console script, H-SEC-1) with
#      ONLY the app URL, REVENUEOS_DB_POOL_SIZE=1; preload one accepted POST per tenant
#  10  tests/security/test_rls.py -m a07_gate (S01-SEC-01..08); gate mode when the API runs
#  11  stop the API
#  12  S01-SEC-19 superuser-use audit of the gate connection log, incl. SR-12: every [local] superuser
#      (operator) session must fall in container init or the step-6 window recorded from the container
#      clock in build/gate-a07/operator-windows.txt, with application_name psql
#
# Every command gets only the URLs it needs (infra/local/run-with-env.sh --dsns): migrate/seed get
# the migration URL, the API only the app URL, the QA suite the app + inspector URLs.
#
# Exit codes: 0 PASS (e2e complete: every A-07 row passed, 0 skipped/errors, clean audit)
#             1 FAIL (a step or a row failed)
#             3 NOT E2E-COMPLETE (the API is not runnable yet: DB-level steps ran and are reported,
#               S01-SEC-08 and the API-created non-vacuity rows could not run). Never reported as PASS.
# Outputs (git-ignored): build/gate-a07/*.log|xml, infra/local/.state/gate-*.env (mode 600).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

RUN="infra/local/run-with-env.sh --stack gate --db test --profile test"
ART=build/gate-a07
STATE=infra/local/.state
. infra/local/test-ports.sh
API_PORT="${REVENUEOS_GATE_API_PORT:-$GATE_API_PORT}"
API_URL="http://127.0.0.1:${API_PORT}"
mkdir -p "$ART" "$STATE"
chmod 700 "$STATE"

OPWIN="$ART/operator-windows.txt"
printf '' >"$OPWIN"   # fresh per run

die() { echo "gate-a07: FAIL: $*" >&2; exit 1; }
step() { printf '\n== gate-a07 [%s] %s\n' "$(date -u +%H:%M:%SZ)" "$*"; }
compose() { $RUN compose "$@"; }
# The postgres CONTAINER's UTC clock (the clock its log uses), so SR-12 windows cannot be skewed.
container_now() { compose exec -T postgres date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }

# ---- prerequisites (fail loudly) ----------------------------------------------------------------
step "0. prerequisites"
command -v docker >/dev/null || die "docker not found"
docker info >/dev/null 2>&1 || die "docker daemon not reachable"
[[ -x .venv/bin/revenueos-migrate && -x .venv/bin/revenueos-seed ]] || die "root .venv incomplete: run 'make bootstrap'"
[[ -x tests/.venv/bin/pytest ]] || die "tests/.venv missing: run 'make bootstrap'"
[[ -x tests/fixtures/create_inspector_role.sh ]] || die "tests/fixtures/create_inspector_role.sh missing or not executable"
[[ -f tests/security/test_rls.py ]] || die "tests/security/test_rls.py missing"

api_state=absent api_reason=""
if [[ ! -f apps/api/pyproject.toml ]]; then
  api_reason="apps/api/pyproject.toml does not exist"
elif [[ ! -x .venv/bin/revenueos-api ]]; then
  api_reason="revenueos-api console script not installed (make bootstrap after apps/api lands)"
elif ! .venv/bin/python -I -c "import revenueos_api.cli" 2>"$ART/api-import.err"; then
  api_reason="revenueos_api.cli not importable: $(tail -n 1 "$ART/api-import.err")"
elif [[ ! -x .venv/bin/revenueos-dev-token ]]; then
  api_reason="revenueos-dev-token (synthetic token CLI) not installed"
else
  api_state=present
fi
echo "API: $api_state${api_reason:+ ($api_reason)}"

# ---- 1. fresh gate database ---------------------------------------------------------------------
step "1. fresh gate PostgreSQL (project revenueos-gate, tmpfs data, connection logging)"
compose down --remove-orphans >/dev/null 2>&1 || true   # tmpfs: data is discarded with the container
compose up -d --wait --wait-timeout 180 postgres
compose ps postgres

# Runs as the APP role over TCP inside the container (never the superuser); it can read pg_roles.
# The password travels via the environment (`-e PGPASSWORD` without a value), never argv.
app_sql() {
  $RUN --dsns app bash -c '
    pw="${REVENUEOS_APP_DATABASE_URL#postgresql://*:}"; pw="${pw%%@*}"
    PGPASSWORD="$pw" exec docker compose -f infra/local/docker-compose.yml -f infra/local/docker-compose.gate.yml \
      --env-file "$REVENUEOS_COMPOSE_ENV_FILE" exec -T -e PGPASSWORD postgres psql -X -A -t -v ON_ERROR_STOP=1 -h 127.0.0.1 -U "$REVENUEOS_APP_USER" -d "$REVENUEOS_TEST_DB" -c "$1"' _ "$1"
}
roles_check() { # $1 expected inspector count, $2 expected non-superuser BYPASSRLS roles, $3 label
  local insp bypass
  insp="$(app_sql "SELECT count(*) FROM pg_roles WHERE rolname = 'revenueos_qa_inspector'")"
  bypass="$(app_sql "SELECT coalesce(string_agg(rolname, ',' ORDER BY rolname), '') FROM pg_roles WHERE rolbypassrls AND NOT rolsuper")"
  echo "S01-SEC-16 [$3]: inspector roles=$insp (want $1); non-superuser BYPASSRLS roles='${bypass}' (want '$2')"
  [[ "$insp" == "$1" && "$bypass" == "$2" ]] || die "S01-SEC-16 role check failed at: $3"
}

step "2. S01-SEC-16 (1)(2): roles on a blank cluster, before migrations"
roles_check 0 "" "blank cluster"

# An operator step with its SR-12 window (container clock). $1 = label, $2 = script (s02-, s03- or s04-operator), $3 = step.
operator() {
  local t0; t0="$(container_now)"
  $RUN --dsns "$2" "infra/local/$2.sh" "$3"
  echo "$1 $t0 $(container_now)" >>"$OPWIN"
}

# ---- 3. migrate from blank (owner) --------------------------------------------------------------
step "3. S02, S03 and S04 roles, migrate from blank as the owner (H-SEC-2 REVENUEOS_MIGRATE_CMD), purge grant, role catalog"
operator s02-step-a s02-operator before-migration
operator s03-before s03-operator before-migration
operator s04-before s04-operator before-migration
$RUN --dsns migration .venv/bin/revenueos-migrate downgrade base
$RUN --dsns migration .venv/bin/revenueos-migrate upgrade head
$RUN --dsns migration .venv/bin/revenueos-migrate current
operator s02-step-b s02-operator after-migration
operator s03-after s03-operator after-migration
operator s04-after s04-operator after-migration

step "4. S01-SEC-16 (1)(2): migrations created no inspector and no BYPASSRLS role"
roles_check 0 "" "after migrations"

# ---- 5. seed (owner) ----------------------------------------------------------------------------
step "5. seed synthetic tenants (H-SEC-2 REVENUEOS_SEED_CMD)"
$RUN --dsns migration .venv/bin/revenueos-seed --env-file "$STATE/gate-seed.env" >/dev/null
set -a; # shellcheck disable=SC1091
. "$STATE/gate-seed.env"; set +a
: "${REVENUEOS_TENANT_A_ID:?seed did not write REVENUEOS_TENANT_A_ID}" "${REVENUEOS_TENANT_B_ID:?seed did not write REVENUEOS_TENANT_B_ID}"
echo "seed ids: $STATE/gate-seed.env (A=$REVENUEOS_TENANT_A_ID B=$REVENUEOS_TENANT_B_ID)"

# ---- 6. inspector (Q-61 (ADR-Q2)) ----------------------------------------------------------------------
step "6. provision the D-06 inspector (Q-61 (ADR-Q2) operator step; after the last migration)"
op_start="$(container_now)"
$RUN --dsns inspector tests/fixtures/create_inspector_role.sh
echo "inspector $op_start $(container_now)" >>"$OPWIN"
echo "SR-12 operator window recorded (container clock): $(tail -n 1 "$OPWIN")"

step "7. S01-SEC-16 (3): exactly the inspector has BYPASSRLS"
roles_check 1 "revenueos_qa_inspector" "after inspector provisioning"

step "8. S01-SEC-16 (4): no inspector provisioning in migrations, db/init, apps/api, apps/workers/src, packages/{orchestrator,usage,policy,agents}/src or a Dockerfile"
scan_paths=(packages/persistence/src/revenueos_persistence/migrations infra/local/db/init)
[[ -d apps/api ]] && scan_paths+=(apps/api)
# Since S02. Source only: the workers' test kit reads results as the inspector on its own throwaway stack.
[[ -d apps/workers/src ]] && scan_paths+=(apps/workers/src)
for package in orchestrator usage policy agents; do
  [[ -d packages/$package/src ]] && scan_paths+=("packages/$package/src")
done
mapfile -t dockerfiles < <(git ls-files --cached --others --exclude-standard -- ':(glob)**/Dockerfile*')
hits="$(grep -rniE --exclude-dir=__pycache__ --exclude-dir=.pytest_cache 'provision_inspector|revenueos_qa_inspector' \
  "${scan_paths[@]}" "${dockerfiles[@]}" 2>/dev/null || true)"
[[ -z "$hits" ]] || { echo "$hits" | cut -d: -f1,2; die "S01-SEC-16 (4): inspector reference found (file:line above)"; }
echo "S01-SEC-16 (4): 0 matches in ${scan_paths[*]} ${dockerfiles[*]:-}"

rc=0
qa_common=(REVENUEOS_TENANT_A_ID="$REVENUEOS_TENANT_A_ID" REVENUEOS_TENANT_B_ID="$REVENUEOS_TENANT_B_ID")
api_pid=""
cleanup() { if [[ -n "$api_pid" ]] && kill -0 "$api_pid" 2>/dev/null; then kill "$api_pid"; wait "$api_pid" 2>/dev/null || true; fi; }
trap cleanup EXIT

if [[ "$api_state" == present ]]; then
  # ---- 9. API -----------------------------------------------------------------------------------
  step "9a. synthetic tokens for the seeded tenants (revenueos-dev-token; local/test only)"
  ( umask 077; $RUN .venv/bin/revenueos-dev-token env --seed-env-file "$STATE/gate-seed.env" >"$STATE/gate-tokens.env" ) \
    || die "revenueos-dev-token env failed (see stderr above)"
  set -a; # shellcheck disable=SC1091
  . "$STATE/gate-tokens.env"; set +a
  [[ -n "${REVENUEOS_TOKEN_TENANT_A:-}" && -n "${REVENUEOS_TOKEN_TENANT_B:-}" ]] \
    || die "revenueos-dev-token env did not print REVENUEOS_TOKEN_TENANT_A/_B"
  echo "tokens: $(grep -c '^REVENUEOS_TOKEN_' "$STATE/gate-tokens.env") KEY=VALUE line(s) in $STATE/gate-tokens.env (mode 600; values not printed)"

  step "9b. start the API with its console script (H-SEC-1), app URL only, pool size 1, on $API_URL"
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

  step "9c. preload: one accepted POST /v1/goals per tenant (S01-SEC-02 non-vacuity rows come from the API)"
  REVENUEOS_API_URL="$API_URL" .venv/bin/python -I infra/local/gate_preload.py || die "preload POSTs were not all 202"

  step "10. A-07 rows S01-SEC-01..08 in GATE MODE (REVENUEOS_REQUIRE_IMPLEMENTATION=1)"
  $RUN --dsns app,inspector env "${qa_common[@]}" REVENUEOS_REQUIRE_IMPLEMENTATION=1 REVENUEOS_DB_POOL_SIZE=1 \
      REVENUEOS_API_URL="$API_URL" \
      REVENUEOS_TOKEN_TENANT_A="$REVENUEOS_TOKEN_TENANT_A" REVENUEOS_TOKEN_TENANT_B="$REVENUEOS_TOKEN_TENANT_B" \
    tests/.venv/bin/pytest tests/security/test_rls.py -m a07_gate -rA -p no:cacheprovider \
      --junitxml="$ART/a07-junit.xml" 2>&1 | tee "$ART/a07-pytest.log" || rc=1
  if grep -Eq '[0-9]+ (skipped|errors?)' <(tail -n 3 "$ART/a07-pytest.log"); then
    echo "gate-a07: skipped or errored rows present: NOT a pass" >&2; rc=1
  fi

  step "11. stop the API"
  cleanup; api_pid=""
else
  step "9. API: NOT RUNNABLE ($api_reason). S01-SEC-08 and the API-created non-vacuity rows cannot run."
  step "10. A-07 rows S01-SEC-01..08, DB layer only (NOT gate mode; recorded, never counted as a pass)"
  $RUN --dsns app,inspector env "${qa_common[@]}" \
    tests/.venv/bin/pytest tests/security/test_rls.py -m a07_gate -rA -p no:cacheprovider \
      --junitxml="$ART/a07-junit.xml" 2>&1 | tee "$ART/a07-pytest.log" || true
  step "11. (no API to stop)"
fi

# ---- 12. superuser-use audit (S01-SEC-19) -------------------------------------------------------
step "12. S01-SEC-19 superuser-use audit of the gate connection log"
compose logs --no-color --no-log-prefix postgres >"$ART/postgres.log" 2>&1
.venv/bin/python -I infra/local/audit_pg_connections.py "$ART/postgres.log" --app-user revenueos_app \
  --operator-windows "$OPWIN" --operator-app-names psql || rc=1

if ((rc)); then step "RESULT: FAIL (see $ART/)"; exit 1; fi
if [[ "$api_state" != present ]]; then
  step "RESULT: NOT E2E-COMPLETE: API not runnable ($api_reason). DB preparation steps 1-8 and the audit ran; see $ART/a07-pytest.log for the row outcomes. Re-run 'make gate-a07' once apps/api is runnable."
  exit 3
fi
step "RESULT: PASS (record the command and this output in docs/evidence/S01_GATE.md)"
