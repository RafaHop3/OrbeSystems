"""
Reconciliação de eventos `PENDING_VERIFICATION` da InfinitePay (`jobs/webhook_reconciliation_job.py`).
Regra de segurança inegociável:
  - `handle` SEMPRE vem do banco (`TenantPaymentProvider` do `business_id` da fatura `order_nsu`), nunca do payload externo;
  - Chama `POST /payment_check` e exige cumulativamente:
      `success == True`, `paid == True`, `amount == fatura_centavos` e `paid_amount >= fatura_centavos`;
  - Liquida `BillingInvoice` sob `SELECT ... FOR UPDATE`, grava `transaction_nsu`, audita e aciona NFS-e / fail-safe OrBrick.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from core.idempotency import claim_orbrick_dispatch_once
from core.security import decrypt_secret
from db.session import AsyncSessionLocal
from models.models import (
    AuditAction,
    BillingInvoice,
    BillingStatus,
    Business,
    FiscalVault,
    OmnichannelLog,
    OmnichannelStatus,
    TenantPaymentProvider,
    WebhookEvent,
)
from services.audit import write_audit
from services.messaging import format_whatsapp_phone
from services.payments.infinitepay_provider import InfinitePayProviderAdapter

logger = logging.getLogger("inho.infinitepay.reconcile")


async def reconcile_infinitepay_event(
    db: AsyncSession,
    evt: WebhookEvent,
    *,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> Dict[str, Any]:
    if evt.status == "PROCESSED":
        return {"status": "already_processed", "provider_event_id": evt.provider_event_id}

    try:
        payload = json.loads(evt.payload_json or "{}")
    except Exception:
        payload = {}
    order_nsu = str(payload.get("order_nsu") or evt.billing_invoice_id or "").strip()
    tx_nsu = str(payload.get("transaction_nsu") or evt.external_payment_id or "").strip()
    slug = str(payload.get("invoice_slug") or payload.get("slug") or payload.get("_slug") or "").strip() or None

    is_sqlite = os.environ.get("DATABASE_URL", "").startswith("sqlite")
    if not is_sqlite:
        await db.execute(text("SET LOCAL lock_timeout = '5s'"))

    inv_stmt = select(BillingInvoice).where(BillingInvoice.id == order_nsu)
    if not is_sqlite:
        inv_stmt = inv_stmt.with_for_update()
    invoice = (await db.execute(inv_stmt)).scalar_one_or_none()
    if invoice is None:
        evt.status = "IGNORED"
        evt.error_message = "order_nsu não corresponde a nenhuma fatura."
        evt.processed_at = datetime.now(timezone.utc)
        await db.commit()
        return {"status": "ignored_unknown_order", "order_nsu": order_nsu}

    evt.business_id = invoice.business_id
    evt.billing_invoice_id = str(invoice.id)

    # Handle estritamente do banco do tenant dono da fatura
    tpp = (
        await db.execute(
            select(TenantPaymentProvider).where(
                TenantPaymentProvider.business_id == str(invoice.business_id),
                TenantPaymentProvider.provider == "INFINITEPAY",
                TenantPaymentProvider.is_enabled == True,  # noqa: E712
            )
        )
    ).scalar_one_or_none()
    if not tpp or not tpp.handle:
        evt.status = "FAILED"
        evt.error_message = "Tenant sem provedor InfinitePay ativo no banco."
        await db.commit()
        return {"status": "failed_missing_provider", "invoice_id": str(invoice.id)}

    api_key = decrypt_secret(tpp.api_key_encrypted) if tpp.api_key_encrypted else None
    adapter = InfinitePayProviderAdapter(tpp.handle, api_key, transport=transport)
    check = await adapter.verify_payment(order_nsu=str(invoice.id), transaction_nsu=tx_nsu, slug=slug)

    expected_cents = int(round(float(invoice.amount) * 100))
    amount_ok = check.amount_cents == expected_cents and check.paid_amount_cents >= expected_cents
    if not (check.success and check.paid and amount_ok):
        evt.status = "PENDING_VERIFICATION" if not check.paid else "FAILED"
        evt.error_message = (
            f"payment_check reprovado: success={check.success} paid={check.paid} "
            f"amount={check.amount_cents} paid_amount={check.paid_amount_cents} expected={expected_cents}"
        )
        await db.commit()
        return {"status": "verification_rejected", "reason": evt.error_message, "invoice_id": str(invoice.id)}

    already_paid = invoice.status == BillingStatus.PAID
    invoice.status = BillingStatus.PAID
    invoice.remaining_balance = 0
    invoice.gateway_provider = "INFINITEPAY"
    invoice.transaction_nsu = check.transaction_nsu or tx_nsu
    if slug and not invoice.external_payment_id:
        invoice.external_payment_id = slug

    evt.status = "PROCESSED"
    evt.error_message = None
    evt.processed_at = datetime.now(timezone.utc)

    biz = (await db.execute(select(Business).where(Business.id == invoice.business_id))).scalar_one_or_none()
    await write_audit(
        db, AuditAction.UPDATE, "billing_invoice",
        user_id=invoice.created_by_id, user_name="WEBHOOK_INFINITEPAY", user_role="SYSTEM",
        business_id=invoice.business_id, entity_id=str(invoice.id),
        detail={
            "action": "INFINITEPAY_VERIFIED_SETTLEMENT",
            "provider_event_id": evt.provider_event_id,
            "transaction_nsu": invoice.transaction_nsu,
            "amount_cents": expected_cents,
            "paid_amount_cents": check.paid_amount_cents,
            "capture_method": check.capture_method,
        },
    )
    await db.commit()

    nfse_outcome = None
    if not already_paid and biz and getattr(biz, "nfse_auto_issue", True):
        vault = (
            await db.execute(
                select(FiscalVault).where(FiscalVault.business_id == str(biz.id), FiscalVault.is_active == True)  # noqa: E712
            )
        ).scalar_one_or_none()
        if vault and vault.pfx_encrypted:
            try:
                from services.nfse_service import emit_nfse_for_invoice
                nfse_outcome = await emit_nfse_for_invoice(db, str(invoice.id), business_id=str(biz.id), dispatch_orbrick=True)
            except Exception as exc:
                nfse_outcome = {"status": "PENDING_MANUAL_RETRY", "detail": str(exc)}
        elif biz.user_id and await claim_orbrick_dispatch_once(db, f"nfse_manual_alert:{invoice.id}", business_id=str(biz.id)):
            amt_fmt = f"R$ {float(invoice.amount):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
            db.add(
                OmnichannelLog(
                    business_id=invoice.business_id,
                    sender_id=biz.user_id,
                    channel="WHATSAPP",
                    recipient=format_whatsapp_phone(os.environ.get("ORBE_ADMIN_WHATSAPP", "")) or "INTERNAL_ORBRICK_PANEL",
                    message_content=(
                        f"⚠️ *{biz.name}>OrBrick-IA>* ALERTA FISCAL (SEM .PFX): pagamento InfinitePay de *{amt_fmt}* "
                        f"liquidado para *{invoice.customer_name}* (`{str(invoice.id)[:8]}`). Emitir NFS-e manualmente."
                    ),
                    status=OmnichannelStatus.SENT.value,
                )
            )
            await db.commit()
            nfse_outcome = {"status": "MANUAL_EMISSION_ALERT_DISPATCHED", "reason": "NO_PFX_CONFIGURED"}

    return {
        "status": "settled",
        "provider": "INFINITEPAY",
        "invoice_id": str(invoice.id),
        "transaction_nsu": invoice.transaction_nsu,
        "already_paid": already_paid,
        "nfse": nfse_outcome,
    }


async def reconcile_pending_infinitepay_webhooks(
    db: Optional[AsyncSession] = None,
    *,
    limit: int = 25,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> Dict[str, int]:
    owns_session = db is None
    session = db or AsyncSessionLocal()
    settled = 0
    checked = 0
    try:
        rows = (
            await session.execute(
                select(WebhookEvent)
                .where(WebhookEvent.provider == "INFINITEPAY", WebhookEvent.status == "PENDING_VERIFICATION")
                .order_by(WebhookEvent.created_at.asc())
                .limit(limit)
            )
        ).scalars().all()
        for evt in rows:
            checked += 1
            res = await reconcile_infinitepay_event(session, evt, transport=transport)
            if res.get("status") == "settled":
                settled += 1
        return {"checked": checked, "settled": settled}
    finally:
        if owns_session:
            await session.close()


async def reconcile_single_event_background(provider_event_id: str) -> None:
    try:
        async with AsyncSessionLocal() as session:
            evt = (
                await session.execute(select(WebhookEvent).where(WebhookEvent.provider_event_id == provider_event_id))
            ).scalar_one_or_none()
            if evt and evt.status == "PENDING_VERIFICATION":
                await reconcile_infinitepay_event(session, evt)
    except Exception as exc:
        logger.warning(f"[InfinitePay Reconcile] Falha em background ({provider_event_id}): {exc}")
