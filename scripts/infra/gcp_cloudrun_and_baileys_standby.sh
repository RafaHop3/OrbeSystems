#!/usr/bin/env bash
# ==============================================================================
# Bloco 5.2 — GCP Always Free (us-east1) + Cold Standby Criptografado do Baileys
# ==============================================================================
# Regras invioláveis:
# 1. Custo fixo R$ 0: região us-east1, Cloud Run min-instances=0 direto do ghcr.io
#    (sem Artifact Registry) e VM e2-micro com disco pd-standard 30 GB + swap 2 GB.
# 2. Anti-ban WhatsApp: o container `orbe_whatsapp` na e2-micro DEVE permanecer
#    PARADO durante o sync e em operação normal. Só pode subir em failover
#    explícito com confirmação de que a EC2 primária está offline.
# ==============================================================================
set -euo pipefail

REGION="us-east1"
STANDBY_CONTAINER_NAME="${STANDBY_CONTAINER_NAME:-orbe_whatsapp}"
STANDBY_BACKUP_DIR="${STANDBY_BACKUP_DIR:-/var/backups}"
STANDBY_BACKUP_FILE="${STANDBY_BACKUP_DIR}/orbe_whatsapp_standby.tar.gz.enc"
STANDBY_LOCK_FILE="${STANDBY_BACKUP_DIR}/orbe_whatsapp_standby.LOCKED"
STANDBY_AUTH_DIR="${STANDBY_AUTH_DIR:-/opt/orbe-standby/auth_info_baileys}"
IMAGE_URI="${IMAGE_URI:-ghcr.io/rafahop3/inho-backend:latest}"

MODE="${1:-help}"

require_standby_stopped_remote() {
  local host="$1"
  local running_name
  running_name="$(ssh -o BatchMode=yes -o ConnectTimeout=10 "$host" \
    "docker ps --filter name=^/${STANDBY_CONTAINER_NAME}\$ --format '{{.Names}}' 2>/dev/null || true")"
  if [[ -n "$running_name" ]]; then
    echo "[ABORT] Container standby '${STANDBY_CONTAINER_NAME}' está EM EXECUÇÃO em ${host}!" >&2
    echo "        Regra anti-ban WhatsApp: pare o standby antes de sincronizar para evitar sessão duplicada." >&2
    exit 1
  fi
}

if [[ "$MODE" == "--sync-baileys" ]]; then
  : "${BAILEYS_SESSION_DIR:?Defina BAILEYS_SESSION_DIR (ex: /home/ubuntu/orbe-systems/whatsapp_bot/auth_info_baileys)}"
  : "${BACKUP_PASSPHRASE:?Defina BACKUP_PASSPHRASE (mínimo 16 caracteres)}"
  : "${E2_MICRO_HOST:?Defina E2_MICRO_HOST (ex: ubuntu@<IP_E2_MICRO>)}"

  if [[ ! -d "$BAILEYS_SESSION_DIR" ]]; then
    echo "[ERRO] Diretório de sessão Baileys não encontrado: $BAILEYS_SESSION_DIR" >&2
    exit 1
  fi
  if [[ ${#BACKUP_PASSPHRASE} -lt 16 ]]; then
    echo "[ERRO] BACKUP_PASSPHRASE deve ter ao menos 16 caracteres." >&2
    exit 1
  fi

  # Trava explícita anti-ban: confirma que o container standby está PARADO na e2-micro
  require_standby_stopped_remote "$E2_MICRO_HOST"

  WORK_DIR="$(mktemp -d)"
  trap 'rm -rf "$WORK_DIR"' EXIT
  LOCAL_ENC="$WORK_DIR/orbe_whatsapp_standby.tar.gz.enc"

  tar -czf - -C "$BAILEYS_SESSION_DIR" . \
    | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:BACKUP_PASSPHRASE -out "$LOCAL_ENC"
  LOCAL_SHA256="$(sha256sum "$LOCAL_ENC" | awk '{print $1}')"

  ssh -o BatchMode=yes -o ConnectTimeout=10 "$E2_MICRO_HOST" \
    "mkdir -p '${STANDBY_BACKUP_DIR}' && printf 'COLD_STANDBY_STOPPED\n' > '${STANDBY_LOCK_FILE}' && chmod 600 '${STANDBY_LOCK_FILE}'"

  ssh -o BatchMode=yes -o ConnectTimeout=10 "$E2_MICRO_HOST" \
    "cat > '${STANDBY_BACKUP_FILE}.tmp' && chmod 600 '${STANDBY_BACKUP_FILE}.tmp' && mv -f '${STANDBY_BACKUP_FILE}.tmp' '${STANDBY_BACKUP_FILE}'" \
    < "$LOCAL_ENC"

  ssh -o BatchMode=yes -o ConnectTimeout=10 "$E2_MICRO_HOST" \
    "printf '%s  %s\n' '${LOCAL_SHA256}' '${STANDBY_BACKUP_FILE}' > '${STANDBY_BACKUP_FILE}.sha256' && chmod 600 '${STANDBY_BACKUP_FILE}.sha256' && sha256sum -c '${STANDBY_BACKUP_FILE}.sha256'"

  # Confirma novamente que o container permanece parado após o sync
  require_standby_stopped_remote "$E2_MICRO_HOST"

  echo "[OK] Sessão Baileys sincronizada criptografada (SHA256=${LOCAL_SHA256})."
  echo "[LOCK] Container '${STANDBY_CONTAINER_NAME}' confirmado PARADO na e2-micro até failover controlado."
  exit 0
fi

if [[ "$MODE" == "--check-standby" ]]; then
  : "${E2_MICRO_HOST:?Defina E2_MICRO_HOST}"
  require_standby_stopped_remote "$E2_MICRO_HOST"
  ssh -o BatchMode=yes -o ConnectTimeout=10 "$E2_MICRO_HOST" \
    "test -f '${STANDBY_LOCK_FILE}' && test -f '${STANDBY_BACKUP_FILE}' && sha256sum -c '${STANDBY_BACKUP_FILE}.sha256'"
  echo "[OK] Cold standby íntegro em ${E2_MICRO_HOST}: container '${STANDBY_CONTAINER_NAME}' parado, lock ativo e SHA-256 válido."
  exit 0
fi

if [[ "$MODE" == "--activate-standby" ]]; then
  CONFIRM_FLAG="${2:-}"
  if [[ "$CONFIRM_FLAG" != "--confirm-primary-down" ]]; then
    echo "[ABORT] Failover bloqueado por trava anti-ban!" >&2
    echo "        Para ativar o Baileys na e2-micro, confirme explicitamente que a EC2 primária está parada:" >&2
    echo "        $0 --activate-standby --confirm-primary-down" >&2
    exit 1
  fi

  : "${E2_MICRO_HOST:?Defina E2_MICRO_HOST}"
  : "${BACKUP_PASSPHRASE:?Defina BACKUP_PASSPHRASE}"

  # Dupla checagem: se PRIMARY_BAILEYS_HEALTH_URL ainda responder conectado, aborta para evitar ban
  if [[ -n "${PRIMARY_BAILEYS_HEALTH_URL:-}" ]]; then
    if curl -fsS --max-time 4 "$PRIMARY_BAILEYS_HEALTH_URL" | grep -q '"connected":true'; then
      echo "[ABORT] O Baileys primário (${PRIMARY_BAILEYS_HEALTH_URL}) AINDA está conectado!" >&2
      echo "        Desligue o container primário antes de ativar o standby." >&2
      exit 1
    fi
  fi

  ssh -o BatchMode=yes -o ConnectTimeout=10 "$E2_MICRO_HOST" \
    "set -euo pipefail; \
     sha256sum -c '${STANDBY_BACKUP_FILE}.sha256'; \
     mkdir -p '${STANDBY_AUTH_DIR}'; \
     openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass stdin -in '${STANDBY_BACKUP_FILE}' | tar -xzf - -C '${STANDBY_AUTH_DIR}'; \
     rm -f '${STANDBY_LOCK_FILE}'; \
     docker start '${STANDBY_CONTAINER_NAME}'" \
    <<< "$BACKUP_PASSPHRASE"

  echo "[OK] Failover controlado concluído: '${STANDBY_CONTAINER_NAME}' iniciado em ${E2_MICRO_HOST}."
  exit 0
fi

: "${GCP_PROJECT_ID:=orbe-inho-prod-2026}"
echo "Comandos auditáveis GCP Always Free (execute somente após ativar alerta de orçamento US\$ 1,00 no Billing):"
cat <<EOF
# 1. Bucket GCS Always Free (us-east1, STANDARD, < 5 GB, acesso público bloqueado)
gcloud storage buckets create gs://${GCP_PROJECT_ID}-inho-vault \\
  --project=${GCP_PROJECT_ID} --location=${REGION} --default-storage-class=STANDARD \\
  --uniform-bucket-level-access --public-access-prevention

# 2. Cloud Run Standby direto do GHCR (min-instances=0, ZERO Artifact Registry)
gcloud run deploy inho-backend-standby \\
  --project=${GCP_PROJECT_ID} --region=${REGION} \\
  --image=${IMAGE_URI} \\
  --min-instances=0 --max-instances=1 --memory=512Mi --cpu=1 \\
  --set-env-vars="APP_ENV=production,ENV=production,SCHEMA=inho"

# 3. VM e2-micro Standby (us-east1, disco pd-standard 30 GB + swap 2 GB, container Baileys PARADO)
gcloud compute instances create orbe-whatsapp-standby \\
  --project=${GCP_PROJECT_ID} --zone=${REGION}-b \\
  --machine-type=e2-micro --boot-disk-type=pd-standard --boot-disk-size=30GB
EOF
