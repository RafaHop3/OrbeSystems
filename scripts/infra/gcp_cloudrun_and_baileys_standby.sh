#!/usr/bin/env bash
# Bloco 5.2 — Provisionamento GCP Free Tier (us-east1: GCS 5 GB + Cloud Run min-instances=0 + sync cold-standby Baileys)
set -euo pipefail

: "${GCP_PROJECT_ID:?Defina GCP_PROJECT_ID}"
REGION="us-east1"

if [[ "${1:-}" == "--sync-baileys" ]]; then
  : "${BAILEYS_SESSION_DIR:?Defina BAILEYS_SESSION_DIR}"
  : "${BACKUP_PASSPHRASE:?Defina BACKUP_PASSPHRASE}"
  : "${E2_MICRO_HOST:?Defina E2_MICRO_HOST}"
  tar -czf - -C "$BAILEYS_SESSION_DIR" . \
    | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:BACKUP_PASSPHRASE \
    | ssh "$E2_MICRO_HOST" "cat > /var/backups/orbe_whatsapp_standby.tar.gz.enc && chmod 600 /var/backups/orbe_whatsapp_standby.tar.gz.enc"
  echo "[OK] Sessão Baileys sincronizada criptografada (container cold standby permanece parado até failover)."
  exit 0
fi

echo "Comandos auditáveis (execute após autenticar gcloud e configurar alerta de orçamento US$ 1,00 no Billing):"
cat <<EOF
gcloud storage buckets create gs://${GCP_PROJECT_ID}-inho-vault --project=${GCP_PROJECT_ID} --location=${REGION} --uniform-bucket-level-access
gcloud run deploy inho-backend-standby \\
  --project=${GCP_PROJECT_ID} --region=${REGION} \\
  --source=./inho_backend \\
  --min-instances=0 --max-instances=2 --memory=512Mi --cpu=1 \\
  --set-env-vars="APP_ENV=production"
EOF
