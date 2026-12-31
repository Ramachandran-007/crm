# Revenue OS - two functions about your own local databases, read with `.` by upgrade-local.sh and by put-back.sh. Not a program.

# The stage of a revision of the schema. `unknown` is newer than this copy of the code, or not ours.
stage_of() {
  case "$1" in
    none) echo "empty" ;; 0001|0002) echo "S01" ;; 0003) echo "S02" ;; 0004) echo "S03" ;; 0005) echo "S04" ;;
    *) echo "unknown" ;;
  esac
}

# A whole copy of database $1, to stdout. By the superuser over the socket of the container, because row security hides rows from
# every other role. It needs what run-with-env.sh exports: COMPOSE_PROJECT_NAME and the two files of docker compose.
dump_database() {
  docker compose -f "$REVENUEOS_COMPOSE_FILE" --env-file "$REVENUEOS_COMPOSE_ENV_FILE" exec -T postgres \
    bash -c 'exec pg_dump --username "$POSTGRES_USER" --format=custom --create "$1"' _ "$1"
}
