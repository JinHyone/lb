#!/usr/bin/env bash
set -euo pipefail
umask 077
: "${DATABASE_URL:?DATABASE_URL is required}"
output=${1:?Provide a new backup file path}
[[ ! -e "$output" ]] || { echo 'Backup already exists' >&2; exit 1; }
tmp=$(mktemp "${output}.XXXXXX")
trap 'rm -f "$tmp"' EXIT
pg_dump --format=custom --no-owner --no-privileges --dbname="$DATABASE_URL" --file="$tmp"
pg_restore --list "$tmp" >/dev/null
mv -n "$tmp" "$output"
