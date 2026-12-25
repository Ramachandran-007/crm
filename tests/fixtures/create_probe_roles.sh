#!/usr/bin/env bash
# Revenue OS: provision the Q-65 (ADR-Q6) "transitive membership" probe roles for the S01 boot matrix
# (S01-SEC-20(e)), under Q-84 (PROBE-01) (S01-ratified §8.4).
#
# TEST FIXTURE ONLY. Extension of the Q-61 (ADR-Q2) operator step (S01-ratified §8), Q-84 rules:
#   * every probe role name starts with `probe_` (^probe_[a-z0-9_]+$);
#   * probe roles exist only for the `revenueos_test` database (CONNECT there only);
#   * they are dropped in teardown: `--run -- CMD` creates them, runs CMD and ALWAYS drops them
#     (bash EXIT trap, so the drop runs even when CMD fails), then verifies that
#     `count(*) FROM pg_roles WHERE rolname LIKE 'probe\_%'` is 0;
#   * never part of the migration set, infra/local/db/init, the API package or a Dockerfile
#     (S01-SEC-82(6), S01-SEC-83);
#   * run by the operator, OUTSIDE the test process, through `docker compose exec -T postgres psql`
#     over the container's Unix socket (host "[local]"). The tests never connect as the superuser
#     and never connect as these roles either (only the API subprocess under test does);
#   * run AFTER create_inspector_role.sh (the probe hangs off revenueos_qa_inspector).
#
# Creates exactly (local/test cluster only):
#   probe_mid     NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION
#                 member of revenueos_qa_inspector (a BYPASSRLS role)
#   probe_member  LOGIN   NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION
#                 member of probe_mid; password = the inspector's;
#                 CONNECT on revenueos_test only; no direct table privileges, owns nothing
# so probe_member is a TRANSITIVE (2-hop) member of a BYPASSRLS role while having no special
# attribute itself: the API must refuse to boot as it (Q-65, test_profile_safety.py).
# Deliberately NOT created: any role with a membership path to a SUPERUSER (that would be a
# login path to the superuser); that Q-65 branch stays a backend unit-test responsibility.
#
# Refuses (exit != 0, nothing created, docker never called): REVENUEOS_ENV other than local/test;
# a PGHOST that is not a Unix-socket directory (absolute path); a test database name that does not
# end in `_test` or equals the main database.
#
# Usage (repository root; REVENUEOS_INSPECTOR_PASSWORD etc. come from
# `infra/local/run-with-env.sh --db test --dsns inspector`):
#   tests/fixtures/create_probe_roles.sh                 # create (idempotent)
#   tests/fixtures/create_probe_roles.sh --drop          # drop + verify 0 probe_ roles remain
#   tests/fixtures/create_probe_roles.sh --run -- CMD... # create, run CMD, ALWAYS drop + verify;
#                                                        # exit = CMD's status, or 1 if teardown failed
#
# SR-12 operator windows (optional): when REVENUEOS_OPERATOR_WINDOWS_FILE names a file, each create and
# each drop appends one line `probe-create|probe-drop START END` (ISO-8601 UTC from the postgres
# CONTAINER's clock) to it, so a later superuser-use audit (infra/local/audit_pg_connections.py
# --operator-windows) accepts exactly these [local] operator sessions and nothing in between. The
# variable is not passed on to CMD. Used by infra/local/gate-s01.sh (`make gate-s01`).
set -euo pipefail

: "${REVENUEOS_INSPECTOR_PASSWORD:?set REVENUEOS_INSPECTOR_PASSWORD (local placeholder value only)}"
COMPOSE_FILE="${REVENUEOS_COMPOSE_FILE:-infra/local/docker-compose.yml}"
ENV_FILE="${REVENUEOS_COMPOSE_ENV_FILE:-infra/local/.env}"
ACTION="${1:-create}"
case "$ACTION" in
  create|--drop) [[ $# -le 1 ]] || { echo "usage: $0 [--drop | --run -- CMD...]" >&2; exit 2; } ;;
  --run) shift; [[ "${1:-}" == "--" ]] && shift; [[ $# -ge 1 ]] || { echo "usage: $0 --run -- CMD..." >&2; exit 2; } ;;
  *) echo "usage: $0 [--drop | --run -- CMD...]" >&2; exit 2 ;;
esac

case "${REVENUEOS_ENV:-local}" in
  local|test) ;;
  *) echo "refusing: REVENUEOS_ENV='${REVENUEOS_ENV}' (probe roles are local/test only, Q-84 (PROBE-01))" >&2; exit 1 ;;
esac
if [[ -n "${PGHOST:-}" && "${PGHOST}" != /* ]]; then
  echo "refusing: PGHOST is not a Unix-socket directory (probe roles are provisioned over the socket only)" >&2
  exit 1
fi
if [[ -n "${REVENUEOS_TEST_DB:-}" ]]; then
  if [[ ! "$REVENUEOS_TEST_DB" =~ _test$ || "$REVENUEOS_TEST_DB" == "${REVENUEOS_DB:-}" ]]; then
    echo "refusing: REVENUEOS_TEST_DB must be the separate *_test database (Q-84 (PROBE-01): revenueos_test only)" >&2
    exit 1
  fi
fi
if [[ ! "$REVENUEOS_INSPECTOR_PASSWORD" =~ ^[A-Za-z0-9._-]{12,128}$ ]]; then
  echo "refusing: REVENUEOS_INSPECTOR_PASSWORD must match ^[A-Za-z0-9._-]{12,128}\$" >&2
  exit 1
fi

compose() { docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@"; }

OPWIN_FILE="${REVENUEOS_OPERATOR_WINDOWS_FILE:-}"
unset REVENUEOS_OPERATOR_WINDOWS_FILE
container_now() { compose exec -T postgres date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }
# $1 = label, $2 = start (container clock). Appends the window when OPWIN_FILE is set.
record_window() {
  [[ -n "$OPWIN_FILE" ]] || return 0
  local end
  end="$(container_now)" || { echo "probe roles: cannot read the container clock for the operator window" >&2; return 1; }
  printf '%s %s %s\n' "$1" "$2" "$end" >>"$OPWIN_FILE"
}
# $1 = create | drop. Like in_container, plus the SR-12 operator window around it.
operator_step() {
  local t0=""
  if [[ -n "$OPWIN_FILE" ]]; then
    t0="$(container_now)" || { echo "probe roles: cannot read the container clock for the operator window" >&2; return 1; }
  fi
  local rc=0
  in_container "$1" || rc=$?
  record_window "probe-$1" "$t0" || rc=1
  return "$rc"
}

# $1 = create | drop. Runs inside the postgres container as the bootstrap superuser over the socket.
in_container() {
  PROBE_PW="$REVENUEOS_INSPECTOR_PASSWORD" compose exec -T -e PROBE_PW -e ACTION="$1" postgres bash -s <<'IN_CONTAINER'
set -euo pipefail
: "${POSTGRES_USER:?}" "${REVENUEOS_DB:?}" "${REVENUEOS_TEST_DB:?}" "${PROBE_PW:?}" "${ACTION:?}"
for ident in "$REVENUEOS_DB" "$REVENUEOS_TEST_DB"; do
  [[ "$ident" =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || { echo "unsafe identifier: $ident" >&2; exit 1; }
done
[[ "$REVENUEOS_TEST_DB" =~ _test$ && "$REVENUEOS_TEST_DB" != "$REVENUEOS_DB" ]] \
  || { echo "refusing: test database is not a separate *_test database" >&2; exit 1; }
if [[ -n "${PGHOST:-}" ]]; then echo "refusing: PGHOST is set; Unix socket only" >&2; exit 1; fi

if [[ "$ACTION" == "drop" ]]; then
  psql -v ON_ERROR_STOP=1 -X -q --username "$POSTGRES_USER" --dbname postgres -v test_db="$REVENUEOS_TEST_DB" <<'SQL'
SELECT format('REVOKE ALL ON DATABASE %I FROM probe_member', :'test_db')
 WHERE EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'probe_member') \gexec
DROP ROLE IF EXISTS probe_member;
DROP ROLE IF EXISTS probe_mid;
SQL
  printf 'probe_roles_remaining=%s\n' "$(psql -X -A -t --username "$POSTGRES_USER" --dbname postgres \
    -c "SELECT count(*) FROM pg_roles WHERE rolname LIKE 'probe\_%'")"
  exit 0
fi

psql -v ON_ERROR_STOP=1 -X -q --username "$POSTGRES_USER" --dbname postgres \
  -v db="$REVENUEOS_DB" -v test_db="$REVENUEOS_TEST_DB" <<'SQL'
\getenv pw PROBE_PW
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'revenueos_qa_inspector' AND rolbypassrls) THEN
    RAISE EXCEPTION 'revenueos_qa_inspector (BYPASSRLS) missing: run create_inspector_role.sh first';
  END IF;
END $$;
SELECT 'CREATE ROLE probe_mid NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION'
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'probe_mid') \gexec
SELECT format('CREATE ROLE probe_member LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION', :'pw')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'probe_member') \gexec
ALTER ROLE probe_mid NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;
ALTER ROLE probe_member WITH LOGIN PASSWORD :'pw' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;
GRANT revenueos_qa_inspector TO probe_mid;
GRANT probe_mid TO probe_member;
GRANT CONNECT ON DATABASE :"test_db" TO probe_member;
REVOKE ALL ON DATABASE :"db" FROM probe_member, probe_mid;
REVOKE ALL ON DATABASE postgres FROM probe_member, probe_mid;
SQL

psql -v ON_ERROR_STOP=1 -X -A -F '|' --username "$POSTGRES_USER" --dbname "$REVENUEOS_TEST_DB" <<'SQL'
SELECT r.rolname, r.rolsuper, r.rolbypassrls, r.rolcanlogin,
       (SELECT string_agg(g.rolname, ',') FROM pg_auth_members m JOIN pg_roles g ON g.oid = m.roleid WHERE m.member = r.oid) AS member_of
  FROM pg_roles r WHERE r.rolname IN ('probe_mid', 'probe_member') ORDER BY 1;
SQL
IN_CONTAINER
}

# Drop and verify. Prints the remaining count; returns non-zero unless it is exactly 0.
drop_and_verify() {
  local out remaining
  out="$(operator_step drop)" || { echo "probe-role teardown FAILED (drop step)" >&2; return 1; }
  remaining="$(sed -n 's/^probe_roles_remaining=\([0-9]*\)$/\1/p' <<<"$out" | tail -n1)"
  echo "probe-role teardown: probe_roles_remaining=${remaining:-unknown}"
  [[ "$remaining" == "0" ]] || { echo "probe-role teardown FAILED: probe_ roles remain" >&2; return 1; }
}

case "$ACTION" in
  create)
    operator_step create
    echo "probe roles provisioned (transitive member of a BYPASSRLS role; no attributes; no table grants)."
    ;;
  --drop)
    drop_and_verify
    ;;
  --run)
    cmd_rc=0
    teardown() {
      local rc=$?
      [[ "$cmd_rc" == 0 ]] && cmd_rc=$rc
      trap - EXIT
      if ! drop_and_verify; then exit 1; fi
      exit "$cmd_rc"
    }
    trap teardown EXIT
    operator_step create
    echo "probe roles provisioned for this run; they are dropped when it ends."
    set +e
    "$@"
    cmd_rc=$?
    set -e
    exit "$cmd_rc"
    ;;
esac
