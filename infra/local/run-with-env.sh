#!/usr/bin/env bash
# Revenue OS — run a command with the LOCAL stack's environment (ROS-001). Used by the Makefile.
#
#   infra/local/run-with-env.sh [--stack local|gate] [--db dev|test] [--profile local|test]
#                               [--inspector] [--] COMMAND [ARGS...]
#   infra/local/run-with-env.sh [--stack ...] compose [DOCKER COMPOSE ARGS...]
#
# Why a wrapper instead of `set -a; . infra/local/.env`:
#   * Allowlist, not source. The env file is PARSED (never executed) and only the keys below are
#     exported. POSTGRES_SUPERUSER / POSTGRES_SUPERUSER_PASSWORD are never exported to any command;
#     only `docker compose` reads them, from --env-file (A-13, S01-SEC-23). Inherited *DATABASE_URL
#     variables are unset first, so a stale DSN from the caller's shell can never leak into a run.
#   * DSNs are DERIVED (user, password, 127.0.0.1, port, database) instead of copied, so the same
#     .env serves the dev stack (port 55432) and the dedicated gate stack (port 55433).
#   * Loopback only, identifier and password charsets checked, REVENUEOS_ENV in the file must be
#     `local`. Anything else fails closed with exit 2 and a one-line reason (no secret values).
#
# Stacks:  local = project revenueos-local, docker-compose.yml only, host port POSTGRES_HOST_PORT.
#          gate  = project revenueos-gate, + docker-compose.gate.yml (H-SEC-10 logging, own volume
#                  revenueos_gate_pgdata), host port REVENUEOS_GATE_PG_PORT (default 55433).
# --db     dev -> REVENUEOS_DB (revenueos), test -> REVENUEOS_TEST_DB (revenueos_test). Sets the
#          "current" DSNs REVENUEOS_MIGRATION_DATABASE_URL (owner) and REVENUEOS_DATABASE_URL (app).
#          The *_TEST_* DSNs always point at the test database.
# --profile  value exported as REVENUEOS_ENV for the command (default local; never production here).
# --inspector  also export REVENUEOS_INSPECTOR_PASSWORD and REVENUEOS_INSPECTOR_DATABASE_URL (D-06).
set -euo pipefail

die() { echo "run-with-env: $*" >&2; exit 2; }

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

stack=local db=dev profile=local inspector=0
while (($#)); do
  case "$1" in
    --stack) stack="${2:?}"; shift 2 ;;
    --db) db="${2:?}"; shift 2 ;;
    --profile) profile="${2:?}"; shift 2 ;;
    --inspector) inspector=1; shift ;;
    --) shift; break ;;
    -*) die "unknown option $1" ;;
    *) break ;;
  esac
done
(($#)) || die "no command given"
case "$stack" in local|gate) ;; *) die "--stack must be local or gate" ;; esac
case "$db" in dev|test) ;; *) die "--db must be dev or test" ;; esac
case "$profile" in local|test) ;; *) die "--profile must be local or test (this wrapper never runs production)" ;; esac

BASE_COMPOSE="infra/local/docker-compose.yml"
GATE_COMPOSE="infra/local/docker-compose.gate.yml"
ENV_FILE="${REVENUEOS_COMPOSE_ENV_FILE:-infra/local/.env}"
[[ -f "$ENV_FILE" ]] || die "missing $ENV_FILE. Create it once with: cp infra/local/.env.example infra/local/.env"

ALLOWED_KEYS=(REVENUEOS_ENV POSTGRES_HOST_PORT REVENUEOS_GATE_PG_PORT
  REVENUEOS_OWNER_USER REVENUEOS_OWNER_PASSWORD REVENUEOS_APP_USER REVENUEOS_APP_PASSWORD
  REVENUEOS_DB REVENUEOS_TEST_DB REVENUEOS_INSPECTOR_PASSWORD)
declare -A cfg=()
while IFS= read -r line || [[ -n "$line" ]]; do
  [[ "$line" =~ ^[[:space:]]*(#|$) ]] && continue
  [[ "$line" =~ ^([A-Z][A-Z0-9_]*)=(.*)$ ]] || die "unparseable line in $ENV_FILE (expected KEY=VALUE)"
  key="${BASH_REMATCH[1]}" val="${BASH_REMATCH[2]}"
  for k in "${ALLOWED_KEYS[@]}"; do [[ "$k" == "$key" ]] && cfg[$key]="$val"; done
done < "$ENV_FILE"

need() { [[ -n "${cfg[$1]:-}" ]] || die "$1 is not set in $ENV_FILE (see infra/local/.env.example)"; }
for k in REVENUEOS_ENV POSTGRES_HOST_PORT REVENUEOS_OWNER_USER REVENUEOS_OWNER_PASSWORD \
         REVENUEOS_APP_USER REVENUEOS_APP_PASSWORD REVENUEOS_DB REVENUEOS_TEST_DB; do need "$k"; done
[[ "${cfg[REVENUEOS_ENV]}" == local ]] || die "REVENUEOS_ENV in $ENV_FILE must be 'local' (this stack is local-only)"
for k in REVENUEOS_OWNER_USER REVENUEOS_APP_USER REVENUEOS_DB REVENUEOS_TEST_DB; do
  [[ "${cfg[$k]}" =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || die "$k is not a safe identifier"
done
for k in REVENUEOS_OWNER_PASSWORD REVENUEOS_APP_PASSWORD REVENUEOS_INSPECTOR_PASSWORD; do
  [[ -z "${cfg[$k]:-}" || "${cfg[$k]}" =~ ^[A-Za-z0-9._~-]{12,128}$ ]] \
    || die "$k must match ^[A-Za-z0-9._~-]{12,128}\$ (URL-safe local placeholder)"
done
for u in "${cfg[REVENUEOS_OWNER_USER]}" "${cfg[REVENUEOS_APP_USER]}"; do
  case ",${REVENUEOS_FORBIDDEN_DB_USERS:-revenueos_local_superuser,postgres}," in
    *",$u,"*) die "role '$u' is a forbidden DB user (A-13)" ;;
  esac
done

if [[ "$stack" == gate ]]; then
  port="${cfg[REVENUEOS_GATE_PG_PORT]:-55433}"
  project=revenueos-gate
  compose_files=(-f "$BASE_COMPOSE" -f "$GATE_COMPOSE")
  export REVENUEOS_GATE_PG_PORT="$port"
else
  port="${cfg[POSTGRES_HOST_PORT]}"
  project=revenueos-local
  compose_files=(-f "$BASE_COMPOSE")
fi
[[ "$port" =~ ^[0-9]{4,5}$ ]] || die "database host port must be numeric"
if [[ "$stack" == gate && "$port" == "${cfg[POSTGRES_HOST_PORT]}" ]]; then
  die "gate port equals the dev port ${cfg[POSTGRES_HOST_PORT]}; set REVENUEOS_GATE_PG_PORT to a free port"
fi

# Clean slate: nothing DSN-like or superuser-like survives from the caller's environment.
while IFS= read -r var; do unset "$var"; done < <(compgen -e | grep -E '(DATABASE_URL|^POSTGRES_SUPERUSER|^PGPASSWORD$|^PGUSER$)' || true)

current_db="${cfg[REVENUEOS_DB]}"; [[ "$db" == test ]] && current_db="${cfg[REVENUEOS_TEST_DB]}"
dsn() { printf 'postgresql://%s:%s@127.0.0.1:%s/%s' "$1" "$2" "$port" "$3"; }
owner_u="${cfg[REVENUEOS_OWNER_USER]}" owner_p="${cfg[REVENUEOS_OWNER_PASSWORD]}"
app_u="${cfg[REVENUEOS_APP_USER]}" app_p="${cfg[REVENUEOS_APP_PASSWORD]}"

export REVENUEOS_ENV="$profile"
export COMPOSE_PROJECT_NAME="$project"
export REVENUEOS_STACK="$stack"
export REVENUEOS_PG_HOST_PORT="$port"
export REVENUEOS_COMPOSE_FILE="$BASE_COMPOSE"          # read by tests/fixtures/create_inspector_role.sh
export REVENUEOS_COMPOSE_ENV_FILE="$ENV_FILE"
export REVENUEOS_OWNER_USER="$owner_u" REVENUEOS_APP_USER="$app_u"
export REVENUEOS_DB="${cfg[REVENUEOS_DB]}" REVENUEOS_TEST_DB="${cfg[REVENUEOS_TEST_DB]}"
REVENUEOS_MIGRATION_DATABASE_URL="$(dsn "$owner_u" "$owner_p" "$current_db")"; export REVENUEOS_MIGRATION_DATABASE_URL
REVENUEOS_DATABASE_URL="$(dsn "$app_u" "$app_p" "$current_db")"; export REVENUEOS_DATABASE_URL
REVENUEOS_TEST_MIGRATION_DATABASE_URL="$(dsn "$owner_u" "$owner_p" "${cfg[REVENUEOS_TEST_DB]}")"; export REVENUEOS_TEST_MIGRATION_DATABASE_URL
REVENUEOS_TEST_DATABASE_URL="$(dsn "$app_u" "$app_p" "${cfg[REVENUEOS_TEST_DB]}")"; export REVENUEOS_TEST_DATABASE_URL
if ((inspector)); then
  need REVENUEOS_INSPECTOR_PASSWORD
  export REVENUEOS_INSPECTOR_PASSWORD="${cfg[REVENUEOS_INSPECTOR_PASSWORD]}"
  REVENUEOS_INSPECTOR_DATABASE_URL="$(dsn revenueos_qa_inspector "$REVENUEOS_INSPECTOR_PASSWORD" "${cfg[REVENUEOS_TEST_DB]}")"; export REVENUEOS_INSPECTOR_DATABASE_URL
fi

if [[ "$1" == compose ]]; then
  shift
  command -v docker >/dev/null || die "docker not found (prerequisite: Docker Engine + Compose v2)"
  exec docker compose "${compose_files[@]}" --env-file "$ENV_FILE" "$@"
fi
exec "$@"
