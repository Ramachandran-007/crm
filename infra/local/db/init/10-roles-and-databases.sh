#!/usr/bin/env bash
# Revenue OS — LOCAL ONLY PostgreSQL bootstrap.
#
# Runs exactly once, when the official postgres image initialises an EMPTY data volume
# (/docker-entrypoint-initdb.d). It never runs again against an existing volume, so it cannot
# clobber persisted data. It is not a migration: tables are created later by Alembic (ROS-004).
#
# Role model (least privilege, blueprint §9.2 RLS note and §11.6):
#   POSTGRES_USER (bootstrap superuser)  -> container/init use only. Apps never connect as it.
#   REVENUEOS_OWNER_USER  (LOGIN)        -> owns the databases + `public` schema; Alembic runs as it,
#                                           so it owns every table. NOSUPERUSER NOBYPASSRLS
#                                           NOCREATEDB NOCREATEROLE.
#   REVENUEOS_APP_USER    (LOGIN)        -> API/worker/test runtime role. NOT a table owner, so
#                                           `ALTER TABLE ... FORCE ROW LEVEL SECURITY` policies apply
#                                           to it. NOSUPERUSER NOBYPASSRLS NOINHERIT, no CREATE on schema.
#                                           Default privileges grant SELECT/INSERT/UPDATE only;
#                                           DELETE/TRUNCATE must be granted per table by a reviewed
#                                           migration (audit/outbox tables should never get DELETE).
set -euo pipefail

: "${POSTGRES_USER:?}" "${REVENUEOS_OWNER_USER:?}" "${REVENUEOS_OWNER_PASSWORD:?}"
: "${REVENUEOS_APP_USER:?}" "${REVENUEOS_APP_PASSWORD:?}" "${REVENUEOS_DB:?}" "${REVENUEOS_TEST_DB:?}"

# Role/database names are interpolated as identifiers, so restrict them to a safe charset.
for ident in "$REVENUEOS_OWNER_USER" "$REVENUEOS_APP_USER" "$REVENUEOS_DB" "$REVENUEOS_TEST_DB"; do
  if [[ ! "$ident" =~ ^[a-z_][a-z0-9_]{0,62}$ ]]; then
    echo "refusing unsafe identifier: '$ident' (allowed: ^[a-z_][a-z0-9_]{0,62}\$)" >&2
    exit 1
  fi
done

# Passwords are read from the environment inside psql (\getenv), so they never appear in a process
# argument list (SR-99), and are quoted with :'var' (never string-concatenated).
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v owner="$REVENUEOS_OWNER_USER" -v app="$REVENUEOS_APP_USER" \
  -v db="$REVENUEOS_DB"            -v test_db="$REVENUEOS_TEST_DB" <<'SQL'
\getenv owner_pw REVENUEOS_OWNER_PASSWORD
\getenv app_pw REVENUEOS_APP_PASSWORD
CREATE ROLE :"owner" LOGIN PASSWORD :'owner_pw'
  NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION INHERIT;
CREATE ROLE :"app" LOGIN PASSWORD :'app_pw'
  NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT;

CREATE DATABASE :"db"      OWNER :"owner" ENCODING 'UTF8' TEMPLATE template0;
CREATE DATABASE :"test_db" OWNER :"owner" ENCODING 'UTF8' TEMPLATE template0;

-- No implicit access for other roles; only the two named roles may connect.
REVOKE ALL ON DATABASE :"db", :"test_db" FROM PUBLIC;
-- PUBLIC can CONNECT to the maintenance DBs by default; the app role has no business there.
REVOKE CONNECT ON DATABASE postgres, template1 FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db", :"test_db" TO :"app";
-- App role must not create schemas or temp objects.
REVOKE CREATE, TEMPORARY ON DATABASE :"db", :"test_db" FROM :"app";
SQL

# Lock down the `public` schema identically in both databases.
for target_db in "$REVENUEOS_DB" "$REVENUEOS_TEST_DB"; do
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$target_db" \
    -v owner="$REVENUEOS_OWNER_USER" -v app="$REVENUEOS_APP_USER" <<'SQL'
ALTER SCHEMA public OWNER TO :"owner";
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO :"app";

-- Objects later created by the owner (Alembic) are usable, not owned, by the app role.
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE ON TABLES TO :"app";
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO :"app";
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
  REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
SQL
done

echo "revenueos local init: roles '$REVENUEOS_OWNER_USER' (owner) and '$REVENUEOS_APP_USER' (app); databases '$REVENUEOS_DB', '$REVENUEOS_TEST_DB'."
