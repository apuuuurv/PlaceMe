#!/usr/bin/env bash
# Provision PlaceME database roles (placeme_owner, placeme_migrator, placeme_app).
#
# Idempotent. Run once per database BEFORE `alembic upgrade head`, and again whenever
# role passwords change. Never prints passwords.
#
# Password sources (first match wins):
#   1. PLACEME_APP_PASSWORD / PLACEME_MIGRATOR_PASSWORD already in the environment
#   2. POSTGRES_APP_PASSWORD / POSTGRES_MIGRATOR_PASSWORD from ./.env
#
# Target selection:
#   ADMIN_DATABASE_URL=postgresql://admin:...@host:5432/db   -> uses host `psql` (CI)
#   PSQL_DOCKER_CONTAINER=<name>                             -> `docker exec` into that container
#   (default)                                                -> `docker compose exec postgres`
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SQL_FILE="$ROOT/scripts/db/provision_roles.sql"

read_env_file_value() {
  # Prints the value of KEY from .env without sourcing the file.
  local key="$1"
  [[ -f "$ROOT/.env" ]] || return 0
  grep -E "^${key}=" "$ROOT/.env" | tail -n 1 | cut -d= -f2- || true
}

PLACEME_APP_PASSWORD="${PLACEME_APP_PASSWORD:-$(read_env_file_value POSTGRES_APP_PASSWORD)}"
PLACEME_MIGRATOR_PASSWORD="${PLACEME_MIGRATOR_PASSWORD:-$(read_env_file_value POSTGRES_MIGRATOR_PASSWORD)}"

for name in PLACEME_APP_PASSWORD PLACEME_MIGRATOR_PASSWORD; do
  value="${!name}"
  if [[ -z "$value" ]]; then
    echo "error: $name is not set (and no matching POSTGRES_* entry in .env)" >&2
    exit 1
  fi
  if [[ "$value" == CHANGE_ME* || "$value" == change_me* ]]; then
    echo "error: $name still holds the .env.example placeholder; generate a real password" >&2
    exit 1
  fi
  if (( ${#value} < 32 )); then
    echo "error: $name must be at least 32 characters" >&2
    exit 1
  fi
done
if [[ "$PLACEME_APP_PASSWORD" == "$PLACEME_MIGRATOR_PASSWORD" ]]; then
  echo "error: runtime and migrator passwords must differ" >&2
  exit 1
fi
export PLACEME_APP_PASSWORD PLACEME_MIGRATOR_PASSWORD

if [[ -n "${ADMIN_DATABASE_URL:-}" ]]; then
  psql "$ADMIN_DATABASE_URL" -X -q -v ON_ERROR_STOP=1 -f "$SQL_FILE"
elif [[ -n "${PSQL_DOCKER_CONTAINER:-}" ]]; then
  docker exec -i -e PLACEME_APP_PASSWORD -e PLACEME_MIGRATOR_PASSWORD "$PSQL_DOCKER_CONTAINER" \
    sh -c 'psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f -' < "$SQL_FILE"
else
  (cd "$ROOT" && docker compose exec -T -e PLACEME_APP_PASSWORD -e PLACEME_MIGRATOR_PASSWORD postgres \
    sh -c 'psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f -') < "$SQL_FILE"
fi
