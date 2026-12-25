#!/usr/bin/env bash
# Revenue OS: provision the D-06 read-only inspector role for the S01 test suite.
#
# TEST FIXTURE ONLY (S01-ratified D-06; S01_SECURITY_TEST_LIST §3.1, Q-61 (ADR-Q2) default).
#   * Never part of the migration set, infra/local/db/init, the API package or a Dockerfile
#     (S01-SEC-16 greps for that).
#   * Only a superuser can grant BYPASSRLS, and the app/tests never connect as the superuser
#     (§5.1(4)). So this script is run ONCE, by the operator, OUTSIDE the test process, through
#     `docker compose exec -T postgres psql` over the container's Unix socket (host "[local]"),
#     which S01-SEC-19 does not count as TCP superuser use.
#   * Run it AFTER migrating revenueos_test (GRANT SELECT ON ALL TABLES covers existing tables
#     only). Re-run after every new migration; it is idempotent and converges the role.
#
# Creates exactly (revenueos_test only):
#   CREATE ROLE revenueos_qa_inspector LOGIN PASSWORD :'pw'
#     NOSUPERUSER BYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT;
#   ALTER ROLE revenueos_qa_inspector SET default_transaction_read_only = on;
#   GRANT CONNECT ON DATABASE revenueos_test   (no CONNECT on revenueos or postgres)
#   GRANT USAGE ON SCHEMA public; GRANT SELECT ON ALL TABLES IN SCHEMA public
#
# Usage (repository root):
#   export REVENUEOS_INSPECTOR_PASSWORD=example-local-inspector-password   # local placeholder
#   tests/fixtures/create_inspector_role.sh
#   export REVENUEOS_INSPECTOR_DATABASE_URL="postgresql://revenueos_qa_inspector:${REVENUEOS_INSPECTOR_PASSWORD}@127.0.0.1:55432/revenueos_test"
#
# Env: REVENUEOS_INSPECTOR_PASSWORD (required; fails closed if unset),
#      REVENUEOS_COMPOSE_FILE (default infra/local/docker-compose.yml),
#      REVENUEOS_COMPOSE_ENV_FILE (default infra/local/.env).
set -euo pipefail

ROLE=revenueos_qa_inspector
: "${REVENUEOS_INSPECTOR_PASSWORD:?set REVENUEOS_INSPECTOR_PASSWORD (local placeholder value only)}"
COMPOSE_FILE="${REVENUEOS_COMPOSE_FILE:-infra/local/docker-compose.yml}"
ENV_FILE="${REVENUEOS_COMPOSE_ENV_FILE:-infra/local/.env}"

case "${REVENUEOS_ENV:-local}" in
  local|test) ;;
  *) echo "refusing: REVENUEOS_ENV='${REVENUEOS_ENV}' (inspector is local/test only, D-06)" >&2; exit 1 ;;
esac
if [[ ! "$REVENUEOS_INSPECTOR_PASSWORD" =~ ^[A-Za-z0-9._-]{12,128}$ ]]; then
  echo "refusing: REVENUEOS_INSPECTOR_PASSWORD must match ^[A-Za-z0-9._-]{12,128}\$" >&2
  exit 1
fi

compose() { docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@"; }

# Everything below runs INSIDE the postgres container, as the bootstrap superuser
# ($POSTGRES_USER from the container env), over the Unix socket (no -h => no TCP).
# The password is passed through the environment (never on a host or container command
# line) and read inside psql with \getenv.
export INSPECTOR_PW="$REVENUEOS_INSPECTOR_PASSWORD"
compose exec -T -e INSPECTOR_PW -e ROLE="$ROLE" postgres bash -s <<'IN_CONTAINER'
set -euo pipefail
: "${POSTGRES_USER:?}" "${REVENUEOS_DB:?}" "${REVENUEOS_TEST_DB:?}" "${INSPECTOR_PW:?}" "${ROLE:?}"
for ident in "$REVENUEOS_DB" "$REVENUEOS_TEST_DB" "$ROLE"; do
  [[ "$ident" =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || { echo "unsafe identifier: $ident" >&2; exit 1; }
done
if [[ -n "${PGHOST:-}" ]]; then echo "refusing: PGHOST is set; Unix socket only" >&2; exit 1; fi

# 1) Cluster-level: role (idempotent create, then converge attributes), DB access.
psql -v ON_ERROR_STOP=1 -X -q --username "$POSTGRES_USER" --dbname postgres \
  -v role="$ROLE" -v db="$REVENUEOS_DB" -v test_db="$REVENUEOS_TEST_DB" <<'SQL'
\getenv pw INSPECTOR_PW
BEGIN;  -- all or nothing
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L NOSUPERUSER BYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT',
              :'role', :'pw')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'role') \gexec
ALTER ROLE :"role" WITH LOGIN PASSWORD :'pw' NOSUPERUSER BYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT;
ALTER ROLE :"role" SET default_transaction_read_only = on;
GRANT CONNECT ON DATABASE :"test_db" TO :"role";
REVOKE ALL ON DATABASE :"db" FROM :"role";
REVOKE ALL ON DATABASE postgres FROM :"role";
-- The role must be a member of nothing (a membership would allow SET ROLE), and nobody may be a member of it
-- (that would give its BYPASSRLS away; the probe roles of S01-SEC-20 are created after this script). Without
-- GRANTED BY, a membership that another role gave would stay, with only a warning (SR-112). CASCADE only for
-- memberships in the inspector: all of those go. If the inspector passed a membership on to another role,
-- PostgreSQL refuses here ("dependent privileges exist") and nothing is changed.
SELECT format('REVOKE %I FROM %I GRANTED BY %I %s', g.rolname, m.rolname, b.rolname,
              CASE WHEN g.rolname = :'role' THEN 'CASCADE' END)
  FROM pg_auth_members a JOIN pg_roles g ON g.oid = a.roleid JOIN pg_roles m ON m.oid = a.member
  JOIN pg_roles b ON b.oid = a.grantor
 WHERE :'role' IN (g.rolname, m.rolname) \gexec
SELECT set_config('inspector.role', :'role', true) \g /dev/null
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_auth_members a JOIN pg_roles r ON r.oid IN (a.member, a.roleid)
              WHERE r.rolname = current_setting('inspector.role'))
  THEN RAISE EXCEPTION 'refused: a membership of % is still there', current_setting('inspector.role'); END IF;
END $$;
COMMIT;
SQL

# 2) revenueos_test only: read access to the migrated schema.
psql -v ON_ERROR_STOP=1 -X -q --username "$POSTGRES_USER" --dbname "$REVENUEOS_TEST_DB" -v role="$ROLE" <<'SQL'
GRANT USAGE ON SCHEMA public TO :"role";
GRANT SELECT ON ALL TABLES IN SCHEMA public TO :"role";
SQL

# 3) Report (no secrets).
psql -v ON_ERROR_STOP=1 -X -A -F '|' --username "$POSTGRES_USER" --dbname "$REVENUEOS_TEST_DB" -v role="$ROLE" <<'SQL'
SELECT rolname, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb, rolreplication, rolinherit, rolcanlogin,
       (SELECT count(*) FROM pg_auth_members WHERE member = r.oid) AS memberships,
       (SELECT count(*) FROM pg_auth_members WHERE roleid = r.oid) AS members,
       (SELECT setconfig FROM pg_db_role_setting WHERE setrole = r.oid AND setdatabase = 0) AS role_settings,
       (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = 'public' AND c.relkind IN ('r','p') AND has_table_privilege(r.oid, c.oid, 'SELECT')) AS readable_tables
  FROM pg_roles r WHERE rolname = :'role';
SQL
IN_CONTAINER
echo "inspector role '$ROLE' provisioned on database revenueos_test (read-only, BYPASSRLS, no superuser)."
