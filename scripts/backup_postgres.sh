#!/usr/bin/env bash
set -euo pipefail

# BillCraft PostgreSQL Backup Script
# Usage:
#   DATABASE_URL="postgresql://user:pass@host:5432/billcraft" ./scripts/backup_postgres.sh [output_dir]

BACKUP_DIR="${1:-./backups}"
DB_URI="${DATABASE_URL:-postgresql://billcraft:billcraft@127.0.0.1:5432/billcraft}"
# Strip SQLAlchemy +psycopg dialect suffix if present
DB_URI="${DB_URI/postgresql+psycopg:\/\//postgresql:\/\/}"

mkdir -p "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR%/}/billcraft_${STAMP}.dump"

echo "[backup] Creating PostgreSQL custom-format backup at ${OUT_FILE}..."
pg_dump \
  --dbname="$DB_URI" \
  --format=custom \
  --compress=6 \
  --no-owner \
  --no-privileges \
  --file="$OUT_FILE"

sha256sum "$OUT_FILE" > "${OUT_FILE}.sha256"
echo "[backup] Backup complete: $(ls -lh "$OUT_FILE" | awk '{print $5}') (checksum: ${OUT_FILE}.sha256)"
