#!/usr/bin/env bash
# Revenue OS — A-07 gate run on a DEDICATED database (ROS-001; A07_RLS_DESIGN §8.2; S01_TEST_PLAN §7.1a).
#
# Invoked by `make gate-a07` / `make gate-a07-db` through infra/local/run-with-env.sh
# (--stack gate --db test --profile test --inspector). Never run against the developer stack:
# it refuses unless REVENUEOS_STACK=gate (project revenueos-gate, volume revenueos_gate_pgdata,
# port 55433, connection logging on).
#
#   gate-a07.sh db-only   steps 1-8: fresh gate DB -> roles check -> migrate from blank -> roles
#                         check -> seed -> inspector -> roles check. Prints "NOT A GATE RUN".
#   gate-a07.sh full      steps 1-8 (+5b tokens), then: API (H-SEC-1, pool size 1) -> preload ->
#                         QA A-07 rows in gate mode (REVENUEOS_REQUIRE_IMPLEMENTATION=1) ->
#                         CI checks -> stop API -> superuser-use audit of the connection log.
#
# A PASS needs exit 0 from this script: 0 failed / 0 errors / 0 skipped A-07 rows, and a clean audit.
# Outputs (git-ignored): tests/artifacts/a07-*.{log,xml}; seed ids in infra/local/.state/gate-seed.env.
#
# Fresh volume rule: S01-SEC-16 needs roles checked on a database initialised from blank, so the
# script refuses if the gate volume already exists. It never deletes volumes; the operator does:
#   make gate-down && docker volume rm revenueos_gate_pgdata
set -euo pipefail

mode="${1:-full}"
case "$mode" in full|db-only) ;; *) echo "usage: gate-a07.sh full|db-only" >&2; exit 2 ;; esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

die() { echo "gate-a07: FAIL: $*" >&2; exit 1; }
blocked() { echo "gate-a07: BLOCKED: $*" >&2; exit 3; }
step() { printf '\n== gate-a07 [%s] %s\n' "$(date -u +%H:%M:%SZ)" "$*"; }

[[ "${REVENUEOS_STACK:-}" == gate ]] || die "must run through run-with-env.sh --stack gate (dedicated DB only)"
[[ "${REVENUEOS_ENV:-}" == test ]] || die "REVENUEOS_ENV must be test"
: "${REVENUEOS_INSPECTOR_DATABASE_URL:?}" "${REVENUEOS_TEST_DATABASE_URL:?}" "${REVENUEOS_TEST_MIGRATION_DATABASE_URL:?}"

GATE_VOLUME=revenueos_gate_pgdata
ART=tests/artifacts
STATE=infra/local/.state
API_PORT="${REVENUEOS_GATE_API_PORT:-58000}"
API_URL="http://127.0.0.1:${API_PORT}"
mkdir -p "$ART" "$STATE"

compose() { docker compose -f infra/local/docker-compose.yml -f infra/local/docker-compose.gate.yml \
  --env-file "$REVENUEOS_COMPOSE_ENV_FILE" "$@"; }

# ---- prerequisites (fail loudly) ---------------------------------------------------------------
step "prerequisites"
command -v docker >/dev/null || die "docker not found"
command -v uv >/dev/null || die "uv not found"
[[ -x .venv/bin/revenueos-migrate && -x .venv/bin/revenueos-seed ]] || die "root .venv incomplete: run 'make bootstrap'"
[[ -x tests/.venv/bin/pytest ]] || die "tests/.venv missing: run 'make bootstrap'"
[[ -x tests/fixtures/create_inspector_role.sh ]] || die "tests/fixtures/create_inspector_role.sh missing or not executable"
if [[ "$mode" == full ]]; then
  [[ -f apps/api/pyproject.toml ]] || blocked "apps/api (revenueos-api, H-SEC-1) does not exist yet"
  [[ -x .venv/bin/revenueos-api ]] || blocked "revenueos-api console script not installed (run 'make bootstrap' after apps/api lands)"
  .venv/bin/python -I -c "import revenueos_api.cli" 2>/dev/null \
    || blocked "revenueos_api.cli is not importable yet (apps/api run command H-SEC-1 not implemented)"
  [[ -x .venv/bin/revenueos-dev-token ]] || blocked "revenueos-dev-token (synthetic token CLI, apps/api) not installed"
fi
if docker volume inspect "$GATE_VOLUME" >/dev/null 2>&1; then
  die "volume $GATE_VOLUME already exists; a gate run needs a database initialised from blank (S01-SEC-16). \
Remove it yourself: make gate-down && docker volume rm $GATE_VOLUME"
fi

# ---- 1. fresh gate database --------------------------------------------------------------------
step "1. start dedicated gate PostgreSQL (project ${COMPOSE_PROJECT_NAME}, port ${REVENUEOS_PG_HOST_PORT})"
compose up -d --wait --wait-timeout 180 postgres

# Runs as the APP role over TCP inside the container (never the superuser): it can read pg_roles.
# The password goes through the environment (`-e PGPASSWORD` without a value), never argv.
app_sql() {
  local pw="${REVENUEOS_TEST_DATABASE_URL#postgresql://*:}"; pw="${pw%%@*}"
  PGPASSWORD="$pw" compose exec -T -e PGPASSWORD postgres \
    psql -X -A -t -v ON_ERROR_STOP=1 -h 127.0.0.1 -U "$REVENUEOS_APP_USER" -d "$REVENUEOS_TEST_DB" -c "$1"
}
roles_check() { # $1 = expected inspector count, $2 = expected non-superuser BYPASSRLS role list
  local insp bypass
  insp="$(app_sql "SELECT count(*) FROM pg_roles WHERE rolname = 'revenueos_qa_inspector'")"
  bypass="$(app_sql "SELECT coalesce(string_agg(rolname, ',' ORDER BY rolname), '') FROM pg_roles WHERE rolbypassrls AND NOT rolsuper")"
  echo "S01-SEC-16 [$3]: inspector roles=$insp (want $1); non-superuser BYPASSRLS roles='${bypass}' (want '$2')"
  [[ "$insp" == "$1" && "$bypass" == "$2" ]] || die "S01-SEC-16 role check failed at: $3"
}

step "2. S01-SEC-16 (1)(2): roles from blank, before migrations"
roles_check 0 "" "fresh volume"

# ---- 3. migrate from blank (owner) -------------------------------------------------------------
step "3. migrate from blank as ${REVENUEOS_OWNER_USER} (H-SEC-2)"
REVENUEOS_MIGRATION_DATABASE_URL="$REVENUEOS_TEST_MIGRATION_DATABASE_URL" uv run --locked --no-sync revenueos-migrate downgrade base
REVENUEOS_MIGRATION_DATABASE_URL="$REVENUEOS_TEST_MIGRATION_DATABASE_URL" uv run --locked --no-sync revenueos-migrate upgrade head
REVENUEOS_MIGRATION_DATABASE_URL="$REVENUEOS_TEST_MIGRATION_DATABASE_URL" uv run --locked --no-sync revenueos-migrate current

step "4. S01-SEC-16 (1)(2): migrations created no inspector and no BYPASSRLS role"
roles_check 0 "" "after migrations"

# ---- 5. seed (owner) ---------------------------------------------------------------------------
step "5. seed synthetic tenants (H-SEC-2 REVENUEOS_SEED_CMD)"
REVENUEOS_MIGRATION_DATABASE_URL="$REVENUEOS_TEST_MIGRATION_DATABASE_URL" \
  uv run --locked --no-sync revenueos-seed --env-file "$STATE/gate-seed.env" >/dev/null
set -a; # shellcheck disable=SC1091
. "$STATE/gate-seed.env"; set +a
: "${REVENUEOS_TENANT_A_ID:?seed did not write REVENUEOS_TENANT_A_ID}" "${REVENUEOS_TENANT_B_ID:?seed did not write REVENUEOS_TENANT_B_ID}"

if [[ "$mode" == full ]]; then
  step "5b. mint synthetic tokens for the seeded tenants (apps/api revenueos-dev-token; local/test only)"
  ( umask 077; uv run --locked --no-sync --project apps/api revenueos-dev-token env \
      --seed-env-file "$STATE/gate-seed.env" >"$STATE/gate-tokens.env" ) \
    || blocked "revenueos-dev-token env failed (see stderr above)"
  set -a; # shellcheck disable=SC1091
  . "$STATE/gate-tokens.env"; set +a
  [[ -n "${REVENUEOS_TOKEN_TENANT_A:-}" && -n "${REVENUEOS_TOKEN_TENANT_B:-}" ]] \
    || blocked "revenueos-dev-token env did not print REVENUEOS_TOKEN_TENANT_A/_B"
  echo "tokens: $(grep -c '^REVENUEOS_TOKEN_' "$STATE/gate-tokens.env") KEY=VALUE line(s) in $STATE/gate-tokens.env (mode 600; values not printed)"
fi

# ---- 6. inspector (superuser over the container Unix socket only; ADR-Q2) ----------------------
step "6. provision the D-06 inspector (after the last migration)"
tests/fixtures/create_inspector_role.sh

step "7. S01-SEC-16 (3): exactly the inspector has BYPASSRLS"
roles_check 1 "revenueos_qa_inspector" "after inspector provisioning"

step "8. S01-SEC-16 (4): no inspector provisioning in migrations, db/init, the API package or a Dockerfile"
scan_paths=(packages/persistence/src/revenueos_persistence/migrations infra/local/db/init)
[[ -d apps/api ]] && scan_paths+=(apps/api)
mapfile -t dockerfiles < <(git ls-files --cached --others --exclude-standard -- ':(glob)**/Dockerfile*')
hits="$(grep -rniE 'provision_inspector|revenueos_qa_inspector' "${scan_paths[@]}" "${dockerfiles[@]}" 2>/dev/null || true)"
[[ -z "$hits" ]] || { echo "$hits" | cut -d: -f1,2; die "S01-SEC-16 (4): inspector reference found (file:line above)"; }
echo "S01-SEC-16 (4): 0 matches in ${scan_paths[*]} ${dockerfiles[*]:-}"

if [[ "$mode" == db-only ]]; then
  step "DB prepared. NOT A GATE RUN (no API, no QA rows, no audit)."
  echo "Seed ids: $STATE/gate-seed.env. Gate DSNs: infra/local/run-with-env.sh --stack gate --db test --inspector env"
  exit 0
fi

# ---- 9. API (H-SEC-1) --------------------------------------------------------------------------
step "9. start the API with its run command (pool size 1, H-SEC-5) on ${API_URL}"
api_pid=""
cleanup() { if [[ -n "$api_pid" ]] && kill -0 "$api_pid" 2>/dev/null; then kill "$api_pid"; wait "$api_pid" 2>/dev/null || true; fi; }
trap cleanup EXIT
env -u REVENUEOS_INSPECTOR_DATABASE_URL -u REVENUEOS_INSPECTOR_PASSWORD \
    -u REVENUEOS_MIGRATION_DATABASE_URL -u REVENUEOS_TEST_MIGRATION_DATABASE_URL \
    REVENUEOS_DATABASE_URL="$REVENUEOS_TEST_DATABASE_URL" REVENUEOS_API_HOST=127.0.0.1 \
    REVENUEOS_API_PORT="$API_PORT" REVENUEOS_DB_POOL_SIZE=1 \
    uv run --locked --no-sync --project apps/api revenueos-api >"$ART/a07-api.log" 2>&1 &
api_pid=$!
for _ in $(seq 1 120); do
  kill -0 "$api_pid" 2>/dev/null || { tail -n 20 "$ART/a07-api.log" >&2; die "API exited during startup (log above)"; }
  python3 -I -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('$API_URL/health/ready', timeout=2).status == 200 else 1)" \
    2>/dev/null && break
  sleep 0.5
done
python3 -I -c "import urllib.request; urllib.request.urlopen('$API_URL/health/ready', timeout=2)" \
  || die "API not ready at $API_URL/health/ready after 60 s"

step "9b. preload: one accepted POST /v1/goals per tenant (S01-SEC-02 non-vacuity rows come from the API)"
REVENUEOS_API_URL="$API_URL" python3 -I infra/local/gate_preload.py || die "preload POSTs were not all 202"

# ---- 10. QA rows in gate mode ------------------------------------------------------------------
step "10. A-07 rows (S01-SEC-01..08), gate mode: 0 failed, 0 errors, 0 skipped required"
rc=0
qa_env=(env -u REVENUEOS_MIGRATION_DATABASE_URL -u REVENUEOS_TEST_MIGRATION_DATABASE_URL -u REVENUEOS_DATABASE_URL
        REVENUEOS_REQUIRE_IMPLEMENTATION=1 REVENUEOS_DB_POOL_SIZE=1 REVENUEOS_API_URL="$API_URL")
"${qa_env[@]}" tests/.venv/bin/pytest tests/security/test_rls.py -m a07_gate -rA \
  --junitxml="$ART/a07-junit.xml" 2>&1 | tee "$ART/a07-pytest.log" || rc=1
if grep -Eq '[0-9]+ (skipped|error)' <(tail -n 3 "$ART/a07-pytest.log"); then
  echo "gate-a07: skipped or errored rows present: NOT a pass" >&2; rc=1
fi
step "11. CI rows S01-SEC-18/21/23"
# As in S01_TEST_PLAN §7.1a: these rows run WITHOUT gate mode (their subprocess self-tests inherit env).
env -u REVENUEOS_MIGRATION_DATABASE_URL -u REVENUEOS_TEST_MIGRATION_DATABASE_URL -u REVENUEOS_DATABASE_URL \
  tests/.venv/bin/pytest tests/ci tests/security/test_superuser_guard.py -rA \
  --junitxml="$ART/a07-ci-junit.xml" 2>&1 | tee "$ART/a07-ci-pytest.log" || rc=1

step "12. stop the API"
cleanup; api_pid=""

# ---- 13. superuser-use audit (S01-SEC-19) ------------------------------------------------------
step "13. S01-SEC-19 superuser-use audit of the gate connection log"
compose logs --no-color --no-log-prefix postgres >"$ART/a07-postgres.log" 2>&1
python3 -I infra/local/audit_pg_connections.py "$ART/a07-postgres.log" --app-user "$REVENUEOS_APP_USER" || rc=1

if ((rc)); then step "RESULT: FAIL (see $ART/a07-*.log)"; exit 1; fi
step "RESULT: PASS (record command + output in docs/evidence/S01_GATE.md)"
