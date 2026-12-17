"""
Webhook durável da InfinitePay (`POST /api/v1/webhooks/infinitepay`).
Como a InfinitePay não assina o payload criptograficamente, o webhook NUNCA liquida fatura de forma direta:
  1. Persiste o evento bruto em `inho.webhook_events` com status `PENDING_VERIFICATION`;
  2. Executa `await db.commit()` ANTES de responder HTTP 200 (durabilidade garantida);
  3. Dispara reconciliação assíncrona via `/payment_check` (ou aguarda o job periódico).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.models import WebhookEvent

router = APIRouter(tags=["Banking Webhooks"])


@router.post("/api/v1/webhooks/infinitepay")
async def infinitepay_webhook_entry(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    try:
        raw_payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Payload JSON malformado no webhook InfinitePay.")
    if not isinstance(raw_payload, dict):
        raise HTTPException(status_code=400, detail="Payload InfinitePay deve ser um objeto JSON.")

    order_nsu = str(raw_payload.get("order_nsu") or "").strip()
    tx_nsu = str(raw_payload.get("transaction_nsu") or "").strip()
    slug = str(raw_payload.get("invoice_slug") or raw_payload.get("slug") or "").strip()
    if not order_nsu or not tx_nsu:
        raise HTTPException(status_code=422, detail="Campos obrigatórios order_nsu e transaction_nsu ausentes.")

    evt_seed = f"INFINITEPAY:{order_nsu}:{tx_nsu}"
    evt_id = f"infpay_{hashlib.sha256(evt_seed.encode('utf-8')).hexdigest()[:44]}"

    existing = (
        await db.execute(select(WebhookEvent).where(WebhookEvent.provider_event_id == evt_id))
    ).scalar_one_or_none()
    if existing is not None:
        return {
            "status": "idempotent_ok",
            "provider": "INFINITEPAY",
            "provider_event_id": evt_id,
            "verification_state": existing.status,
            "cached_replay": True,
        }

    evt = WebhookEvent(
        provider="INFINITEPAY",
        provider_event_id=evt_id,
        event_type="CHECKOUT_WEBHOOK",
        external_payment_id=tx_nsu,
        billing_invoice_id=order_nsu if len(order_nsu) == 36 else None,
        payload_json=json.dumps({**raw_payload, "_slug": slug}, ensure_ascii=False),
        status="PENDING_VERIFICATION",
    )
    try:
        db.add(evt)
        # COMMIT durável obrigatório ANTES de retornar HTTP 200
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return {
            "status": "idempotent_ok",
            "provider": "INFINITEPAY",
            "provider_event_id": evt_id,
            "cached_replay": True,
        }

    try:
        from jobs.webhook_reconciliation_job import reconcile_single_event_background
        asyncio.create_task(reconcile_single_event_background(evt_id))
    except Exception:
        pass

    return {
        "status": "accepted_pending_verification",
        "provider": "INFINITEPAY",
        "provider_event_id": evt_id,
        "order_nsu": order_nsu,
        "transaction_nsu": tx_nsu,
        "cached_replay": False,
    }
