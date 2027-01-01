"""
Monitor leve de Healthcheck e Desconexão do Baileys (`orbe_whatsapp:3001`).

Funcionalidades:
- Sonda `GET /health` com fallback automático para `GET /qr?format=json` (timeout curto).
- Emite log estruturado JSON (`[BAILEYS_MONITOR]`).
- Envia alerta opcional via Telegram (`TELEGRAM_BOT_TOKEN` + `TELEGRAM_ADMIN_CHAT_ID` por env vars, nunca hardcoded).
- Aplica cooldown anti-spam persistente (memória + arquivo JSON opcional para execuções via cron).
- Envia aviso único de recuperação quando o Baileys volta ao estado conectado após uma queda.

Uso via CLI / cron:
    python -m services.baileys_monitor
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import httpx

logger = logging.getLogger("inho.baileys_monitor")

DEFAULT_BAILEYS_BASE_URL = "http://orbe_whatsapp:3001"
DEFAULT_TIMEOUT_SECONDS = 5.0
DEFAULT_COOLDOWN_SECONDS = 900.0  # 15 minutos anti-spam

_MEMORY_STATE: Dict[str, Any] = {
    "last_status": "unknown",
    "last_alert_ts": 0.0,
    "consecutive_failures": 0,
}


def _now_iso(now_ts: Optional[float] = None) -> str:
    ts = now_ts if now_ts is not None else time.time()
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def _load_state(state_file: Optional[str]) -> Dict[str, Any]:
    if not state_file:
        return dict(_MEMORY_STATE)
    path = Path(state_file)
    if not path.exists():
        return {"last_status": "unknown", "last_alert_ts": 0.0, "consecutive_failures": 0}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "last_status": str(data.get("last_status", "unknown")),
                "last_alert_ts": float(data.get("last_alert_ts", 0.0)),
                "consecutive_failures": int(data.get("consecutive_failures", 0)),
            }
    except Exception:
        pass
    return {"last_status": "unknown", "last_alert_ts": 0.0, "consecutive_failures": 0}


def _save_state(state_file: Optional[str], state: Dict[str, Any]) -> None:
    if not state_file:
        _MEMORY_STATE.clear()
        _MEMORY_STATE.update(state)
        return
    path = Path(state_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    tmp_path.replace(path)


def reset_baileys_monitor_memory_state() -> None:
    """Reseta o estado em memória (útil para testes unitários)."""
    _MEMORY_STATE.clear()
    _MEMORY_STATE.update({
        "last_status": "unknown",
        "last_alert_ts": 0.0,
        "consecutive_failures": 0,
    })


async def probe_baileys_health(
    base_url: Optional[str] = None,
    *,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> Dict[str, Any]:
    """
    Consulta `orbe_whatsapp:3001/health` (com fallback para `/qr?format=json`).
    Retorna dicionário estruturado com `connected`, `status`, `reason`, `endpoint` e `latency_ms`.
    """
    root = (base_url or os.environ.get("BAILEYS_BASE_URL") or DEFAULT_BAILEYS_BASE_URL).strip().rstrip("/")
    candidates = [f"{root}/health", f"{root}/qr?format=json"]
    started = time.monotonic()
    last_error = "UNREACHABLE"

    client_kwargs: Dict[str, Any] = {"timeout": timeout_seconds}
    if transport is not None:
        client_kwargs["transport"] = transport

    async with httpx.AsyncClient(**client_kwargs) as client:
        for idx, url in enumerate(candidates):
            try:
                resp = await client.get(url, headers={"User-Agent": "Orbe-Baileys-Monitor/1.0"})
                latency_ms = round((time.monotonic() - started) * 1000, 1)
                if resp.status_code == 404 and idx == 0:
                    last_error = "HEALTH_ENDPOINT_NOT_FOUND"
                    continue
                if resp.status_code != 200:
                    return {
                        "connected": False,
                        "status": "http_error",
                        "reason": f"HTTP_{resp.status_code}",
                        "endpoint": url,
                        "latency_ms": latency_ms,
                    }
                data = resp.json()
                connected = bool(data.get("connected"))
                return {
                    "connected": connected,
                    "status": "connected" if connected else "disconnected",
                    "reason": "OK" if connected else "SESSION_DISCONNECTED",
                    "endpoint": url,
                    "latency_ms": latency_ms,
                    "connected_sessions": data.get("connected_sessions", []),
                }
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                break

    latency_ms = round((time.monotonic() - started) * 1000, 1)
    return {
        "connected": False,
        "status": "unreachable",
        "reason": last_error,
        "endpoint": candidates[0],
        "latency_ms": latency_ms,
    }


async def send_telegram_ops_alert(
    message: str,
    *,
    bot_token: Optional[str] = None,
    chat_id: Optional[str] = None,
    timeout_seconds: float = 5.0,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> Dict[str, Any]:
    """Envia alerta operacional no Telegram se `TELEGRAM_BOT_TOKEN` e `TELEGRAM_ADMIN_CHAT_ID` existirem."""
    tok = (bot_token if bot_token is not None else os.environ.get("TELEGRAM_BOT_TOKEN", "")).strip()
    cid = (chat_id if chat_id is not None else os.environ.get("TELEGRAM_ADMIN_CHAT_ID", "")).strip()
    if not tok or not cid:
        return {"sent": False, "reason": "TELEGRAM_UNCONFIGURED"}

    client_kwargs: Dict[str, Any] = {"timeout": timeout_seconds}
    if transport is not None:
        client_kwargs["transport"] = transport

    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            resp = await client.post(
                f"https://api.telegram.org/bot{tok}/sendMessage",
                json={
                    "chat_id": cid,
                    "text": message,
                    "disable_web_page_preview": True,
                },
            )
            return {
                "sent": resp.status_code == 200,
                "status_code": resp.status_code,
                "reason": "SENT" if resp.status_code == 200 else f"TELEGRAM_HTTP_{resp.status_code}",
            }
    except Exception as exc:
        return {"sent": False, "reason": f"{type(exc).__name__}: {exc}"}


async def check_baileys_and_alert(
    *,
    base_url: Optional[str] = None,
    cooldown_seconds: Optional[float] = None,
    state_file: Optional[str] = None,
    now_ts: Optional[float] = None,
    probe_transport: Optional[httpx.AsyncBaseTransport] = None,
    telegram_transport: Optional[httpx.AsyncBaseTransport] = None,
) -> Dict[str, Any]:
    """
    Executa verificação completa do `orbe_whatsapp:3001`, aplica cooldown anti-spam,
    emite log estruturado JSON e dispara alerta Telegram na desconexão ou recuperação.
    """
    eff_cooldown = (
        float(cooldown_seconds)
        if cooldown_seconds is not None
        else float(os.environ.get("BAILEYS_ALERT_COOLDOWN_SECONDS", DEFAULT_COOLDOWN_SECONDS))
    )
    eff_state_file = state_file if state_file is not None else (os.environ.get("BAILEYS_MONITOR_STATE_FILE") or None)
    ts = now_ts if now_ts is not None else time.time()

    state = _load_state(eff_state_file)
    probe = await probe_baileys_health(base_url, transport=probe_transport)

    alert_sent = False
    alert_suppressed_cooldown = False
    alert_reason = "NO_ALERT_NEEDED"
    event_type = "BAILEYS_HEALTHY"

    if probe["connected"]:
        was_down = state.get("last_status") in ("disconnected", "unreachable", "http_error")
        state["last_status"] = "connected"
        state["consecutive_failures"] = 0
        if was_down:
            event_type = "BAILEYS_RECOVERED"
            state["last_alert_ts"] = 0.0
            tg = await send_telegram_ops_alert(
                (
                    f"✅ Orbe WhatsApp (Baileys) RECUPERADO em {probe['endpoint']} "
                    f"({probe['latency_ms']}ms)."
                ),
                transport=telegram_transport,
            )
            alert_sent = bool(tg["sent"])
            alert_reason = str(tg["reason"])
    else:
        state["last_status"] = probe["status"]
        state["consecutive_failures"] = int(state.get("consecutive_failures", 0)) + 1
        elapsed = ts - float(state.get("last_alert_ts", 0.0))
        if float(state.get("last_alert_ts", 0.0)) > 0 and elapsed < eff_cooldown:
            event_type = "BAILEYS_DISCONNECTED_COOLDOWN"
            alert_suppressed_cooldown = True
            alert_reason = f"COOLDOWN_ACTIVE_{int(eff_cooldown - elapsed)}s_REMAINING"
        else:
            event_type = "BAILEYS_DISCONNECTED_ALERT"
            tg = await send_telegram_ops_alert(
                (
                    f"🚨 Orbe WhatsApp (Baileys) DESCONECTADO ({probe['reason']}) em {probe['endpoint']}. "
                    f"Falhas consecutivas: {state['consecutive_failures']}. "
                    "Verifique o QR Code na Central OrBrick ou execute failover controlado para a e2-micro."
                ),
                transport=telegram_transport,
            )
            alert_sent = bool(tg["sent"])
            alert_reason = str(tg["reason"])
            state["last_alert_ts"] = ts

    _save_state(eff_state_file, state)

    payload = {
        "event": event_type,
        "timestamp": _now_iso(ts),
        "connected": probe["connected"],
        "status": probe["status"],
        "reason": probe["reason"],
        "endpoint": probe["endpoint"],
        "latency_ms": probe["latency_ms"],
        "consecutive_failures": state["consecutive_failures"],
        "alert_sent": alert_sent,
        "alert_suppressed_cooldown": alert_suppressed_cooldown,
        "alert_reason": alert_reason,
    }
    log_line = f"[BAILEYS_MONITOR] {json.dumps(payload, ensure_ascii=False)}"
    if probe["connected"]:
        logger.info(log_line)
    else:
        logger.warning(log_line)
    return payload


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    result = asyncio.run(check_baileys_and_alert())
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["connected"] else 2


if __name__ == "__main__":
    sys.exit(main())
