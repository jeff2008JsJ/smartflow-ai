#!/bin/sh
set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
UPLOADS_DIR="${UPLOADS_DIR:-/data/uploads}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
STAMP="$(date -u +%Y%m%d-%H%M%S)"

mkdir -p "$BACKUP_DIR"

echo "[backup] Iniciando backup em ${STAMP} (retencao: ${RETENTION_DAYS} dias)"

DB_FILE="${BACKUP_DIR}/db-${STAMP}.dump"
pg_dump \
  -h "${PGHOST:-db}" \
  -p "${PGPORT:-5432}" \
  -U "${PGUSER:-smartflow}" \
  -d "${PGDATABASE:-smartflow}" \
  -Fc \
  -f "$DB_FILE"
echo "[backup] Banco salvo em ${DB_FILE}"

UPLOADS_FILE="${BACKUP_DIR}/uploads-${STAMP}.tar.gz"
if [ -d "$UPLOADS_DIR" ]; then
  tar -czf "$UPLOADS_FILE" -C "$UPLOADS_DIR" .
  echo "[backup] Uploads salvos em ${UPLOADS_FILE}"
else
  echo "[backup] Diretorio ${UPLOADS_DIR} nao encontrado; pulando uploads"
fi

find "$BACKUP_DIR" -maxdepth 1 -type f \
  \( -name 'db-*.dump' -o -name 'uploads-*.tar.gz' \) \
  -mtime "+${RETENTION_DAYS}" -delete

echo "[backup] Concluido com sucesso."
