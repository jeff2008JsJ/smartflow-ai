#!/bin/sh
set -eu

if [ "$#" -lt 1 ]; then
  echo "Uso: $0 <caminho-db.dump> [caminho-uploads.tar.gz]" >&2
  exit 1
fi

DB_FILE="$1"
UPLOADS_FILE="${2:-}"
UPLOADS_DIR="${UPLOADS_DIR:-/data/uploads}"

if [ ! -f "$DB_FILE" ]; then
  echo "[restore] Arquivo de banco nao encontrado: ${DB_FILE}" >&2
  exit 1
fi

echo "[restore] Restaurando banco a partir de ${DB_FILE}..."
pg_restore \
  --clean \
  --if-exists \
  --no-owner \
  -h "${PGHOST:-db}" \
  -p "${PGPORT:-5432}" \
  -U "${PGUSER:-smartflow}" \
  -d "${PGDATABASE:-smartflow}" \
  "$DB_FILE"

if [ -n "$UPLOADS_FILE" ]; then
  if [ ! -f "$UPLOADS_FILE" ]; then
    echo "[restore] Arquivo de uploads nao encontrado: ${UPLOADS_FILE}" >&2
    exit 1
  fi
  echo "[restore] Restaurando uploads em ${UPLOADS_DIR}..."
  mkdir -p "$UPLOADS_DIR"
  tar -xzf "$UPLOADS_FILE" -C "$UPLOADS_DIR"
fi

echo "[restore] Restauracao concluida."
