import asyncio
import logging
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from typing import Any, Dict, Optional

import httpx

logger = logging.getLogger("inho")


def format_whatsapp_phone(raw_phone: str) -> str:
    """
    Sanitiza e padroniza números de telefone para compatibilidade EXATA com o WhatsApp Baileys.
    Regras aplicadas:
    1. Retira parênteses, traços e espaços (+55 (11) 90000-0000 -> 551100000000)
    2. Adiciona DDI '55' caso o número chegue sem ele.
    3. Trata a regra do Nono Dígito para DDDs brasileiros no Baileys (13 dígitos -> 12 dígitos).
    """
    if not raw_phone:
        return ""

    # 1. Remove qualquer caractere não-numérico
    digits = re.sub(r'\D', '', raw_phone)

    # 2. Se o cliente salvou no CRM sem o código do país DDI (ex: 11900000000 ou 1100000000)
    if len(digits) in [10, 11]:
        digits = "55" + digits

    # 3. Se for 13 dígitos no padrão Orbe/Baileys com '55' no início e '9' extra
    # Regra do 9º Dígito: Removemos a 5ª casa para forçar o padrão 12-chars de API
    if len(digits) == 13 and digits.startswith("55"):
        digits = digits[:4] + digits[5:]

    return digits


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def _resolve_smtp_config() -> Dict[str, Any]:
    """
    Lê configuração SMTP exclusivamente de variáveis de ambiente (sem credenciais hardcoded).
    Suporta STARTTLS (porta 587) e SSL implícito (porta 465) para o domínio orbesystems.com.br.
    """
    host = os.environ.get("SMTP_HOST", "").strip()
    use_ssl = _env_bool("SMTP_USE_SSL", False)
    default_port = 465 if use_ssl else 587
    raw_port = os.environ.get("SMTP_PORT", "").strip()
    try:
        port = int(raw_port) if raw_port else default_port
    except ValueError:
        port = default_port
    if port == 465:
        use_ssl = True

    use_tls = False if use_ssl else _env_bool("SMTP_USE_TLS", True)
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASSWORD", "")
    from_email = (
        os.environ.get("SMTP_FROM_EMAIL", "").strip()
        or (user if "@" in user else "")
        or "faturamento@orbesystems.com.br"
    )
    from_name = os.environ.get("SMTP_FROM_NAME", "").strip() or "Orbe Systems"
    raw_timeout = os.environ.get("SMTP_TIMEOUT", "").strip()
    try:
        timeout = float(raw_timeout) if raw_timeout else 10.0
    except ValueError:
        timeout = 10.0

    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "from_email": from_email,
        "from_name": from_name,
        "use_ssl": use_ssl,
        "use_tls": use_tls,
        "timeout": timeout,
    }


def _send_smtp_message_sync(cfg: Dict[str, Any], message: EmailMessage) -> None:
    """Executa o envio síncrono via smtplib com verificação TLS/SSL padrão."""
    tls_context = ssl.create_default_context()
    if cfg["use_ssl"]:
        with smtplib.SMTP_SSL(
            cfg["host"],
            cfg["port"],
            timeout=cfg["timeout"],
            context=tls_context,
        ) as server:
            server.ehlo()
            if cfg["user"] and cfg["password"]:
                server.login(cfg["user"], cfg["password"])
            server.send_message(message)
    else:
        with smtplib.SMTP(cfg["host"], cfg["port"], timeout=cfg["timeout"]) as server:
            server.ehlo()
            if cfg["use_tls"]:
                server.starttls(context=tls_context)
                server.ehlo()
            if cfg["user"] and cfg["password"]:
                server.login(cfg["user"], cfg["password"])
            server.send_message(message)


async def async_send_smtp_email(
    to_email: str,
    subject: str,
    body_text: str,
    *,
    reply_to: Optional[str] = None,
    html_body: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Envia e-mail transacional real via SMTP (STARTTLS/SSL) configurado por variáveis de ambiente.
    Nunca utiliza credenciais hardcoded e nunca simula envio quando SMTP_HOST não está configurado.
    """
    recipient = (to_email or "").strip()
    if not recipient or "@" not in recipient:
        return {
            "status": "INVALID_RECIPIENT",
            "recipient": recipient,
            "error": "Endereço de e-mail destinatário ausente ou inválido.",
        }

    cfg = _resolve_smtp_config()
    if not cfg["host"]:
        logger.warning(
            "[SMTP] Envio ignorado para %s: SMTP_HOST não configurado no ambiente.",
            recipient,
        )
        return {
            "status": "SKIPPED_UNCONFIGURED",
            "recipient": recipient,
            "error": "SMTP_HOST não configurado.",
        }

    msg = EmailMessage()
    msg["From"] = formataddr((cfg["from_name"], cfg["from_email"]))
    msg["To"] = recipient
    msg["Subject"] = subject
    if reply_to and "@" in reply_to:
        msg["Reply-To"] = reply_to.strip()
    msg.set_content(body_text)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    try:
        await asyncio.to_thread(_send_smtp_message_sync, cfg, msg)
        logger.info(
            "[SMTP] E-mail transacional enviado para %s via %s:%s (ssl=%s, starttls=%s).",
            recipient,
            cfg["host"],
            cfg["port"],
            cfg["use_ssl"],
            cfg["use_tls"],
        )
        return {
            "status": "SENT",
            "recipient": recipient,
            "host": cfg["host"],
            "port": cfg["port"],
            "from_email": cfg["from_email"],
        }
    except Exception as exc:
        logger.error(
            "[SMTP] Falha ao enviar e-mail para %s via %s:%s: %s",
            recipient,
            cfg["host"],
            cfg["port"],
            exc,
        )
        return {
            "status": "FAILED",
            "recipient": recipient,
            "host": cfg["host"],
            "port": cfg["port"],
            "error": str(exc),
        }


async def async_dispatch_whatsapp_receipt(phone: str, customer_name: str, amount: float, business_name: str):
    """
    Despacha notificação via WhatsApp Baileys.
    Implementa um mecanismo de redundância (Dual-Dispatch) para garantir envio
    tentando com o prefixo 55 e sem o prefixo 55 (Tratamento para instabilidades de rota do Meta).
    """
    if not phone:
        return

    clean_phone = format_whatsapp_phone(phone)
    if not clean_phone:
        return

    fallback_phone = clean_phone[2:] if clean_phone.startswith('55') and len(clean_phone) > 10 else clean_phone
    variations = list(set([clean_phone, fallback_phone]))

    baileys_url = os.environ.get("BAILEYS_INTERNAL_URL", "http://127.0.0.1:3001/send")
    msg_text = (
        f"Olá {customer_name}! Confirmamos o recebimento automático de "
        f"R${float(amount):.2f} registrado por {business_name}."
    )

    async with httpx.AsyncClient() as client:
        for number_variant in variations:
            payload = {
                "phone": number_variant,
                "message": msg_text,
            }
            try:
                response = await client.post(baileys_url, json=payload, timeout=5.0)
                if response.status_code == 200:
                    logger.info("Recibo WhatsApp enviado com sucesso para: %s", number_variant)
                else:
                    logger.warning("Falha no envio WhatsApp para %s: %s", number_variant, response.status_code)
            except Exception as exc:
                logger.error("Erro no dispatch WhatsApp (variante %s): %s", number_variant, exc)


async def async_dispatch_email_receipt(
    email: str,
    customer_name: str,
    amount: float,
    business_name: str,
) -> Dict[str, Any]:
    """
    Despacha recibo de pagamento real via SMTP configurável por variáveis de ambiente
    para o domínio orbesystems.com.br (STARTTLS/SSL, sem credenciais hardcoded).
    """
    if not email:
        return {"status": "INVALID_RECIPIENT", "recipient": ""}

    amt_brl = f"R$ {float(amount):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    subject = f"Comprovante de Pagamento — {business_name}"
    body_text = (
        f"Olá, {customer_name}!\n\n"
        f"Confirmamos o recebimento automático do pagamento no valor de {amt_brl}, "
        f"registrado por {business_name}.\n\n"
        "Este e-mail foi enviado automaticamente pela infraestrutura Orbe Systems (orbesystems.com.br).\n"
    )
    return await async_send_smtp_email(
        to_email=email,
        subject=subject,
        body_text=body_text,
    )
