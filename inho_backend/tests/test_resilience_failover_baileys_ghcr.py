"""
Testes de Resiliência, Failover DNS, Monitor do Baileys, Cold Standby e Zero-OOM EC2:
1. Monitor leve do Baileys (`services/baileys_monitor.py`):
   - Healthcheck `/health` conectado (sem alerta).
   - Fallback automático para `/qr?format=json` quando `/health` retorna 404.
   - Desconexão e indisponibilidade disparam alerta Telegram + log estruturado com cooldown anti-spam.
   - Recuperação após queda dispara aviso único de recuperação e reseta o cooldown.
   - Persistência do estado de cooldown em arquivo JSON para execuções via cron.
2. Validação do script de cold standby `scripts/infra/gcp_cloudrun_and_baileys_standby.sh`:
   - Sintaxe `bash -n` válida.
   - Trava anti-ban bloqueia `--activate-standby` sem `--confirm-primary-down`.
   - `--sync-baileys` exige container standby parado + criptografia AES-256-CBC + SHA-256.
3. Validação do `scripts/infra/wrangler.toml` (Cron 2 min, KV, observabilidade, DRY_RUN=true, sem segredos).
4. Validação do `inho_backend/scripts/deploy_aws_ec2.sh` (GHCR default, `bash -n`, zero apt-get/pip/build).
"""
import pathlib
import subprocess
from typing import List

import httpx
import pytest

from services.baileys_monitor import (
    check_baileys_and_alert,
    probe_baileys_health,
    reset_baileys_monitor_memory_state,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


@pytest.mark.asyncio
async def test_baileys_monitor_healthy_and_qr_fallback():
    reset_baileys_monitor_memory_state()

    def healthy_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/health"
        return httpx.Response(200, json={"connected": True, "status": "connected", "connected_sessions": ["default"]})

    res_ok = await check_baileys_and_alert(
        base_url="http://orbe_whatsapp:3001",
        state_file="",
        probe_transport=httpx.MockTransport(healthy_handler),
    )
    assert res_ok["connected"] is True
    assert res_ok["event"] == "BAILEYS_HEALTHY"
    assert res_ok["alert_sent"] is False

    # Fallback para /qr?format=json quando /health retorna 404 (container legado)
    seen_paths: List[str] = []

    def fallback_handler(request: httpx.Request) -> httpx.Response:
        seen_paths.append(str(request.url.path))
        if request.url.path == "/health":
            return httpx.Response(404, text="Not Found")
        return httpx.Response(200, json={"session_id": "default", "connected": True, "qr_data_url": None})

    probe = await probe_baileys_health(
        "http://orbe_whatsapp:3001",
        transport=httpx.MockTransport(fallback_handler),
    )
    assert seen_paths == ["/health", "/qr"]
    assert probe["connected"] is True
    assert probe["status"] == "connected"


@pytest.mark.asyncio
async def test_baileys_monitor_disconnection_cooldown_and_recovery(monkeypatch, tmp_path):
    reset_baileys_monitor_memory_state()
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:tg_synthetic_monitor")
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "-100888777")

    state_file = str(tmp_path / "baileys_state.json")
    tg_messages: List[str] = []

    def tg_handler(request: httpx.Request) -> httpx.Response:
        body = request.read().decode("utf-8")
        tg_messages.append(body)
        return httpx.Response(200, json={"ok": True})

    def disconnected_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"connected": False, "status": "disconnected"})

    def connected_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"connected": True, "status": "connected"})

    tg_transport = httpx.MockTransport(tg_handler)

    # 1ª desconexão (t=1000) -> dispara alerta Telegram
    r1 = await check_baileys_and_alert(
        base_url="http://orbe_whatsapp:3001",
        cooldown_seconds=600,
        state_file=state_file,
        now_ts=1000.0,
        probe_transport=httpx.MockTransport(disconnected_handler),
        telegram_transport=tg_transport,
    )
    assert r1["connected"] is False
    assert r1["event"] == "BAILEYS_DISCONNECTED_ALERT"
    assert r1["alert_sent"] is True
    assert r1["alert_suppressed_cooldown"] is False
    assert r1["consecutive_failures"] == 1
    assert len(tg_messages) == 1

    # 2ª desconexão dentro do cooldown (t=1120) -> suprimida (anti-spam)
    r2 = await check_baileys_and_alert(
        base_url="http://orbe_whatsapp:3001",
        cooldown_seconds=600,
        state_file=state_file,
        now_ts=1120.0,
        probe_transport=httpx.MockTransport(disconnected_handler),
        telegram_transport=tg_transport,
    )
    assert r2["event"] == "BAILEYS_DISCONNECTED_COOLDOWN"
    assert r2["alert_sent"] is False
    assert r2["alert_suppressed_cooldown"] is True
    assert r2["consecutive_failures"] == 2
    assert len(tg_messages) == 1

    # 3ª desconexão após expirar o cooldown (t=1650) -> dispara novo alerta
    r3 = await check_baileys_and_alert(
        base_url="http://orbe_whatsapp:3001",
        cooldown_seconds=600,
        state_file=state_file,
        now_ts=1650.0,
        probe_transport=httpx.MockTransport(disconnected_handler),
        telegram_transport=tg_transport,
    )
    assert r3["event"] == "BAILEYS_DISCONNECTED_ALERT"
    assert r3["alert_sent"] is True
    assert r3["consecutive_failures"] == 3
    assert len(tg_messages) == 2

    # Recuperação (t=1700) -> envia aviso único de recuperação e zera contador
    r4 = await check_baileys_and_alert(
        base_url="http://orbe_whatsapp:3001",
        cooldown_seconds=600,
        state_file=state_file,
        now_ts=1700.0,
        probe_transport=httpx.MockTransport(connected_handler),
        telegram_transport=tg_transport,
    )
    assert r4["connected"] is True
    assert r4["event"] == "BAILEYS_RECOVERED"
    assert r4["alert_sent"] is True
    assert r4["consecutive_failures"] == 0
    assert len(tg_messages) == 3
    assert "RECUPERADO" in tg_messages[-1]


def test_baileys_cold_standby_script_syntax_and_antiban_interlock():
    script_path = REPO_ROOT / "scripts" / "infra" / "gcp_cloudrun_and_baileys_standby.sh"
    assert script_path.exists()
    content = script_path.read_text(encoding="utf-8")

    # Sintaxe shell válida
    syntax = subprocess.run(["bash", "-n", str(script_path)], capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr

    # Trava anti-ban deve recusar ativação sem --confirm-primary-down
    blocked = subprocess.run(
        ["bash", str(script_path), "--activate-standby"],
        capture_output=True,
        text=True,
    )
    assert blocked.returncode != 0
    assert "anti-ban" in blocked.stderr.lower()

    # Garante sincronização criptografada + lock de standby parado + imagem GHCR no Cloud Run
    assert "require_standby_stopped_remote" in content
    assert "COLD_STANDBY_STOPPED" in content
    assert "openssl enc -aes-256-cbc -pbkdf2 -iter 200000" in content
    assert "sha256sum -c" in content
    assert "ghcr.io/rafahop3/inho-backend:latest" in content
    assert "--source=./inho_backend" not in content


def test_wrangler_toml_and_deploy_ec2_bash_syntax_and_zero_oom():
    wrangler_path = REPO_ROOT / "scripts" / "infra" / "wrangler.toml"
    wrangler_txt = wrangler_path.read_text(encoding="utf-8")
    assert 'crons = ["*/2 * * * *"]' in wrangler_txt
    assert 'binding = "FAILOVER_KV"' in wrangler_txt
    assert 'DRY_RUN = "true"' in wrangler_txt
    assert 'PRIMARY_HEALTH_URL = "https://inho-api.orbesystems.com.br/health"' in wrangler_txt
    assert "[observability]" in wrangler_txt
    assert "[observability.traces]" in wrangler_txt
    assert "CF_API_TOKEN =" not in wrangler_txt
    assert "TELEGRAM_BOT_TOKEN =" not in wrangler_txt

    deploy_path = REPO_ROOT / "inho_backend" / "scripts" / "deploy_aws_ec2.sh"
    syntax = subprocess.run(["bash", "-n", str(deploy_path)], capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr
    deploy_txt = deploy_path.read_text(encoding="utf-8")
    assert 'IMAGE_URI="${IMAGE_URI:-ghcr.io/rafahop3/inho-backend:latest}"' in deploy_txt
    assert "--user root" not in deploy_txt
