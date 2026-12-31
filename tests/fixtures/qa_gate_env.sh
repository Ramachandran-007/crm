#!/usr/bin/env bash
# Revenue OS: export the QA suite's hook variables for a GATE run and exec a command (QA-owned).
#
# Replaces the per-session scratch wrapper used for TEST_PLAN §9 R21/R22, so a reviewer can reproduce a
# gate run with committed tooling. Run it INSIDE an environment that already holds the role-named DSNs and
# REVENUEOS_ENV (infra/local/run-with-env.sh --db test --profile test --dsns ..., or fi_stack.sh run):
#
#   tests/fixtures/qa_gate_env.sh --seed-env FILE --api-url URL --api-log FILE --api-pid PID \
#       [--faulty-url URL] [--no-seed-cmd] -- CMD...
#
# Exports (none is a secret except the tokens, which live only in this process environment and are never
# written to disk or printed):
#   tenant ids from --seed-env (revenueos-seed output);
#   REVENUEOS_TOKEN_TENANT_A/_B/_A_NO_CREATE, REVENUEOS_SYNTHETIC_SIGNING_KEY_FILE and the token identity /
#     skew / lifetime, freshly minted by `revenueos-dev-token env` (local/test only; tokens live <= 15 min,
#     so they are minted here, right before CMD; a pytest run that takes longer renews them between two
#     tests by the same command: tests/revenueos_tokens.py);
#   REVENUEOS_API_URL, REVENUEOS_FAULTY_API_URL (optional), REVENUEOS_API_LOG_FILE, REVENUEOS_API_PID,
#   REVENUEOS_DB_POOL_SIZE=1, REVENUEOS_API_RUN_CMD, REVENUEOS_API_BOOT_PASSTHROUGH=REVENUEOS_MIGRATION_DB_ROLE,
#   REVENUEOS_FAULT_MODULE, REVENUEOS_SEED_CMD (unless --no-seed-cmd), REVENUEOS_REQUIRE_IMPLEMENTATION=1.
# Refuses (exit 2) unless REVENUEOS_ENV is local or test and every URL is loopback.
set -euo pipefail

die() { echo "qa_gate_env: $*" >&2; exit 2; }
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

seed_env="" api_url="" api_log="" api_pid="" faulty_url="" seed_cmd=1
while (($#)); do
  case "$1" in
    --seed-env) seed_env="${2:?}"; shift 2 ;;
    --api-url) api_url="${2:?}"; shift 2 ;;
    --api-log) api_log="${2:?}"; shift 2 ;;
    --api-pid) api_pid="${2:?}"; shift 2 ;;
    --faulty-url) faulty_url="${2:?}"; shift 2 ;;
    --no-seed-cmd) seed_cmd=0; shift ;;
    --) shift; break ;;
    *) die "unknown option $1" ;;
  esac
done
(($#)) || die "no command given"
case "${REVENUEOS_ENV:-}" in local|test) ;; *) die "REVENUEOS_ENV must be local or test" ;; esac
[[ -f "$seed_env" ]] || die "--seed-env file missing"
[[ -n "$api_url" && -n "$api_log" && "$api_pid" =~ ^[0-9]+$ ]] || die "--api-url, --api-log and a numeric --api-pid are required"
for u in "$api_url" ${faulty_url:+"$faulty_url"}; do
  [[ "$u" =~ ^http://(127\.0\.0\.1|localhost):[0-9]+$ ]] || die "URLs must be http://127.0.0.1:<port>"
done

set -a
# shellcheck disable=SC1090
. "$seed_env"
set +a
tokens="$("$ROOT/.venv/bin/revenueos-dev-token" env --seed-env-file "$seed_env")" || die "revenueos-dev-token env failed"
while IFS= read -r line; do
  [[ "$line" =~ ^(REVENUEOS_[A-Z0-9_]+)=(.*)$ ]] || continue
  export "${BASH_REMATCH[1]}=${BASH_REMATCH[2]}"
done <<<"$tokens"
unset tokens
[[ -n "${REVENUEOS_TOKEN_TENANT_A:-}" && -n "${REVENUEOS_TOKEN_TENANT_B:-}" ]] || die "no tenant tokens minted"

export REVENUEOS_API_URL="$api_url" REVENUEOS_API_LOG_FILE="$api_log" REVENUEOS_API_PID="$api_pid"
[[ -n "$faulty_url" ]] && export REVENUEOS_FAULTY_API_URL="$faulty_url"
export REVENUEOS_DB_POOL_SIZE=1
export REVENUEOS_API_RUN_CMD="$ROOT/.venv/bin/revenueos-api"
export REVENUEOS_API_BOOT_PASSTHROUGH=REVENUEOS_MIGRATION_DB_ROLE
export REVENUEOS_FAULT_MODULE=revenueos_api.fault_inject
((seed_cmd)) && export REVENUEOS_SEED_CMD="$ROOT/.venv/bin/revenueos-seed"
export REVENUEOS_REQUIRE_IMPLEMENTATION=1
exec "$@"
