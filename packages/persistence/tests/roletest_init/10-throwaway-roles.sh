#!/usr/bin/env bash
# THROWAWAY role fixtures for packages/persistence/tests/test_role_safety_db.py (Q-65 (ADR-Q6), §8.2).
#
# Runs ONLY inside a throwaway PostgreSQL container started by that test module
# (docker run --rm, data on tmpfs, random loopback port, random password). It is executed
# by the image's own first-init hook as that container's bootstrap user, exactly like
# infra/local/db/init, and NEVER against the developer or gate database. The tests then
# log in over TCP only as the NON-superuser roles below; superuser roles are created
# NOLOGIN and are only ever inspected by name from the catalogs.
set -euo pipefail
: "${POSTGRES_USER:?}" "${RT_PW:?}"

psql -v ON_ERROR_STOP=1 -X -q --username "$POSTGRES_USER" --dbname postgres -v pw="$RT_PW" <<'SQL'
-- Groups that carry the dangerous attributes (never LOGIN).
CREATE ROLE rt_super_grp  NOLOGIN SUPERUSER;
CREATE ROLE rt_bypass_grp NOLOGIN NOSUPERUSER BYPASSRLS;
CREATE ROLE rt_mid        NOLOGIN NOSUPERUSER NOBYPASSRLS;
CREATE ROLE rt_mid2       NOLOGIN NOSUPERUSER NOBYPASSRLS;
GRANT rt_bypass_grp TO rt_mid;
GRANT rt_super_grp  TO rt_mid2;

-- Login roles (all NOSUPERUSER).
CREATE ROLE rt_owner   LOGIN PASSWORD :'pw' NOSUPERUSER NOBYPASSRLS INHERIT;     -- "migration role"
CREATE ROLE rt_app     LOGIN PASSWORD :'pw' NOSUPERUSER NOBYPASSRLS NOINHERIT;   -- safe runtime role
CREATE ROLE rt_bypass  LOGIN PASSWORD :'pw' NOSUPERUSER BYPASSRLS   NOINHERIT;
CREATE ROLE rt_member_super            LOGIN PASSWORD :'pw' NOSUPERUSER NOBYPASSRLS NOINHERIT;
CREATE ROLE rt_member_super_transitive LOGIN PASSWORD :'pw' NOSUPERUSER NOBYPASSRLS NOINHERIT;
CREATE ROLE rt_member_bypass           LOGIN PASSWORD :'pw' NOSUPERUSER NOBYPASSRLS NOINHERIT;
CREATE ROLE rt_member_bypass_transitive LOGIN PASSWORD :'pw' NOSUPERUSER NOBYPASSRLS NOINHERIT;
CREATE ROLE rt_member_of_owner         LOGIN PASSWORD :'pw' NOSUPERUSER NOBYPASSRLS NOINHERIT;
CREATE ROLE rt_tbl_owner               LOGIN PASSWORD :'pw' NOSUPERUSER NOBYPASSRLS NOINHERIT;
CREATE ROLE rt_plain_owner             LOGIN PASSWORD :'pw' NOSUPERUSER NOBYPASSRLS NOINHERIT;
GRANT rt_super_grp  TO rt_member_super;
GRANT rt_mid2       TO rt_member_super_transitive;
GRANT rt_bypass_grp TO rt_member_bypass;
GRANT rt_mid        TO rt_member_bypass_transitive;
GRANT rt_owner      TO rt_member_of_owner;

CREATE DATABASE roletest OWNER rt_owner TEMPLATE template0;
SQL

psql -v ON_ERROR_STOP=1 -X -q --username "$POSTGRES_USER" --dbname roletest <<'SQL'
ALTER SCHEMA public OWNER TO rt_owner;
CREATE TABLE public.tenants (id uuid PRIMARY KEY);
CREATE TABLE public.goals (id uuid PRIMARY KEY, tenant_id uuid NOT NULL);
ALTER TABLE public.tenants OWNER TO rt_owner;
ALTER TABLE public.goals   OWNER TO rt_owner;
-- A tenant table (has tenant_id) owned by a role that is NOT the migration role.
CREATE TABLE public.side_events (id uuid PRIMARY KEY, tenant_id uuid NOT NULL);
ALTER TABLE public.side_events OWNER TO rt_tbl_owner;
-- A non-tenant table (no tenant_id): owns_relations but not owns_tenant_table.
CREATE TABLE public.plain_lookup (code text PRIMARY KEY);
ALTER TABLE public.plain_lookup OWNER TO rt_plain_owner;
SQL
echo "throwaway role fixtures created"
