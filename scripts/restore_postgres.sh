#!/usr/bin/env bash
set -euo pipefail

# BillCraft PostgreSQL Safe Restore Script
# Usage:
#   TARGET_DATABASE_URL="postgresql://user:pass@host:5432/billcraft_restore" ./scripts/restore_postgres.sh path/to/file.dump [--clean]
# Safety:
#   Refuses to restore into a database named "billcraft" unless ALLOW_PROD_RESTORE=true is explicitly exported.

DUMP_FILE="${1:?Usage: restore_postgres.sh <dump_file> [--clean]}"
CLEAN_FLAG="${2:-}"
TARGET_URI="${TARGET_DATABASE_URL:-${DATABASE_URL:?Set TARGET_DATABASE_URL}}"
TARGET_URI="${TARGET_URI/postgresql+psycopg:\/\//postgresql:\/\/}"

if [[ ! -f "$DUMP_FILE" ]]; then
  echo "[restore] Error: dump file not found: $DUMP_FILE" >&2
  exit 1
fi

if [[ -f "${DUMP_FILE}.sha256" ]]; then
  echo "[restore] Verifying SHA-256 checksum..."
  sha256sum -c "${DUMP_FILE}.sha256"
fi

DB_NAME="${TARGET_URI##*/}"
DB_NAME="${DB_NAME%%\?*}"
if [[ "$DB_NAME" == "billcraft" && "${ALLOW_PROD_RESTORE:-false}" != "true" ]]; then
  echo "[restore] Refusing to overwrite database 'billcraft' without ALLOW_PROD_RESTORE=true." >&2
  exit 1
fi

RESTORE_ARGS=(--dbname="$TARGET_URI" --no-owner --no-privileges --exit-on-error)
if [[ "$CLEAN_FLAG" == "--clean" ]]; then
  RESTORE_ARGS+=(--clean --if-exists)
fi

echo "[restore] Restoring ${DUMP_FILE} into target database '${DB_NAME}'..."
pg_restore "${RESTORE_ARGS[@]}" "$DUMP_FILE"
echo "[restore] Restore finished successfully."
