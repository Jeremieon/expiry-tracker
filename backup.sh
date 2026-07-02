#!/usr/bin/env bash
# Backs up the Postgres database using pg_dump inside the db container,
# writing a compressed SQL dump to ./backups (safe to run while the app
# is live — pg_dump takes a consistent snapshot).
#
# Usage: ./backup.sh
# Recommended: add to your user crontab to run nightly, e.g.
#   0 2 * * * /path/to/expiry-tracker/backup.sh >> /path/to/expiry-tracker/backup.log 2>&1
#
# Restore a dump with:
#   gunzip -c backups/expiry-YYYYMMDD-HHMMSS.sql.gz | \
#     docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_DIR="$PROJECT_DIR/backups"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
KEEP_DAYS=30

# Load POSTGRES_* credentials from .env so we don't hard-code them here.
set -a
# shellcheck disable=SC1091
source "$PROJECT_DIR/.env"
set +a

mkdir -p "$BACKUP_DIR"

docker compose -f "$PROJECT_DIR/docker-compose.yml" exec -T db \
  pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" \
  | gzip > "$BACKUP_DIR/expiry-$TIMESTAMP.sql.gz"

# Delete backups older than KEEP_DAYS
find "$BACKUP_DIR" -name "expiry-*.sql.gz" -mtime "+$KEEP_DAYS" -delete

echo "Backup written to $BACKUP_DIR/expiry-$TIMESTAMP.sql.gz"
