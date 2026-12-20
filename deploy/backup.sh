#!/usr/bin/env bash
# Nightly PostgreSQL backup: a compressed pg_dump in ./backups, keeping the last 7.
# Run from the directory that holds compose.yaml (cron does this; see bootstrap.sh).
# The database holds only public hadith data and the index: no user data.
set -euo pipefail

KEEP=${KEEP:-7}
DIR=${BACKUP_DIR:-./backups}
mkdir -p "${DIR}"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
out="${DIR}/hadith_check-${stamp}.dump"

docker compose -f compose.yaml exec -T postgres \
  pg_dump -U postgres -d "${POSTGRES_DB:-hadith_check}" --format=custom --compress=6 \
  > "${out}.part"
mv "${out}.part" "${out}"
echo "$(date -u +%FT%TZ) backup ok: ${out} ($(du -h "${out}" | cut -f1))"

# Keep the newest ${KEEP} dumps.
find "${DIR}" -maxdepth 1 -name 'hadith_check-*.dump' -printf '%T@ %p\n' \
  | sort -rn | tail -n +$((KEEP + 1)) | cut -d' ' -f2- | xargs -r rm -f --
