#!/bin/sh
# Nightly database dump during the 3 AM hour, keeping the last $KEEP_DAYS days.
# Receipt photos, Home info files and notes inside the dump stay encrypted (they need APP_SECRET to open).
set -u
KEEP_DAYS="${KEEP_DAYS:-14}"
DB="${PGDATABASE:-fiscallyfit}"
echo "Backups go to /backups, kept for ${KEEP_DAYS} days."
while true; do
  file="/backups/${DB}-$(date +%Y-%m-%d).sql.gz"
  if [ "$(date +%H)" = "03" ] && [ ! -f "$file" ]; then
    # Dump first, then compress, so a failed dump can't be hidden by gzip succeeding.
    if pg_dump "$DB" > "$file.sql.tmp" && [ -s "$file.sql.tmp" ] && gzip -c "$file.sql.tmp" > "$file.tmp"; then
      mv "$file.tmp" "$file"
      echo "Saved $file"
    else
      rm -f "$file.tmp"
      echo "Backup failed: the database dump or compression didn't finish; nothing was saved." >&2
    fi
    rm -f "$file.sql.tmp"
    find /backups -name "${DB}-*.sql.gz" -mtime +"$KEEP_DAYS" -delete
  fi
  sleep 600
done
