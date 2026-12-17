"""
INHO – Payment Gateway Service: Asaas PIX & Boleto + Webhook Fail-Closed Idempotente (Onda 2)
- Emissão real de PIX Dinâmico (EMV Copia-e-Cola + QR Code Base64) e Boleto Registrado via Asaas API v3;
- Validação criptográfica fail-closed do header `asaas-access-token` com `hmac.compare_digest`;
- Idempotência estrita em `inho.webhook_events` (`provider_event_id UNIQUE`) + `SELECT ... FOR UPDATE`;
- Cascata automática: PIX/Boleto pago -> Baixa automática -> Emissão NFS-e Nacional -> Envio no OrBrick.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

import httpx
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.idempotency import claim_orbrick_dispatch_once
from core.security import decrypt_secret, encrypt_secret
from models.models import (
    AuditAction,
    BankIntegration,
    BillingInvoice,
    BillingStatus,
    Business,
    Cooperado,
    CooperadoStatus,
    FiscalVault,
    OmnichannelLog,
    OmnichannelStatus,
    PaymentMethod,
    WebhookEvent,
)
from services.audit import write_audit
from services.messaging import async_dispatch_email_receipt, async_dispatch_whatsapp_receipt, format_whatsapp_phone

logger = logging.getLogger("inho.asaas")


def _clean_secret(val: Optional[str]) -> str:
    if not val:
        return ""
    s = str(val).strip()
    if len(s) >= 2 and ((s[0] == "'" and s[-1] == "'") or (s[0] == '"' and s[-1] == '"')):
        s = s[1:-1].strip()
    if "$$aact" in s or "$$aach" in s:
        s = s.replace("$$", "$")
    return s


def _digits_only(val: Optional[str]) -> str:
    return re.sub(r"\D", "", val or "")


async def resolve_asaas_api_key(db: AsyncSession, business_id: Optional[str] = None) -> str:
    """
    Resolve a API Key Asaas priorizando o Cofre MultiFernet do tenant (`FiscalVault` / `BankIntegration`)
    com fallback para `ASAAS_API_KEY` do ambiente.
    """
    if business_id:
        vault = (
            await db.execute(
                select(FiscalVault).where(
                    FiscalVault.business_id == str(business_id),
                    FiscalVault.is_active == True,  # noqa: E712
                )
            )
        ).scalar_one_or_none()
        if vault and vault.asaas_api_key_encrypted:
            dec = _clean_secret(decrypt_secret(vault.asaas_api_key_encrypted))
            if dec:
                return dec

        bank_int = (
            await db.execute(
                select(BankIntegration).where(
                    BankIntegration.business_id == str(business_id),
                    BankIntegration.bank_name == "ASAAS",
                    BankIntegration.is_active == True,  # noqa: E712
                )
            )
        ).scalars().first()
        if bank_int and bank_int.api_key_encrypted:
            dec = _clean_secret(decrypt_secret(bank_int.api_key_encrypted))
            if dec:
                return dec

    env_key = _clean_secret(os.environ.get("ASAAS_API_KEY") or getattr(settings, "ASAAS_API_KEY", ""))
    return env_key


async def save_tenant_asaas_credentials(
    db: AsyncSession,
    *,
    business_id: str,
    api_key: Optional[str] = None,
    webhook_secret: Optional[str] = None,
) -> FiscalVault:
    """Criptografa e persiste credenciais Asaas no Cofre MultiFernet do tenant."""
    vault = (
        await db.execute(select(FiscalVault).where(FiscalVault.business_id == str(business_id)))
    ).scalar_one_or_none()
    if vault is None:
        vault = FiscalVault(business_id=str(business_id))
        db.add(vault)

    clean_api = _clean_secret(api_key)
    clean_wh = _clean_secret(webhook_secret)
    if clean_api:
        vault.asaas_api_key_encrypted = encrypt_secret(clean_api)
        # Mantém BankIntegration espelhada para visibilidade no painel bancário
        bi = (
            await db.execute(
                select(BankIntegration).where(
                    BankIntegration.business_id == str(business_id),
                    BankIntegration.bank_name == "ASAAS",
                )
            )
        ).scalars().first()
        if bi is None:
            bi = BankIntegration(
                business_id=str(business_id),
                bank_name="ASAAS",
                api_key_encrypted=vault.asaas_api_key_encrypted,
                webhook_url="https://inho-api.orbesystems.com.br/api/v1/webhooks/asaas",
                is_active=True,
            )
            db.add(bi)
        else:
            bi.api_key_encrypted = vault.asaas_api_key_encrypted
            bi.is_active = True

    if clean_wh:
        vault.asaas_webhook_secret_encrypted = encrypt_secret(clean_wh)

    await db.flush()
    return vault


async def verify_asaas_connection(api_key: str, *, base_url: Optional[str] = None) -> dict:
    """Testa conectividade autenticada com `GET /myAccount` na API v3 do Asaas."""
    clean_key = _clean_secret(api_key)
    if not clean_key:
        raise HTTPException(status_code=400, detail="API Key do Asaas não informada.")

    url_root = (base_url or os.environ.get("ASAAS_BASE_URL") or settings.ASAAS_BASE_URL).rstrip("/")
    headers = {
        "access_token": clean_key,
        "Content-Type": "application/json",
        "User-Agent": "INHO-ERP-OrbeSystems/2.0",
    }
    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.get(f"{url_root}/myAccount", headers=headers)
    if resp.status_code != 200:
        raise HTTPException(
            status_code=400,
            detail=f"Falha ao validar API Key no Asaas (HTTP {resp.status_code}). Verifique a chave.",
        )
    data = resp.json()
    return {
        "connected": True,
        "commercial_name": data.get("commercialName") or data.get("name"),
        "cpf_cnpj": data.get("cpfCnpj"),
        "email": data.get("email"),
        "wallet_id": data.get("walletId"),
    }


async def create_asaas_charge_for_invoice(
    db: AsyncSession,
    invoice: BillingInvoice,
    *,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    http_transport: Optional[httpx.AsyncBaseTransport] = None,
    billing_type_override: Optional[str] = None,
) -> dict:
    """
    Cria cliente (se necessário) e cobrança PIX ou Boleto Registrado no Asaas para uma `BillingInvoice`,
    preenchendo `external_payment_id`, `external_invoice_url`, `pix_code` (EMV real) e `pix_qr_url`.
    """
    resolved_key = _clean_secret(api_key) or await resolve_asaas_api_key(db, str(invoice.business_id))
    if not resolved_key:
        raise HTTPException(
            status_code=400,
            detail="Credencial Asaas não configurada para esta empresa nem no ambiente global.",
        )

    # Se a fatura já possui cobrança externa gerada, retorna de forma idempotente
    if getattr(invoice, "external_payment_id", None) and invoice.pix_code:
        return {
            "idempotent_replay": True,
            "external_payment_id": invoice.external_payment_id,
            "pix_code": invoice.pix_code,
            "pix_qr_url": invoice.pix_qr_url,
            "invoice_url": getattr(invoice, "external_invoice_url", None),
        }

    doc_digits = _digits_only(invoice.customer_doc)
    if len(doc_digits) not in (11, 14):
        raise HTTPException(
            status_code=422,
            detail="CPF (11 dígitos) ou CNPJ (14 dígitos) do cliente é obrigatório para gerar PIX/Boleto real no Asaas.",
        )

    url_root = (base_url or os.environ.get("ASAAS_BASE_URL") or settings.ASAAS_BASE_URL).rstrip("/")
    headers = {
        "access_token": resolved_key,
        "Content-Type": "application/json",
        "User-Agent": "INHO-ERP-OrbeSystems/2.0",
    }

    method_val = (
        billing_type_override
        or (
            invoice.payment_method.value
            if hasattr(invoice.payment_method, "value")
            else str(invoice.payment_method or "PIX")
        )
    ).upper()
    billing_type = "BOLETO" if method_val == "BOLETO" else "PIX"

    due_dt = invoice.due_date or datetime.now(timezone.utc)
    today_utc = datetime.now(timezone.utc).date()
    due_date_str = max(due_dt.date(), today_utc).strftime("%Y-%m-%d")
    value_float = float(Decimal(str(invoice.amount)).quantize(Decimal("0.01")))

    client_kwargs: dict[str, Any] = {"timeout": 15.0}
    if http_transport is not None:
        client_kwargs["transport"] = http_transport

    async with httpx.AsyncClient(**client_kwargs) as client:
        # 1. Busca ou cria Customer no Asaas pelo CPF/CNPJ
        cust_search = await client.get(
            f"{url_root}/customers",
            params={"cpfCnpj": doc_digits},
            headers=headers,
        )
        if cust_search.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail=f"Erro ao consultar cliente no Asaas (HTTP {cust_search.status_code}).",
            )
        cust_list = (cust_search.json() or {}).get("data") or []
        if cust_list:
            customer_id = cust_list[0]["id"]
        else:
            phone_digits = _digits_only(invoice.customer_phone)
            if phone_digits.startswith("55") and len(phone_digits) >= 12:
                phone_digits = phone_digits[2:]
            cust_payload: dict[str, Any] = {
                "name": (invoice.customer_name or "Cliente INHO")[:100],
                "cpfCnpj": doc_digits,
                "notificationDisabled": True,
            }
            if invoice.customer_email:
                cust_payload["email"] = invoice.customer_email.strip()
            if len(phone_digits) in (10, 11):
                cust_payload["mobilePhone"] = phone_digits

            cust_create = await client.post(
                f"{url_root}/customers",
                json=cust_payload,
                headers=headers,
            )
            if cust_create.status_code not in (200, 201):
                err_detail = cust_create.text[:300]
                raise HTTPException(
                    status_code=502,
                    detail=f"Asaas recusou cadastro do cliente: {err_detail}",
                )
            customer_id = cust_create.json()["id"]

        # 2. Cria cobrança PIX ou Boleto vinculada por externalReference = invoice.id
        pay_payload = {
            "customer": customer_id,
            "billingType": billing_type,
            "value": value_float,
            "dueDate": due_date_str,
            "description": (invoice.description or f"Fatura INHO {str(invoice.id)[:8]}")[:500],
            "externalReference": str(invoice.id),
        }
        pay_resp = await client.post(
            f"{url_root}/payments",
            json=pay_payload,
            headers=headers,
        )
        if pay_resp.status_code not in (200, 201):
            raise HTTPException(
                status_code=502,
                detail=f"Asaas recusou criação da cobrança (HTTP {pay_resp.status_code}): {pay_resp.text[:300]}",
            )
        pay_data = pay_resp.json()
        payment_id = pay_data["id"]
        invoice_url = pay_data.get("bankSlipUrl") or pay_data.get("invoiceUrl")

        # 3. Obtém payload PIX EMV Copia e Cola + QR Code Base64
        pix_emv: Optional[str] = None
        pix_qr_data_url: Optional[str] = None
        qr_resp = await client.get(
            f"{url_root}/payments/{payment_id}/pixQrCode",
            headers=headers,
        )
        if qr_resp.status_code == 200:
            qr_json = qr_resp.json() or {}
            pix_emv = qr_json.get("payload")
            encoded_img = qr_json.get("encodedImage")
            if encoded_img:
                pix_qr_data_url = (
                    encoded_img
                    if str(encoded_img).startswith("data:image")
                    else f"data:image/png;base64,{encoded_img}"
                )

    invoice.external_payment_id = payment_id
    invoice.external_invoice_url = invoice_url
    if pix_emv:
        invoice.pix_code = pix_emv
    if pix_qr_data_url:
        invoice.pix_qr_url = pix_qr_data_url
    elif invoice_url:
        invoice.pix_qr_url = invoice_url

    await db.flush()
    return {
        "idempotent_replay": False,
        "external_payment_id": payment_id,
        "billing_type": billing_type,
        "pix_code": invoice.pix_code,
        "pix_qr_url": invoice.pix_qr_url,
        "invoice_url": invoice_url,
    }


async def _verify_asaas_webhook_token_fail_closed(
    db: AsyncSession,
    incoming_token: Optional[str],
) -> None:
    """
    Validação criptográfica fail-closed do header `asaas-access-token`:
    - Rejeita (401) se o header estiver ausente;
    - Rejeita (401) se nenhum segredo estiver configurado (nunca opera fail-open);
    - Compara em tempo constante via `hmac.compare_digest`.
    """
    provided = _clean_secret(incoming_token)
    if not provided:
        raise HTTPException(
            status_code=401,
            detail="Webhook Asaas rejeitado (fail-closed): header asaas-access-token ausente.",
        )

    candidates: list[str] = []
    global_tok = _clean_secret(
        os.environ.get("ASAAS_WEBHOOK_TOKEN") or getattr(settings, "ASAAS_WEBHOOK_TOKEN", "")
    )
    if global_tok:
        candidates.append(global_tok)

    vault_rows = (
        await db.execute(
            select(FiscalVault.asaas_webhook_secret_encrypted).where(
                FiscalVault.asaas_webhook_secret_encrypted.isnot(None),
                FiscalVault.is_active == True,  # noqa: E712
            )
        )
    ).scalars().all()
    for enc_tok in vault_rows:
        dec = _clean_secret(decrypt_secret(enc_tok or ""))
        if dec:
            candidates.append(dec)

    if not candidates:
        raise HTTPException(
            status_code=401,
            detail="Webhook Asaas rejeitado (fail-closed): ASAAS_WEBHOOK_TOKEN não configurado no servidor.",
        )

    matched = False
    prov_bytes = provided.encode("utf-8")
    for cand in candidates:
        if hmac.compare_digest(prov_bytes, cand.encode("utf-8")):
            matched = True
            break

    if not matched:
        raise HTTPException(
            status_code=401,
            detail="Webhook Asaas rejeitado (fail-closed): token de autenticação inválido.",
        )


async def process_asaas_webhook(
    db: AsyncSession,
    *,
    raw_payload: dict,
    asaas_access_token: Optional[str],
    auto_emit_nfse: bool = True,
) -> dict:
    """
    Processador oficial de Webhooks do Asaas:
    1. Valida `asaas-access-token` em modo estritamente fail-closed (401 se ausente/inválido);
    2. Registra `provider_event_id` UNIQUE em `inho.webhook_events` (replay idempotente 200 OK);
    3. Liquida `BillingInvoice` sob `SELECT ... FOR UPDATE`;
    4. Emite NFS-e Nacional automaticamente (se `.pfx` ativo) e dispara recibo deduplicado no OrBrick.
    """
    await _verify_asaas_webhook_token_fail_closed(db, asaas_access_token)

    event_type = str(raw_payload.get("event") or "UNKNOWN").strip().upper()
    payment_obj = raw_payload.get("payment") if isinstance(raw_payload.get("payment"), dict) else {}
    payment_id = str(payment_obj.get("id") or "").strip() or None
    ext_ref = str(payment_obj.get("externalReference") or "").strip() or None

    raw_evt_id = str(raw_payload.get("id") or "").strip()
    if not raw_evt_id:
        fallback_seed = f"ASAAS:{event_type}:{payment_id or ''}:{ext_ref or ''}:{payment_obj.get('value') or ''}"
        raw_evt_id = f"asaas_sha256_{hashlib.sha256(fallback_seed.encode('utf-8')).hexdigest()[:40]}"

    # 1. Consulta rápida de evento já processado
    existing_evt = (
        await db.execute(select(WebhookEvent).where(WebhookEvent.provider_event_id == raw_evt_id))
    ).scalar_one_or_none()
    if existing_evt and existing_evt.status in ("PROCESSED", "IGNORED"):
        return {
            "status": "idempotent_ok",
            "provider": "ASAAS",
            "provider_event_id": raw_evt_id,
            "event_type": event_type,
            "invoice_id": existing_evt.billing_invoice_id,
            "cached_replay": True,
        }

    is_sqlite = os.environ.get("DATABASE_URL", "").startswith("sqlite")
    if not is_sqlite:
        await db.execute(text("SET LOCAL lock_timeout = '5s'"))

    # 2. Insere trava `provider_event_id UNIQUE` em SAVEPOINT para eliminar race conditions
    if existing_evt is None:
        try:
            async with db.begin_nested():
                existing_evt = WebhookEvent(
                    provider="ASAAS",
                    provider_event_id=raw_evt_id,
                    event_type=event_type,
                    external_payment_id=payment_id,
                    payload_json=json.dumps(raw_payload, ensure_ascii=False),
                    status="RECEIVED",
                )
                db.add(existing_evt)
                await db.flush()
        except IntegrityError:
            return {
                "status": "idempotent_ok",
                "provider": "ASAAS",
                "provider_event_id": raw_evt_id,
                "event_type": event_type,
                "cached_replay": True,
            }

    # Estorno: não altera o status financeiro (imutabilidade), apenas audita e alerta o operador via OrBrick (deduplicado)
    if event_type in ("PAYMENT_REFUNDED", "PAYMENT_REFUND_IN_PROGRESS"):
        refund_invoice: Optional[BillingInvoice] = None
        if ext_ref:
            try:
                refund_invoice = (
                    await db.execute(select(BillingInvoice).where(BillingInvoice.id == ext_ref))
                ).scalar_one_or_none()
            except Exception:
                refund_invoice = None
        if refund_invoice is None and payment_id:
            refund_invoice = (
                await db.execute(select(BillingInvoice).where(BillingInvoice.external_payment_id == payment_id))
            ).scalars().first()
        alert_sent = False
        if refund_invoice is not None:
            existing_evt.billing_invoice_id = str(refund_invoice.id)
            refund_biz = (
                await db.execute(select(Business).where(Business.id == refund_invoice.business_id))
            ).scalar_one_or_none()
            await write_audit(
                db,
                action=AuditAction.UPDATE,
                entity="billing_invoice",
                entity_id=str(refund_invoice.id),
                user_id=refund_invoice.created_by_id,
                user_name="WEBHOOK_ASAAS",
                user_role="SYSTEM",
                business_id=refund_invoice.business_id,
                detail={
                    "action": "ASAAS_REFUND_ALERT",
                    "provider_event_id": raw_evt_id,
                    "event_type": event_type,
                    "external_payment_id": payment_id,
                    "amount": float(refund_invoice.amount),
                },
            )
            if refund_biz is not None and refund_biz.user_id and await claim_orbrick_dispatch_once(
                db, f"asaas_refund:{refund_invoice.id}", business_id=str(refund_invoice.business_id)
            ):
                amt_fmt = f"R$ {float(refund_invoice.amount):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
                db.add(
                    OmnichannelLog(
                        business_id=refund_invoice.business_id,
                        sender_id=refund_biz.user_id,
                        channel="WHATSAPP",
                        recipient=format_whatsapp_phone(os.environ.get("ORBE_ADMIN_WHATSAPP", "")) or "INTERNAL_ORBRICK_PANEL",
                        message_content=(
                            f"⚠️ *{refund_biz.name}>OrBrick-IA>* ESTORNO ASAAS: cobrança de *{amt_fmt}* de "
                            f"*{refund_invoice.customer_name}* (fatura `{str(refund_invoice.id)[:8]}`) foi estornada. "
                            f"Revise a baixa e cancele/ajuste a NFS-e manualmente, se houver."
                        ),
                        status=OmnichannelStatus.SENT.value,
                    )
                )
                alert_sent = True
        existing_evt.status = "PROCESSED"
        existing_evt.processed_at = datetime.now(timezone.utc)
        await db.commit()
        return {
            "status": "refund_alerted" if alert_sent else "refund_logged",
            "provider": "ASAAS",
            "provider_event_id": raw_evt_id,
            "event_type": event_type,
            "cached_replay": False,
        }

    # Eventos informativos que não liquidam fatura são registrados e marcados como IGNORED
    if event_type not in ("PAYMENT_RECEIVED", "PAYMENT_CONFIRMED", "PAYMENT_RECEIVED_IN_CASH"):
        existing_evt.status = "IGNORED"
        existing_evt.processed_at = datetime.now(timezone.utc)
        await db.commit()
        return {
            "status": "ignored",
            "provider": "ASAAS",
            "provider_event_id": raw_evt_id,
            "event_type": event_type,
            "cached_replay": False,
        }

    # 3. Localiza a fatura sob `SELECT ... FOR UPDATE`
    invoice: Optional[BillingInvoice] = None
    if ext_ref:
        stmt = select(BillingInvoice).where(BillingInvoice.id == ext_ref)
        if not is_sqlite:
            stmt = stmt.with_for_update()
        try:
            invoice = (await db.execute(stmt)).scalar_one_or_none()
        except Exception:
            invoice = None

    if invoice is None and payment_id:
        stmt = select(BillingInvoice).where(BillingInvoice.external_payment_id == payment_id)
        if not is_sqlite:
            stmt = stmt.with_for_update()
        invoice = (await db.execute(stmt)).scalars().first()

    if invoice is None:
        existing_evt.status = "IGNORED"
        existing_evt.error_message = "Fatura correspondente não localizada por externalReference nem payment.id."
        existing_evt.processed_at = datetime.now(timezone.utc)
        await db.commit()
        return {
            "status": "unmatched_invoice",
            "provider": "ASAAS",
            "provider_event_id": raw_evt_id,
            "event_type": event_type,
            "cached_replay": False,
        }

    already_paid = invoice.status == BillingStatus.PAID
    invoice.status = BillingStatus.PAID
    invoice.remaining_balance = Decimal("0.0")
    if payment_id and not invoice.external_payment_id:
        invoice.external_payment_id = payment_id
    invoice.updated_by_name = "Webhook ASAAS (Fail-Closed Verified)"

    existing_evt.business_id = str(invoice.business_id)
    existing_evt.billing_invoice_id = str(invoice.id)
    existing_evt.status = "PROCESSED"
    existing_evt.processed_at = datetime.now(timezone.utc)

    # Promoção societária de Cooperado se aplicável
    cooperado_upgraded = False
    if invoice.cooperado_id:
        coop_stmt = select(Cooperado).where(Cooperado.id == invoice.cooperado_id)
        if not is_sqlite:
            coop_stmt = coop_stmt.with_for_update()
        cooperado = (await db.execute(coop_stmt)).scalar_one_or_none()
        if cooperado and cooperado.status in (
            CooperadoStatus.PROPOSTA_CADASTRADA,
            CooperadoStatus.AGUARDANDO_INTEGRALIZACAO,
        ):
            cooperado.status = CooperadoStatus.ATIVO
            cooperado_upgraded = True

    business = (
        await db.execute(select(Business).where(Business.id == invoice.business_id))
    ).scalar_one_or_none()
    b_name = business.name if business else "INHO ERP"

    # Disparo deduplicado de comprovante no OrBrick WhatsApp
    whatsapp_dispatched = False
    raw_phone = (invoice.customer_phone or os.environ.get("ORBE_DEFAULT_WHATSAPP", "")).strip()
    clean_phone = format_whatsapp_phone(raw_phone)
    if clean_phone and not already_paid:
        should_notify = await claim_orbrick_dispatch_once(
            db, f"asaas_paid:{invoice.id}", business_id=str(invoice.business_id)
        )
        if should_notify:
            amt_fmt = f"R$ {float(invoice.amount):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
            receipt_msg = (
                f"✅ *PAGAMENTO CONFIRMADO (ASAAS) - {b_name}*\n"
                f"Olá, *{invoice.customer_name}*! Recebemos seu pagamento de *{amt_fmt}* "
                f"referente a: {invoice.description or 'Cobrança PIX/Boleto'}.\n"
                f"Protocolo: `{raw_evt_id[:18]}`"
            )
            if business and business.user_id:
                db.add(
                    OmnichannelLog(
                        business_id=invoice.business_id,
                        sender_id=business.user_id,
                        channel="WHATSAPP",
                        recipient=clean_phone,
                        message_content=receipt_msg,
                        status=OmnichannelStatus.SENT.value,
                    )
                )
            whatsapp_dispatched = True

    await write_audit(
        db,
        action=AuditAction.UPDATE,
        entity="billing_invoice",
        entity_id=str(invoice.id),
        user_id=invoice.created_by_id,
        user_name="WEBHOOK_ASAAS",
        user_role="SYSTEM",
        business_id=invoice.business_id,
        detail={
            "action": "ASAAS_WEBHOOK_SETTLEMENT",
            "provider_event_id": raw_evt_id,
            "event_type": event_type,
            "external_payment_id": payment_id,
            "amount": float(invoice.amount),
            "cooperado_upgraded": cooperado_upgraded,
        },
    )

    await db.commit()

    if whatsapp_dispatched:
        try:
            asyncio.create_task(
                async_dispatch_whatsapp_receipt(clean_phone, invoice.customer_name, float(invoice.amount), b_name)
            )
        except Exception:
            pass
    if invoice.customer_email and not already_paid:
        try:
            asyncio.create_task(
                async_dispatch_email_receipt(invoice.customer_email, invoice.customer_name, float(invoice.amount), b_name)
            )
        except Exception:
            pass

    # 4. Emissão automática de NFS-e Nacional quando a empresa tem certificado .pfx ativo e auto-issue habilitado
    #    Fail-safe OrBrick sem .pfx: quando pagamento cair em tenant sem certificado A1, dispara alerta no WhatsApp
    #    para emissão manual de NFS-e (ex.: Emissor Web/App Gov.br do MEI) sem quebrar o webhook.
    nfse_outcome: Optional[dict] = None
    if auto_emit_nfse and business and getattr(business, "nfse_auto_issue", True):
        vault = (
            await db.execute(
                select(FiscalVault).where(
                    FiscalVault.business_id == str(business.id),
                    FiscalVault.is_active == True,  # noqa: E712
                )
            )
        ).scalar_one_or_none()
        if vault and vault.pfx_encrypted:
            try:
                from services.nfse_service import emit_nfse_for_invoice

                nfse_outcome = await emit_nfse_for_invoice(
                    db,
                    str(invoice.id),
                    business_id=str(business.id),
                    dispatch_orbrick=True,
                )
            except Exception as nfse_exc:
                logger.warning(f"[Asaas->NFSe] Baixa concluída, emissão automática NFS-e pendente: {nfse_exc}")
                nfse_outcome = {"status": "PENDING_MANUAL_RETRY", "detail": str(nfse_exc)}
        elif not already_paid:
            alert_dispatched = False
            try:
                should_alert = await claim_orbrick_dispatch_once(
                    db, f"nfse_manual_alert:{invoice.id}", business_id=str(business.id)
                )
                if should_alert:
                    admin_raw_phone = (
                        os.environ.get("ORBE_ADMIN_WHATSAPP")
                        or os.environ.get("ORBE_DEFAULT_WHATSAPP")
                        or (invoice.customer_phone or "")
                    ).strip()
                    admin_phone = format_whatsapp_phone(admin_raw_phone) or "INTERNAL_ORBRICK_PANEL"
                    amt_fmt = f"R$ {float(invoice.amount):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
                    manual_alert_msg = (
                        f"⚠️ *{b_name}>OrBrick-IA>* ALERTA FISCAL (SEM CERTIFICADO A1 .PFX)\n"
                        f"Pagamento liquidado de *{amt_fmt}* para *{invoice.customer_name}* "
                        f"(Fatura `{str(invoice.id)[:8]}`).\n"
                        f"Como este tenant opera sem `.pfx` no Cofre Fiscal, emita manualmente a NFS-e "
                        f"(Emissor Nacional Web / App Gov.br)."
                    )
                    if business.user_id:
                        db.add(
                            OmnichannelLog(
                                business_id=invoice.business_id,
                                sender_id=business.user_id,
                                channel="WHATSAPP",
                                recipient=admin_phone,
                                message_content=manual_alert_msg,
                                status=OmnichannelStatus.SENT.value,
                            )
                        )
                        await db.commit()
                    if admin_phone != "INTERNAL_ORBRICK_PANEL":
                        try:
                            from services.messaging import send_whatsapp_message
                            asyncio.create_task(send_whatsapp_message(admin_phone, manual_alert_msg))
                        except Exception:
                            pass
                    alert_dispatched = True
            except Exception as alert_exc:
                logger.warning(f"[Asaas->OrBrick FailSafe] Falha ao registrar alerta manual NFS-e: {alert_exc}")
            nfse_outcome = {
                "status": "MANUAL_EMISSION_ALERT_DISPATCHED",
                "reason": "NO_PFX_CONFIGURED",
                "alert_dispatched": alert_dispatched,
            }

    return {
        "status": "settled",
        "provider": "ASAAS",
        "provider_event_id": raw_evt_id,
        "event_type": event_type,
        "invoice_id": str(invoice.id),
        "already_paid": already_paid,
        "cooperado_upgraded": cooperado_upgraded,
        "whatsapp_dispatched": whatsapp_dispatched,
        "nfse": nfse_outcome,
        "cached_replay": False,
    }
