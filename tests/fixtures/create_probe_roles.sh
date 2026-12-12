#!/usr/bin/env bash
# Revenue OS: provision the ADR-Q6 "transitive membership" probe roles for the S01 boot matrix.
#
# TEST FIXTURE ONLY. Extension of the ADR-Q2 operator step (S01-ratified §8): needs owner
# acknowledgement before it is used in a gate run (recorded as an ADR question in
# docs/evidence/S01_TEST_PLAN.md §11). Same rules as create_inspector_role.sh:
#   * never part of the migration set, infra/local/db/init, the API package or a Dockerfile;
#   * run ONCE by the operator, OUTSIDE the test process, through `docker compose exec -T postgres
#     psql` over the container's Unix socket (host "[local]"); the tests never connect as the
#     superuser and never connect as these roles either (only the API subprocess under test does);
#   * run AFTER create_inspector_role.sh (the probe hangs off revenueos_qa_inspector).
#
# Creates exactly (local/test cluster only):
#   revenueos_qa_probe_mid     NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION
#                              member of revenueos_qa_inspector (a BYPASSRLS role)
#   revenueos_qa_probe_member  LOGIN   NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION
#                              member of revenueos_qa_probe_mid; password = the inspector's;
#                              CONNECT on revenueos_test only; no table privileges at all
# so probe_member is a TRANSITIVE (2-hop) member of a BYPASSRLS role while having no special
# attribute itself: the API must refuse to boot as it (ADR-Q6, test_profile_safety.py).
# Deliberately NOT created: any role with a membership path to a SUPERUSER (that would be a
# login path to the superuser); that ADR-Q6 branch stays a backend unit-test responsibility.
#
# Usage (repository root):
#   export REVENUEOS_INSPECTOR_PASSWORD=example-local-inspector-password   # local placeholder
#   tests/fixtures/create_inspector_role.sh && tests/fixtures/create_probe_roles.sh
# Remove: tests/fixtures/create_probe_roles.sh --drop
set -euo pipefail

: "${REVENUEOS_INSPECTOR_PASSWORD:?set REVENUEOS_INSPECTOR_PASSWORD (local placeholder value only)}"
COMPOSE_FILE="${REVENUEOS_COMPOSE_FILE:-infra/local/docker-compose.yml}"
ENV_FILE="${REVENUEOS_COMPOSE_ENV_FILE:-infra/local/.env}"
ACTION="${1:-create}"
case "$ACTION" in create|--drop) ;; *) echo "usage: $0 [--drop]" >&2; exit 2 ;; esac

case "${REVENUEOS_ENV:-local}" in
  local|test) ;;
  *) echo "refusing: REVENUEOS_ENV='${REVENUEOS_ENV}' (probe roles are local/test only)" >&2; exit 1 ;;
esac
if [[ ! "$REVENUEOS_INSPECTOR_PASSWORD" =~ ^[A-Za-z0-9._-]{12,128}$ ]]; then
  echo "refusing: REVENUEOS_INSPECTOR_PASSWORD must match ^[A-Za-z0-9._-]{12,128}\$" >&2
  exit 1
fi

compose() { docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@"; }

export PROBE_PW="$REVENUEOS_INSPECTOR_PASSWORD"
compose exec -T -e PROBE_PW -e ACTION="$ACTION" postgres bash -s <<'IN_CONTAINER'
set -euo pipefail
: "${POSTGRES_USER:?}" "${REVENUEOS_DB:?}" "${REVENUEOS_TEST_DB:?}" "${PROBE_PW:?}" "${ACTION:?}"
for ident in "$REVENUEOS_DB" "$REVENUEOS_TEST_DB"; do
  [[ "$ident" =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || { echo "unsafe identifier: $ident" >&2; exit 1; }
done
if [[ -n "${PGHOST:-}" ]]; then echo "refusing: PGHOST is set; Unix socket only" >&2; exit 1; fi

if [[ "$ACTION" == "--drop" ]]; then
  psql -v ON_ERROR_STOP=1 -X -q --username "$POSTGRES_USER" --dbname postgres -v test_db="$REVENUEOS_TEST_DB" <<'SQL'
SELECT format('REVOKE ALL ON DATABASE %I FROM revenueos_qa_probe_member', :'test_db')
 WHERE EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'revenueos_qa_probe_member') \gexec
DROP ROLE IF EXISTS revenueos_qa_probe_member;
DROP ROLE IF EXISTS revenueos_qa_probe_mid;
SQL
  echo "probe roles dropped."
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
SELECT 'CREATE ROLE revenueos_qa_probe_mid NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION'
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'revenueos_qa_probe_mid') \gexec
SELECT format('CREATE ROLE revenueos_qa_probe_member LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION', :'pw')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'revenueos_qa_probe_member') \gexec
ALTER ROLE revenueos_qa_probe_mid NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;
ALTER ROLE revenueos_qa_probe_member WITH LOGIN PASSWORD :'pw' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;
GRANT revenueos_qa_inspector TO revenueos_qa_probe_mid;
GRANT revenueos_qa_probe_mid TO revenueos_qa_probe_member;
GRANT CONNECT ON DATABASE :"test_db" TO revenueos_qa_probe_member;
REVOKE ALL ON DATABASE :"db" FROM revenueos_qa_probe_member;
REVOKE ALL ON DATABASE postgres FROM revenueos_qa_probe_member;
SQL

psql -v ON_ERROR_STOP=1 -X -A -F '|' --username "$POSTGRES_USER" --dbname "$REVENUEOS_TEST_DB" <<'SQL'
SELECT r.rolname, r.rolsuper, r.rolbypassrls, r.rolcanlogin,
       (SELECT string_agg(g.rolname, ',') FROM pg_auth_members m JOIN pg_roles g ON g.oid = m.roleid WHERE m.member = r.oid) AS member_of
  FROM pg_roles r WHERE r.rolname IN ('revenueos_qa_probe_mid', 'revenueos_qa_probe_member') ORDER BY 1;
SQL
IN_CONTAINER
echo "probe roles provisioned (transitive member of a BYPASSRLS role; no attributes; no table grants)."
