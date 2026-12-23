#!/usr/bin/env bash
# Run once per day using an external scheduler and a persistent private volume.
set -euo pipefail
umask 077
: "${BACKUP_DIR:?Set a persistent private backup directory}"
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
output="$BACKUP_DIR/neverland-$(date -u +%F).dump"
exec 9>"$BACKUP_DIR/.backup.lock"
flock -n 9 || exit 0
if [[ -f "$output" ]]; then pg_restore --list "$output" >/dev/null; exit 0; fi
bash "$(dirname "$0")/backup_db.sh" "$output"
