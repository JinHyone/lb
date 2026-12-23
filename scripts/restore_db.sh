#!/usr/bin/env bash
set -euo pipefail
: "${RESTORE_DATABASE_URL:?Set a separate empty recovery database URL}"
backup=${1:?Provide backup file}
[[ ${2:-} == --confirm-empty-target ]] || { echo 'Use --confirm-empty-target after checking the recovery target' >&2; exit 1; }
[[ "$RESTORE_DATABASE_URL" != "${DATABASE_URL:-}" ]] || { echo 'Refusing configured production URL' >&2; exit 1; }
pg_restore --list "$backup" >/dev/null
[[ $(psql "$RESTORE_DATABASE_URL" -Atc "SELECT count(*) FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema')") == 0 ]] || { echo 'Target is not empty' >&2; exit 1; }
pg_restore --exit-on-error --single-transaction --no-owner --no-privileges --dbname="$RESTORE_DATABASE_URL" "$backup"
