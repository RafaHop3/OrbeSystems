"""
Rotas BYOA de Provedores de Pagamento Híbridos (Asaas + InfinitePay) — Manual 53 v2 / 55.
Todas as 7 rotas exigem papel administrativo do nó (normalização `.strip().lower()`).
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.deps import get_current_user
from core.entitlements import ensure_plan_feature
from core.idempotency import optional_idempotency
from core.security import decrypt_secret, encrypt_secret
from db.session import get_db
from models.models import (
    AuditAction,
    BillingInvoice,
    BillingStatus,
    Business,
    InvoiceType,
    PaymentMethod,
    TenantPaymentProvider,
    User,
)
from routers.billing import _get_user_business
from services.audit import write_audit
from services.payment_gateway_service import resolve_asaas_api_key, save_tenant_asaas_credentials
from services.payments.asaas_provider import AsaasProviderAdapter
from services.payments.infinitepay_provider import InfinitePayProviderAdapter, normalize_infinitepay_handle

router = APIRouter(prefix="/api/v1/integrations/payments", tags=["Pagamentos Híbridos BYOA"])

_ADMIN_ROLES = ("admin", "super_admin", "superadmin")


def _require_tenant_admin(user: User = Depends(get_current_user)) -> User:
    raw = user.role.value if hasattr(user.role, "value") else str(user.role or "")
    if raw.strip().lower() not in _ADMIN_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Apenas administradores do nó podem gerir gateways.")
    return user


def _serialize_provider(row: TenantPaymentProvider) -> Dict[str, Any]:
    return {
        "id": str(row.id),
        "provider": row.provider,
        "handle": row.handle,
        "has_api_key": bool(row.api_key_encrypted),
        "has_webhook_secret": bool(row.webhook_secret_encrypted),
        "environment": row.environment,
        "is_enabled": bool(row.is_enabled),
        "is_default_pix": bool(row.is_default_pix),
        "is_default_card": bool(row.is_default_card),
        "account_status": row.account_status,
        "last_verified_at": row.last_verified_at.isoformat() if row.last_verified_at else None,
    }


class AsaasConfigPayload(BaseModel):
    api_key: Optional[str] = None
    webhook_secret: Optional[str] = None
    is_enabled: bool = True
    is_default_pix: bool = True
    verify_live: bool = False


class AsaasWebhookSyncPayload(BaseModel):
    webhook_url: str = "https://inho-api.orbesystems.com.br/api/v1/webhooks/asaas"
    email: str = "rafael@orbesystems.com.br"
    webhook_id: Optional[str] = None


class InfinitePayConfigPayload(BaseModel):
    handle: str = Field(..., min_length=2, max_length=80)
    api_key: Optional[str] = None
    is_enabled: bool = True
    is_default_pix: bool = False
    is_default_card: bool = True


class InfinitePayLinkPayload(BaseModel):
    invoice_id: Optional[str] = None
    customer_name: Optional[str] = "Cliente Checkout InfinitePay"
    customer_email: Optional[str] = None
    customer_phone: Optional[str] = None
    customer_doc: Optional[str] = None
    amount_brl: Optional[Decimal] = None
    description: Optional[str] = "Cobrança INHO ERP"
    redirect_url: str = "https://inho.orbesystems.com.br/pagamento/retorno"
    webhook_url: str = "https://inho-api.orbesystems.com.br/api/v1/webhooks/infinitepay"
    valid_hours: int = Field(72, ge=1, le=8760)
    require_delivery_address: bool = False


async def _upsert_tpp(db: AsyncSession, business_id: str, provider: str) -> TenantPaymentProvider:
    row = (
        await db.execute(
            select(TenantPaymentProvider).where(
                TenantPaymentProvider.business_id == str(business_id),
                TenantPaymentProvider.provider == provider,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = TenantPaymentProvider(business_id=str(business_id), provider=provider)
        db.add(row)
    return row


@router.get("/providers")
async def list_payment_providers(
    user: User = Depends(_require_tenant_admin),
    db: AsyncSession = Depends(get_db),
):
    """1/7 — Lista o estado BYOA dos provedores do tenant (sem jamais expor segredos)."""
    biz: Business = await _get_user_business(db, user)
    rows = (
        await db.execute(select(TenantPaymentProvider).where(TenantPaymentProvider.business_id == str(biz.id)))
    ).scalars().all()
    return {
        "business_id": str(biz.id),
        "infinitepay_module_enabled": bool(getattr(biz, "infinitepay_module_enabled", False)),
        "providers": [_serialize_provider(r) for r in rows],
    }


@router.put("/asaas")
async def configure_asaas_provider(
    payload: AsaasConfigPayload,
    request: Request,
    user: User = Depends(_require_tenant_admin),
    db: AsyncSession = Depends(get_db),
):
    """2/7 — Salva/atualiza credenciais Asaas BYOA (sincroniza `FiscalVault` + `TenantPaymentProvider`)."""
    biz = await _get_user_business(db, user)
    await save_tenant_asaas_credentials(
        db, business_id=str(biz.id), api_key=payload.api_key, webhook_secret=payload.webhook_secret
    )
    row = await _upsert_tpp(db, str(biz.id), "ASAAS")
    if payload.api_key and payload.api_key.strip():
        row.api_key_encrypted = encrypt_secret(payload.api_key.strip())
    if payload.webhook_secret and payload.webhook_secret.strip():
        row.webhook_secret_encrypted = encrypt_secret(payload.webhook_secret.strip())
    row.is_enabled = payload.is_enabled
    row.is_default_pix = payload.is_default_pix
    if payload.verify_live:
        key = await resolve_asaas_api_key(db, str(biz.id))
        status_info = await AsaasProviderAdapter(key).check_account()
        row.account_status = str(status_info.get("account_status") or "APPROVED")
        row.metadata_json = json.dumps(status_info, ensure_ascii=False)
        row.last_verified_at = datetime.now(timezone.utc)
    await write_audit(
        db, AuditAction.UPDATE, "tenant_payment_providers",
        user_id=user.id, user_name=user.full_name, business_id=biz.id, entity_id=str(row.id),
        detail={"provider": "ASAAS", "is_enabled": row.is_enabled}, request=request,
    )
    await db.commit()
    await db.refresh(row)
    return _serialize_provider(row)


@router.get("/asaas/status")
async def get_asaas_account_status(
    user: User = Depends(_require_tenant_admin),
    db: AsyncSession = Depends(get_db),
):
    """3/7 — Consulta `/v3/myAccount/commercialInfo/` e `/v3/myAccount/status/` no Asaas."""
    biz = await _get_user_business(db, user)
    key = await resolve_asaas_api_key(db, str(biz.id))
    info = await AsaasProviderAdapter(key).check_account()
    row = await _upsert_tpp(db, str(biz.id), "ASAAS")
    row.account_status = str(info.get("account_status") or "APPROVED")
    row.last_verified_at = datetime.now(timezone.utc)
    await db.commit()
    return info


@router.post("/asaas/webhook-sync")
async def sync_asaas_webhook(
    payload: AsaasWebhookSyncPayload,
    user: User = Depends(_require_tenant_admin),
    db: AsyncSession = Depends(get_db),
):
    """4/7 — Registra/atualiza webhook v3 no Asaas garantindo `PAYMENT_CONFIRMED`."""
    biz = await _get_user_business(db, user)
    key = await resolve_asaas_api_key(db, str(biz.id))
    row = await _upsert_tpp(db, str(biz.id), "ASAAS")
    wh_secret = decrypt_secret(row.webhook_secret_encrypted) if row.webhook_secret_encrypted else ""
    if not wh_secret:
        raise HTTPException(status_code=400, detail="Grave primeiro o token do webhook Asaas antes de sincronizar.")
    res = await AsaasProviderAdapter(key).ensure_webhook(
        webhook_url=payload.webhook_url,
        auth_token=wh_secret,
        email=payload.email,
        webhook_id=payload.webhook_id,
    )
    await db.commit()
    return res


@router.put("/infinitepay")
async def configure_infinitepay_provider(
    payload: InfinitePayConfigPayload,
    request: Request,
    user: User = Depends(_require_tenant_admin),
    db: AsyncSession = Depends(get_db),
):
    """5/7 — Salva InfiniteTag (`handle`) e chave `inchk_...` cifrada com MultiFernet (exige flag ativa)."""
    biz = await _get_user_business(db, user)
    role_norm = (user.role.value if hasattr(user.role, "value") else str(user.role or "")).strip().lower()
    if role_norm not in ("super_admin", "superadmin"):
        ensure_plan_feature(biz, "infinitepay_module_enabled")
    clean_handle = normalize_infinitepay_handle(payload.handle)
    if payload.api_key and payload.api_key.strip() and not payload.api_key.strip().startswith("inchk_"):
        raise HTTPException(status_code=422, detail="API Key InfinitePay deve iniciar com 'inchk_'.")
    row = await _upsert_tpp(db, str(biz.id), "INFINITEPAY")
    row.handle = clean_handle
    if payload.api_key is not None and payload.api_key.strip():
        row.api_key_encrypted = encrypt_secret(payload.api_key.strip())
    row.is_enabled = payload.is_enabled
    row.is_default_pix = payload.is_default_pix
    row.is_default_card = payload.is_default_card
    row.account_status = "CONFIGURED_WITH_KEY" if row.api_key_encrypted else "HANDLE_ONLY"
    row.last_verified_at = datetime.now(timezone.utc)
    await write_audit(
        db, AuditAction.UPDATE, "tenant_payment_providers",
        user_id=user.id, user_name=user.full_name, business_id=biz.id, entity_id=str(row.id),
        detail={"provider": "INFINITEPAY", "handle": clean_handle, "is_enabled": row.is_enabled}, request=request,
    )
    await db.commit()
    await db.refresh(row)
    return _serialize_provider(row)


@router.post("/infinitepay/links", status_code=status.HTTP_201_CREATED)
async def create_infinitepay_checkout_link(
    payload: InfinitePayLinkPayload,
    request: Request,
    idem=Depends(optional_idempotency),
    user: User = Depends(_require_tenant_admin),
    db: AsyncSession = Depends(get_db),
):
    """6/7 — Emite link `POST /links` na InfinitePay (`single_payment: true`, `valid_until`, `require_delivery_address`)."""
    if idem.is_replay:
        return idem.replay_response()
    biz = await _get_user_business(db, user)
    role_norm = (user.role.value if hasattr(user.role, "value") else str(user.role or "")).strip().lower()
    if role_norm not in ("super_admin", "superadmin"):
        ensure_plan_feature(biz, "infinitepay_module_enabled")

    tpp = (
        await db.execute(
            select(TenantPaymentProvider).where(
                TenantPaymentProvider.business_id == str(biz.id),
                TenantPaymentProvider.provider == "INFINITEPAY",
                TenantPaymentProvider.is_enabled == True,  # noqa: E712
            )
        )
    ).scalar_one_or_none()
    if not tpp or not tpp.handle:
        raise HTTPException(status_code=400, detail="InfinitePay não configurada para este tenant.")

    if payload.invoice_id:
        inv = (
            await db.execute(
                select(BillingInvoice).where(
                    BillingInvoice.id == str(payload.invoice_id),
                    BillingInvoice.business_id == str(biz.id),
                )
            )
        ).scalar_one_or_none()
        if not inv:
            raise HTTPException(status_code=404, detail="Fatura não encontrada neste tenant.")
    else:
        if payload.amount_brl is None or payload.amount_brl <= 0:
            raise HTTPException(status_code=422, detail="Informe invoice_id ou amount_brl positivo.")
        now_utc = datetime.now(timezone.utc)
        inv = BillingInvoice(
            id=str(uuid.uuid4()),
            business_id=str(biz.id),
            invoice_type=InvoiceType.OUTROS,
            customer_name=(payload.customer_name or "Cliente Checkout").strip(),
            customer_email=payload.customer_email,
            customer_phone=payload.customer_phone,
            customer_doc=payload.customer_doc,
            amount=Decimal(str(payload.amount_brl)).quantize(Decimal("0.01")),
            due_date=now_utc + timedelta(hours=payload.valid_hours),
            data_competencia=now_utc,
            status=BillingStatus.PENDING,
            payment_method=PaymentMethod.OTHER,
            gateway_provider="INFINITEPAY",
            description=payload.description,
            created_by_id=str(user.id),
            created_by_name=user.full_name,
        )
        db.add(inv)
        await db.flush()

    amount_cents = int(round(float(inv.amount) * 100))
    valid_until = (datetime.now(timezone.utc) + timedelta(hours=payload.valid_hours)).isoformat()
    api_key = decrypt_secret(tpp.api_key_encrypted) if tpp.api_key_encrypted else None
    adapter = InfinitePayProviderAdapter(tpp.handle, api_key)
    link = await adapter.create_checkout_link(
        order_nsu=str(inv.id),
        amount_cents=amount_cents,
        description=inv.description or "Cobrança INHO ERP",
        redirect_url=payload.redirect_url,
        webhook_url=payload.webhook_url,
        valid_until=valid_until,
        single_payment=True,
        require_delivery_address=payload.require_delivery_address,
    )
    inv.gateway_provider = "INFINITEPAY"
    inv.external_invoice_url = link.checkout_url
    if link.external_id:
        inv.external_payment_id = link.external_id
    await write_audit(
        db, AuditAction.CREATE, "infinitepay_checkout_link",
        user_id=user.id, user_name=user.full_name, business_id=biz.id, entity_id=str(inv.id),
        detail={"order_nsu": str(inv.id), "amount_cents": amount_cents, "checkout_url": link.checkout_url},
        request=request,
    )
    await db.commit()
    resp = {
        "invoice_id": str(inv.id),
        "order_nsu": str(inv.id),
        "provider": "INFINITEPAY",
        "checkout_url": link.checkout_url,
        "slug": link.external_id,
        "amount_cents": amount_cents,
    }
    await idem.store(resp, status_code=201, business_id=str(biz.id))
    return resp


@router.delete("/{provider}", status_code=status.HTTP_200_OK)
async def disable_payment_provider(
    provider: str,
    request: Request,
    user: User = Depends(_require_tenant_admin),
    db: AsyncSession = Depends(get_db),
):
    """7/7 — Desativa um provedor BYOA do tenant e limpa a chave em repouso."""
    prov = provider.strip().upper()
    if prov not in ("ASAAS", "INFINITEPAY"):
        raise HTTPException(status_code=422, detail="Provedor inválido (use ASAAS ou INFINITEPAY).")
    biz = await _get_user_business(db, user)
    row = (
        await db.execute(
            select(TenantPaymentProvider).where(
                TenantPaymentProvider.business_id == str(biz.id),
                TenantPaymentProvider.provider == prov,
            )
        )
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Provedor não configurado neste tenant.")
    row.is_enabled = False
    row.api_key_encrypted = None
    row.webhook_secret_encrypted = None
    await write_audit(
        db, AuditAction.DELETE, "tenant_payment_providers",
        user_id=user.id, user_name=user.full_name, business_id=biz.id, entity_id=str(row.id),
        detail={"provider": prov, "disabled": True}, request=request,
    )
    await db.commit()
    return {"provider": prov, "is_enabled": False}
