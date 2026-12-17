#!/usr/bin/env bash
# Bloco 5.2 — Backup diário criptografado dos schemas public + inho (GCS + restore de validação no Neon Free)
set -euo pipefail

: "${SUPABASE_DIRECT_DB_URL:?Defina SUPABASE_DIRECT_DB_URL (porta 5432)}"
: "${BACKUP_PASSPHRASE:?Defina BACKUP_PASSPHRASE (32+ chars)}"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

DUMP_SQL="$WORK/inho_public_${STAMP}.sql"
ENC_OUT="$WORK/inho_public_${STAMP}.sql.gz.enc"

pg_dump "$SUPABASE_DIRECT_DB_URL" \
  --schema=public --schema=inho \
  --no-owner --no-acl \
  --file="$DUMP_SQL"

gzip -9 -c "$DUMP_SQL" | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:BACKUP_PASSPHRASE -out "$ENC_OUT"
SHA256="$(sha256sum "$ENC_OUT" | awk '{print $1}')"
echo "${SHA256}  $(basename "$ENC_OUT")" > "${ENC_OUT}.sha256"

if [[ -n "${GCS_BACKUP_BUCKET:-}" ]]; then
  gcloud storage cp "$ENC_OUT" "${ENC_OUT}.sha256" "gs://${GCS_BACKUP_BUCKET}/daily/"
fi

if [[ -n "${NEON_VERIFY_DB_URL:-}" ]]; then
  openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:BACKUP_PASSPHRASE -in "$ENC_OUT" | gunzip | psql "$NEON_VERIFY_DB_URL" -v ON_ERROR_STOP=1 >/dev/null
  echo "[OK] Backup ${STAMP} criptografado (SHA256=${SHA256}) e restore validado no Neon."
fi
