#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="/var/backups/agentic-db"
DB_NAME="${DB_NAME:-agentic_db}"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_FILE="${BACKUP_DIR}/${DB_NAME}_${TIMESTAMP}.sql"

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

sudo -u postgres pg_dump "$DB_NAME" > "$BACKUP_FILE"
chmod 600 "$BACKUP_FILE"

echo "Backup created successfully: $BACKUP_FILE"
ls -lh "$BACKUP_FILE"

# Keep only the 7 most recent backups
ls -1t "${BACKUP_DIR}/${DB_NAME}_"*.sql | tail -n +8 | xargs -r rm -f
