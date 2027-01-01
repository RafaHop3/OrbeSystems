# Orbe Systems / INHO — Infraestrutura de Resiliência & Failover (Custo Fixo R$ 0)

Este diretório concentra os ativos de alta disponibilidade em camadas gratuitas (Cloudflare Free, GCP Always Free `us-east1` e AWS EC2 `t2.micro`/`t3.micro`).

## 1. Cloudflare Worker — Health Check & Failover DNS (`cloudflare_failover_worker.js`)

- **Cron Trigger:** a cada 2 minutos (`*/2 * * * *`) consulta `https://inho-api.orbesystems.com.br/health` (timeout curto de 5s, espera HTTP 200).
- **Histerese via KV (`FAILOVER_KV`):** só aciona failover após **3 falhas consecutivas** (~6 minutos de indisponibilidade real), evitando flapping. Ao voltar a responder HTTP 200, zera o contador automaticamente.
- **Modo seguro padrão:** `DRY_RUN = "true"` em `wrangler.toml` (simula o failover em log estruturado e avisa no Telegram sem tocar no registro DNS real).

### Deploy seguro do Worker

```bash
cd scripts/infra

# 1. Criar o namespace KV Free Tier e copiar o `id` gerado para `wrangler.toml`
npx wrangler kv namespace create FAILOVER_KV

# 2. Cadastrar segredos via Worker Secrets (nunca commitar no wrangler.toml)
npx wrangler secret put CF_API_TOKEN
npx wrangler secret put CF_ZONE_ID
npx wrangler secret put CF_RECORD_ID
npx wrangler secret put CLOUDRUN_CNAME

# Opcional — alertas no Telegram ao disparar failover (ou simulação DRY-RUN)
npx wrangler secret put TELEGRAM_BOT_TOKEN
npx wrangler secret put TELEGRAM_ADMIN_CHAT_ID

# 3. Publicar primeiro com DRY_RUN="true" (padrão) e acompanhar logs
npx wrangler deploy
npx wrangler tail

# 4. Depois de validar o endpoint standby no Cloud Run, mude DRY_RUN = "false" no wrangler.toml e publique novamente
npx wrangler deploy
```

### Executar testes locais do Worker

```bash
node --test scripts/infra/cloudflare_failover_worker.test.mjs
```

---

## 2. Monitor de Desconexão do Baileys (`inho_backend/services/baileys_monitor.py`)

Monitor leve para `orbe_whatsapp:3001` (consulta `/health` com fallback para `/qr?format=json`) com:
- Log estruturado JSON (`[BAILEYS_MONITOR]`).
- Cooldown anti-spam persistido em disco (`BAILEYS_ALERT_COOLDOWN_SECONDS`, padrão `900s`).
- Alerta opcional via Telegram (`TELEGRAM_BOT_TOKEN` + `TELEGRAM_ADMIN_CHAT_ID`) na queda e na recuperação.

Exemplo de execução via cron (a cada 2 minutos na EC2):

```bash
*/2 * * * * BAILEYS_BASE_URL=http://127.0.0.1:3001 \
  TELEGRAM_BOT_TOKEN=... TELEGRAM_ADMIN_CHAT_ID=... \
  /home/ubuntu/orbe-systems/inho_backend/.venv/bin/python -m services.baileys_monitor
```

---

## 3. Cold Standby do Baileys na VM `e2-micro` (`gcp_cloudrun_and_baileys_standby.sh`)

> **Regra anti-ban do WhatsApp:** NUNCA rode a mesma sessão Baileys simultaneamente na EC2 e na `e2-micro`.

O script `scripts/infra/gcp_cloudrun_and_baileys_standby.sh` possui travas explícitas:
- `--sync-baileys`: verifica remotamente na `e2-micro` se o container `orbe_whatsapp` está **parado** (aborta com erro se estiver rodando), grava marcador `COLD_STANDBY_LOCKED`, envia o backup criptografado AES-256-CBC (PBKDF2 200k iterações) e valida o checksum SHA-256 no destino.
- `--check-standby`: auditoria somente leitura na `e2-micro` (confirma container parado, arquivo criptografado e SHA-256).
- `--activate-standby --confirm-primary-down`: failover controlado que exige confirmação explícita E valida que `PRIMARY_BAILEYS_HEALTH_URL` está offline antes de descriptografar e subir o container standby.

---

## 4. Backup Diário Criptografado do Supabase (`supabase_encrypted_backup_gcs_neon.sh`)

Executa `pg_dump --schema=public --schema=inho --no-owner --no-acl`, criptografa em AES-256-CBC + SHA-256, envia para o bucket GCS (`us-east1`) e valida restore opcional no Neon Free (complementando `.github/workflows/supabase-gcs-backup.yml`).
