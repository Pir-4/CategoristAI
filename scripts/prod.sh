#!/usr/bin/env bash
# The app with the owner's real data (deploy/docker-compose.yml), apart from
# development. Called by `make prod-*`:
#
#   deploy          build origin/main, back up, migrate, start
#   up | down       start | back up and stop
#   backup          dump the database, prove the dump restores, copy it
#   restore FILE    replace the database with a dump (asks first)
#   status          what runs, and how old the last backup is
#
# Written for bash 3.2, the one macOS ships.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ENV_FILE=$ROOT/deploy/.env
RELEASE_FILE=$ROOT/deploy/.release
VOLUME=categoristai-prod-data
DB_CONTAINER=categoristai-prod-db
CHECK_CONTAINER=categoristai-prod-restore-check
DB=categorist
PG_IMAGE=postgres:17

say() { printf '%s\n' "$*"; }
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# --- Settings ----------------------------------------------------------------

# Secrets are generated, never typed: nobody has to remember them, and a
# restored backup does not depend on them.
ensure_env() {
  [ -f "$ENV_FILE" ] && return
  (
    umask 077
    printf 'POSTGRES_PASSWORD=%s\nSECRET_KEY=%s\n' \
      "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" > "$ENV_FILE"
  )
  say "Created deploy/.env with new secrets."
}

load_settings() {
  # shellcheck disable=SC1090
  [ ! -f "$ENV_FILE" ] || . "$ENV_FILE"
  SITE_HOST=${SITE_HOST:-categorist.localhost}
  SITE_PORT=${SITE_PORT:-8090}
  BACKUP_DIR=${BACKUP_DIR:-$HOME/CategoristAI-backups}
  # `-`, not `:-`: an empty value is the owner saying "no second copy".
  BACKUP_CLOUD_DIR=${BACKUP_CLOUD_DIR-$HOME/pCloud Drive/CategoristAI}
  BACKUP_CLOUD_MOUNT=${BACKUP_CLOUD_MOUNT-$HOME/pCloud Drive}
}

compose() {
  IMAGE_TAG=${IMAGE_TAG:-$(cat "$RELEASE_FILE" 2>/dev/null || true)} \
    docker compose -p categoristai-prod --env-file "$ENV_FILE" \
    -f "$ROOT/deploy/docker-compose.yml" "$@"
}

require_release() {
  [ -f "$RELEASE_FILE" ] && [ -f "$ENV_FILE" ] ||
    fail "nothing is deployed yet. Run: make prod-deploy"
}

# --- Database ----------------------------------------------------------------

# Over TCP: while the image sets a new database up, a temporary server answers
# on the socket only, and would be taken for the real one.
wait_for_db() { # $1 = container
  local i
  for i in $(seq 1 60); do
    docker exec "$1" pg_isready -q -h 127.0.0.1 -U "$DB" 2>/dev/null && return
    sleep 1
  done
  fail "the database in $1 did not start: docker logs $1"
}

sql() { # $1 = container, $2 = database, $3 = query
  docker exec "$1" psql -X -q -At -v ON_ERROR_STOP=1 -U "$DB" -d "$2" -c "$3"
}

has_tables() {
  [ "$(sql "$DB_CONTAINER" "$DB" \
    "select count(*) from information_schema.tables where table_schema = 'public'")" != 0 ]
}

# One line per table: its name, number of rows and a hash of their contents.
# Equal fingerprints mean equal data.
fingerprint() { # $1 = container, $2 = database
  sql "$1" "$2" "
    select table_name, (xpath('/row/f/text()', query_to_xml(format(
      'select count(*) || '':'' || coalesce(md5(string_agg(t::text, ''|'' order by t::text)), ''-'') as f from %I.%I t',
      table_schema, table_name), false, true, '')))[1]
    from information_schema.tables
    where table_schema = 'public' and table_type = 'BASE TABLE'
    order by table_name"
}

# --- Backup ------------------------------------------------------------------

# A dump counts as a backup only once it has been restored and compared.
check_dump() { # $1 = dump, $2 = expected fingerprint
  local got status=0
  docker rm -f "$CHECK_CONTAINER" >/dev/null 2>&1 || true
  docker run -d --name "$CHECK_CONTAINER" --network none \
    --tmpfs /var/lib/postgresql/data -e POSTGRES_USER="$DB" \
    -e POSTGRES_PASSWORD=throwaway -e POSTGRES_DB="$DB" \
    "$PG_IMAGE" >/dev/null
  wait_for_db "$CHECK_CONTAINER"
  docker exec -i "$CHECK_CONTAINER" pg_restore --exit-on-error --no-owner \
    -U "$DB" -d "$DB" < "$1" || status=1
  [ $status -ne 0 ] || got=$(fingerprint "$CHECK_CONTAINER" "$DB") || status=1
  docker rm -f "$CHECK_CONTAINER" >/dev/null
  [ $status -eq 0 ] && [ "$got" = "$2" ]
}

copy_to_cloud() { # $1 = dump
  [ -n "$BACKUP_CLOUD_DIR" ] || return 0
  if [ -n "$BACKUP_CLOUD_MOUNT" ] &&
    ! mount | grep -qF " on $BACKUP_CLOUD_MOUNT ("; then
    say "WARNING: $BACKUP_CLOUD_MOUNT is not connected. Is pCloud running?"
    return 1
  fi
  local target
  target=$BACKUP_CLOUD_DIR/$(basename "$1")
  mkdir -p "$BACKUP_CLOUD_DIR" &&
    cp "$1" "$target.partial" &&
    cmp -s "$1" "$target.partial" &&
    mv "$target.partial" "$target" || {
    say "WARNING: could not copy the backup to $BACKUP_CLOUD_DIR"
    return 1
  }
  say "Copied to:   $target"
}

# Leaves the finished dump's path in BACKUP_FILE. Returns 1 when only the
# local copy was made.
backup() {
  local partial before after try
  mkdir -p "$BACKUP_DIR"
  chmod 700 "$BACKUP_DIR"
  BACKUP_FILE=$BACKUP_DIR/categoristai-$(date +%Y-%m-%d-%H%M%S).dump
  partial=$BACKUP_FILE.partial
  # The app may write while the dump runs (an open tab renews its sign-in), so
  # the dump is compared only with a database that held still around it.
  for try in 1 2 3; do
    before=$(fingerprint "$DB_CONTAINER" "$DB")
    (umask 077 && docker exec "$DB_CONTAINER" \
      pg_dump -Fc -U "$DB" -d "$DB" > "$partial")
    after=$(fingerprint "$DB_CONTAINER" "$DB")
    [ "$before" = "$after" ] && break
    [ "$try" != 3 ] || fail "the database kept changing during the backup. Close the app's tabs and try again."
  done
  check_dump "$partial" "$after" ||
    fail "the dump does not restore to the same data, so it is not a backup. Left for a look: $partial"
  mv "$partial" "$BACKUP_FILE"
  say "Backed up and checked by restoring: $BACKUP_FILE"
  copy_to_cloud "$BACKUP_FILE"
}

last_backup() {
  ls -1 "$BACKUP_DIR"/categoristai-*.dump 2>/dev/null | tail -1
}

# --- Restore -----------------------------------------------------------------

# Into a new database first, swapped in only once it is complete: a broken
# dump leaves the current data untouched.
restore_database() { # $1 = dump
  sql "$DB_CONTAINER" postgres "drop database if exists ${DB}_new" 2>/dev/null
  sql "$DB_CONTAINER" postgres "create database ${DB}_new"
  docker exec -i "$DB_CONTAINER" pg_restore --exit-on-error --no-owner \
    -U "$DB" -d "${DB}_new" < "$1" || {
    sql "$DB_CONTAINER" postgres "drop database ${DB}_new"
    fail "the dump did not restore. The current data is unchanged."
  }
  sql "$DB_CONTAINER" postgres "drop database $DB with (force)"
  sql "$DB_CONTAINER" postgres "alter database ${DB}_new rename to $DB"
}

# --- Commands ----------------------------------------------------------------

start_db() {
  docker volume create "$VOLUME" >/dev/null
  compose up -d db
  wait_for_db "$DB_CONTAINER"
}

migrate_and_start() {
  compose run --rm api alembic upgrade head
  compose up -d
  say "Running: http://$SITE_HOST:$SITE_PORT (Chrome or Firefox)"
}

cmd_deploy() {
  local ref sha src
  ensure_env
  load_settings
  ref=${PROD_REF:-origin/main}
  git -C "$ROOT" fetch -q origin main
  sha=$(git -C "$ROOT" rev-parse --short=12 "$ref^{commit}")
  git -C "$ROOT" cat-file -e "$sha:backend/Dockerfile" 2>/dev/null ||
    fail "$ref has no backend/Dockerfile yet: merge the deploy branch first."
  say "Building $ref ($sha)"
  # From the commit, not the working tree: work in progress never gets near
  # the real data.
  src=$(mktemp -d)
  # shellcheck disable=SC2064
  trap "rm -rf '$src'" EXIT
  git -C "$ROOT" archive "$sha" backend frontend | tar -x -C "$src"
  docker buildx build --load -t "categoristai-api:$sha" "$src/backend"
  docker buildx build --load -t "categoristai-web:$sha" "$src/frontend"
  IMAGE_TAG=$sha
  start_db
  if has_tables; then
    compose stop web api
    backup || say "Going on with the local backup only."
  fi
  migrate_and_start
  # Last: a failed deploy leaves `up` on the version that worked.
  say "$sha" > "$RELEASE_FILE"
}

cmd_up() {
  require_release
  load_settings
  start_db
  compose up -d
  say "Running: http://$SITE_HOST:$SITE_PORT (Chrome or Firefox)"
}

cmd_down() {
  require_release
  load_settings
  local status=0
  start_db
  compose stop web api
  # In a subshell, so that a failed backup still lets the app stop. The data
  # stays in its volume either way.
  (backup) || status=1
  compose stop
  [ $status -eq 0 ] || fail "stopped, but the backup is missing or incomplete: see above."
}

cmd_backup() {
  require_release
  load_settings
  start_db
  backup || fail "only the local copy was made."
}

cmd_restore() {
  local file=${1:-} answer
  [ -n "$file" ] || fail "which backup? make prod-restore FILE=path/to.dump"
  [ -f "$file" ] || fail "no such file: $file"
  require_release
  load_settings
  say "This replaces everything in the app with $file"
  say "The current data is backed up first."
  read -r -p "Type 'restore' to go on: " answer
  [ "$answer" = restore ] || fail "nothing changed."
  start_db
  compose stop web api
  if has_tables; then
    backup || say "Going on with the local backup only."
  fi
  restore_database "$file"
  # An older dump may lack the newest migrations.
  migrate_and_start
}

cmd_status() {
  require_release
  load_settings
  compose ps
  say "Version:     $(cat "$RELEASE_FILE")"
  say "Last backup: $(last_backup || true)"
}

main() {
  local command=${1:-}
  [ $# -eq 0 ] || shift
  case "$command" in
    deploy | up | down | backup | restore | status) "cmd_$command" "$@" ;;
    *) fail "usage: scripts/prod.sh deploy|up|down|backup|restore FILE|status" ;;
  esac
}

# Sourced (to try one function), it only defines them.
[ "${BASH_SOURCE[0]}" != "$0" ] || main "$@"
