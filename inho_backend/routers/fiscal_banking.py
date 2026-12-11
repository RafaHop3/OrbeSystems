"""
INHO – Router Onda 2: Automação Fiscal (NFS-e Nacional), Asaas PIX/Boleto, OFX/CSV e Wizard 3 Passos
Rotas multi-tenant isoladas por `business_id` + Idempotência Zero-Break (`optional_idempotency`).
"""
from __future__ import annotations

import base64
import json
import os
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.deps import get_current_user
from core.idempotency import IdempotencyContext, optional_idempotency
from db.session import get_db
from models.models import (
    AuditAction,
    BankStatementOfx,
    BillingInvoice,
    Business,
    FiscalVault,
    NFSeEmission,
    User,
)
from routers.billing import _BIZ_CACHE, _get_user_business
from services.audit import write_audit
from services.nfse_service import emit_nfse_for_invoice, upsert_fiscal_vault_certificate
from services.ofx_importer_service import import_bank_statement_file
from services.payment_gateway_service import (
    create_asaas_charge_for_invoice,
    process_asaas_webhook,
    resolve_asaas_api_key,
    save_tenant_asaas_credentials,
    verify_asaas_connection,
)

router = APIRouter()


def _require_company_admin(user: User) -> None:
    role_val = (user.role.value if hasattr(user.role, "value") else str(user.role or "")).strip().lower()
    if role_val not in ("admin", "super_admin", "superadmin"):
        raise HTTPException(
            status_code=403,
            detail="Apenas administradores da empresa podem alterar credenciais fiscais e bancárias.",
        )


def _invalidate_biz_cache(user_id: str) -> None:
    _BIZ_CACHE.pop(str(user_id), None)


# ── Schemas ──────────────────────────────────────────────────────────

class WizardStep1FiscalPayload(BaseModel):
    cnpj: Optional[str] = None
    municipal_registration: Optional[str] = None
    ibge_municipality_code: Optional[str] = Field(default="4314902", description="Código IBGE 7 dígitos do município")
    nfse_dps_serie: str = Field(default="900")
    nfse_service_code: str = Field(default="010501", description="Código LC 116 / Tributação Nacional (6 dígitos)")
    c_tributacao_municipio: Optional[str] = None
    tax_regime: str = Field(default="simples_nacional")
    op_simp_nac: Optional[int] = None
    aliquota_simples: Optional[float] = None
    nfse_environment: str = Field(default="producao", description="producao | homologacao")
    nfse_auto_issue: bool = True
    cep: Optional[str] = None
    uf: Optional[str] = "RS"
    bairro: Optional[str] = None
    logradouro: Optional[str] = None
    numero: Optional[str] = None
    complemento: Optional[str] = None
    pfx_base64: Optional[str] = Field(default=None, description="Arquivo .pfx codificado em Base64")
    pfx_password: Optional[str] = Field(default=None, description="Senha do certificado A1")


class WizardStep2AsaasPayload(BaseModel):
    use_platform_gateway: bool = Field(
        default=False,
        description="Se True, utiliza a chave global ASAAS_API_KEY configurada no servidor (ex: conta Orbe/piloto).",
    )
    asaas_api_key: Optional[str] = None
    asaas_webhook_secret: Optional[str] = None
    verify_online: bool = False


class WizardStep3BankPayload(BaseModel):
    default_bank_code: str = Field(..., description="Ex: SICOOB, SICREDI, CORA, BANCO_INTER, ITAU, BB")
    complete_onboarding: bool = True


class OfxJsonImportPayload(BaseModel):
    filename: str = "extrato.ofx"
    content_base64: Optional[str] = None
    content_text: Optional[str] = None
    bank_code: str = "GENERIC"
    auto_reconcile: bool = True


# ── Wizard 3 Passos & Status ─────────────────────────────────────────

@router.get("/status", response_model=dict)
async def get_fiscal_banking_status(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    biz_cached = await _get_user_business(db, current_user)
    business = (await db.execute(select(Business).where(Business.id == biz_cached.id))).scalar_one_or_none() or biz_cached
    vault = (
        await db.execute(select(FiscalVault).where(FiscalVault.business_id == str(business.id)))
    ).scalar_one_or_none()

    ofx_count = (
        await db.execute(
            select(func.count(BankStatementOfx.id)).where(BankStatementOfx.business_id == str(business.id))
        )
    ).scalar() or 0
    nfse_count = (
        await db.execute(
            select(func.count(NFSeEmission.id)).where(
                NFSeEmission.business_id == str(business.id),
                NFSeEmission.status == "ISSUED",
            )
        )
    ).scalar() or 0

    global_asaas_ready = bool((os.environ.get("ASAAS_API_KEY") or settings.ASAAS_API_KEY or "").strip())
    tenant_asaas_ready = bool(vault and vault.asaas_api_key_encrypted)
    has_pfx = bool(vault and vault.pfx_encrypted)
    addr = {}
    if vault and vault.address_json:
        try:
            addr = json.loads(vault.address_json) or {}
        except Exception:
            addr = {}

    return {
        "business_id": str(business.id),
        "business_name": business.name,
        "cnpj": business.cnpj,
        "municipal_registration": business.municipal_registration,
        "ibge_municipality_code": getattr(business, "ibge_municipality_code", None),
        "nfse_dps_serie": getattr(business, "nfse_dps_serie", "900"),
        "nfse_next_dps_number": getattr(business, "nfse_next_dps_number", 1),
        "nfse_service_code": getattr(business, "nfse_service_code", "010501"),
        "nfse_auto_issue": bool(getattr(business, "nfse_auto_issue", True)),
        "default_bank_code": getattr(business, "default_bank_code", None),
        "fiscal_onboarding_completed": bool(getattr(business, "fiscal_onboarding_completed", False)),
        "step1_fiscal": {
            "has_certificate_pfx": has_pfx,
            "cert_subject": vault.cert_subject if vault else None,
            "cert_expires_at": vault.cert_expires_at.isoformat() if (vault and vault.cert_expires_at) else None,
            "nfse_environment": vault.nfse_environment if vault else "producao",
            "tax_regime": vault.tax_regime if vault else "simples_nacional",
            "c_tributacao_municipio": vault.c_tributacao_municipio if vault else None,
            "address": addr,
        },
        "step2_asaas": {
            "tenant_key_configured": tenant_asaas_ready,
            "platform_key_available": global_asaas_ready,
            "effective_ready": tenant_asaas_ready or global_asaas_ready,
            "webhook_url": "https://inho-api.orbesystems.com.br/api/v1/webhooks/asaas",
        },
        "step3_bank_ofx": {
            "default_bank_code": getattr(business, "default_bank_code", None),
            "statements_imported_count": int(ofx_count),
        },
        "metrics": {
            "nfse_issued_count": int(nfse_count),
            "ofx_statements_count": int(ofx_count),
        },
    }


@router.post("/wizard/step1-fiscal", response_model=dict)
async def save_wizard_step1_fiscal(
    payload: WizardStep1FiscalPayload,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    idem: IdempotencyContext = Depends(optional_idempotency),
):
    if idem.is_replay:
        return idem.replay_response()

    _require_company_admin(current_user)
    biz_cached = await _get_user_business(db, current_user)
    business = (await db.execute(select(Business).where(Business.id == biz_cached.id))).scalar_one_or_none()
    if business is None:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")

    if payload.cnpj is not None:
        business.cnpj = payload.cnpj.strip()
    if payload.municipal_registration is not None:
        business.municipal_registration = payload.municipal_registration.strip()
    if payload.ibge_municipality_code is not None:
        business.ibge_municipality_code = payload.ibge_municipality_code.strip()
    business.nfse_dps_serie = (payload.nfse_dps_serie or "900").strip()[:10]
    business.nfse_service_code = (payload.nfse_service_code or "010501").strip()[:20]
    business.nfse_auto_issue = bool(payload.nfse_auto_issue)

    pfx_bytes: Optional[bytes] = None
    if payload.pfx_base64:
        raw_b64 = payload.pfx_base64.strip()
        if "," in raw_b64 and raw_b64.startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1]
        try:
            pfx_bytes = base64.b64decode(raw_b64)
        except Exception:
            raise HTTPException(status_code=400, detail="Conteúdo Base64 do arquivo .pfx inválido.")

    addr_dict = {
        "codigo_municipio": payload.ibge_municipality_code or "4314902",
        "cep": payload.cep or "",
        "uf": (payload.uf or "RS").upper()[:2],
        "bairro": payload.bairro or "",
        "logradouro": payload.logradouro or "",
        "numero": payload.numero or "",
        "complemento": payload.complemento or "",
    }

    try:
        vault = await upsert_fiscal_vault_certificate(
            db,
            business_id=str(business.id),
            pfx_bytes=pfx_bytes,
            pfx_password=payload.pfx_password,
            nfse_environment=payload.nfse_environment,
            tax_regime=payload.tax_regime,
            op_simp_nac=payload.op_simp_nac,
            c_tributacao_municipio=payload.c_tributacao_municipio,
            aliquota_simples=Decimal(str(payload.aliquota_simples)) if payload.aliquota_simples is not None else None,
            address_dict=addr_dict,
        )
    except ValueError as val_err:
        await db.rollback()
        raise HTTPException(status_code=400, detail=str(val_err))

    await write_audit(
        db,
        action=AuditAction.UPDATE,
        entity="fiscal_vault",
        entity_id=str(vault.id),
        user_id=current_user.id,
        user_name=current_user.full_name,
        user_role=current_user.role_label,
        business_id=business.id,
        detail={
            "step": "WIZARD_STEP1_FISCAL",
            "pfx_uploaded": bool(pfx_bytes),
            "cert_subject": vault.cert_subject,
            "nfse_environment": vault.nfse_environment,
        },
    )
    await db.commit()
    _invalidate_biz_cache(str(current_user.id))

    resp = {
        "status": "saved",
        "step": 1,
        "has_certificate_pfx": bool(vault.pfx_encrypted),
        "cert_subject": vault.cert_subject,
        "cert_expires_at": vault.cert_expires_at.isoformat() if vault.cert_expires_at else None,
        "nfse_environment": vault.nfse_environment,
    }
    await idem.store(resp, status_code=200, business_id=str(business.id))
    return resp


@router.post("/wizard/step2-asaas", response_model=dict)
async def save_wizard_step2_asaas(
    payload: WizardStep2AsaasPayload,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    idem: IdempotencyContext = Depends(optional_idempotency),
):
    if idem.is_replay:
        return idem.replay_response()

    _require_company_admin(current_user)
    business = await _get_user_business(db, current_user)

    account_info = None
    if payload.asaas_api_key or payload.asaas_webhook_secret:
        await save_tenant_asaas_credentials(
            db,
            business_id=str(business.id),
            api_key=payload.asaas_api_key,
            webhook_secret=payload.asaas_webhook_secret,
        )

    effective_key = await resolve_asaas_api_key(db, str(business.id))
    if not effective_key and not payload.use_platform_gateway:
        raise HTTPException(
            status_code=400,
            detail="Informe uma API Key do Asaas ou habilite o gateway global configurado no servidor.",
        )

    if payload.verify_online and effective_key:
        account_info = await verify_asaas_connection(effective_key)

    await write_audit(
        db,
        action=AuditAction.UPDATE,
        entity="fiscal_vault",
        entity_id=str(business.id),
        user_id=current_user.id,
        user_name=current_user.full_name,
        user_role=current_user.role_label,
        business_id=business.id,
        detail={
            "step": "WIZARD_STEP2_ASAAS",
            "tenant_key_updated": bool(payload.asaas_api_key),
            "webhook_secret_updated": bool(payload.asaas_webhook_secret),
            "verified_online": bool(account_info),
        },
    )
    await db.commit()

    resp = {
        "status": "saved",
        "step": 2,
        "effective_ready": bool(effective_key),
        "webhook_url": "https://inho-api.orbesystems.com.br/api/v1/webhooks/asaas",
        "account_info": account_info,
    }
    await idem.store(resp, status_code=200, business_id=str(business.id))
    return resp


@router.post("/wizard/step3-bank", response_model=dict)
async def save_wizard_step3_bank(
    payload: WizardStep3BankPayload,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    idem: IdempotencyContext = Depends(optional_idempotency),
):
    if idem.is_replay:
        return idem.replay_response()

    _require_company_admin(current_user)
    biz_cached = await _get_user_business(db, current_user)
    business = (await db.execute(select(Business).where(Business.id == biz_cached.id))).scalar_one_or_none()
    if business is None:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")

    business.default_bank_code = payload.default_bank_code.strip().upper()[:20]
    if payload.complete_onboarding:
        business.fiscal_onboarding_completed = True

    await write_audit(
        db,
        action=AuditAction.UPDATE,
        entity="business",
        entity_id=str(business.id),
        user_id=current_user.id,
        user_name=current_user.full_name,
        user_role=current_user.role_label,
        business_id=business.id,
        detail={
            "step": "WIZARD_STEP3_BANK",
            "default_bank_code": business.default_bank_code,
            "fiscal_onboarding_completed": business.fiscal_onboarding_completed,
        },
    )
    await db.commit()
    _invalidate_biz_cache(str(current_user.id))

    resp = {
        "status": "completed",
        "step": 3,
        "default_bank_code": business.default_bank_code,
        "fiscal_onboarding_completed": business.fiscal_onboarding_completed,
    }
    await idem.store(resp, status_code=200, business_id=str(business.id))
    return resp


# ── Importador Gratuito .OFX / .CSV ──────────────────────────────────

@router.post("/ofx/import", response_model=dict)
async def import_ofx_or_csv_json(
    payload: OfxJsonImportPayload,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    idem: IdempotencyContext = Depends(optional_idempotency),
):
    if idem.is_replay:
        return idem.replay_response()

    business = await _get_user_business(db, current_user)
    if payload.content_base64:
        raw_b64 = payload.content_base64.strip()
        if "," in raw_b64 and raw_b64.startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1]
        try:
            raw_bytes = base64.b64decode(raw_b64)
        except Exception:
            raise HTTPException(status_code=400, detail="Conteúdo Base64 do extrato inválido.")
    elif payload.content_text is not None:
        raw_bytes = payload.content_text.encode("utf-8")
    else:
        raise HTTPException(status_code=400, detail="Envie content_base64 ou content_text.")

    bank_code = payload.bank_code or getattr(business, "default_bank_code", None) or "GENERIC"
    result = await import_bank_statement_file(
        db,
        business_id=str(business.id),
        filename=payload.filename,
        raw_bytes=raw_bytes,
        bank_code=bank_code,
        auto_reconcile=payload.auto_reconcile,
    )
    await idem.store(result, status_code=200, business_id=str(business.id))
    return result


@router.post("/ofx/upload", response_model=dict)
async def upload_ofx_or_csv_multipart(
    file: UploadFile = File(...),
    bank_code: str = Form("GENERIC"),
    auto_reconcile: bool = Form(True),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    business = await _get_user_business(db, current_user)
    raw_bytes = await file.read()
    effective_bank = bank_code if bank_code != "GENERIC" else (getattr(business, "default_bank_code", None) or "GENERIC")
    return await import_bank_statement_file(
        db,
        business_id=str(business.id),
        filename=file.filename or "extrato.ofx",
        raw_bytes=raw_bytes,
        bank_code=effective_bank,
        auto_reconcile=auto_reconcile,
    )


@router.get("/ofx/statements", response_model=List[dict])
async def list_imported_statements(
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    business = await _get_user_business(db, current_user)
    rows = (
        await db.execute(
            select(BankStatementOfx)
            .where(BankStatementOfx.business_id == str(business.id))
            .order_by(BankStatementOfx.posted_at.desc())
            .limit(min(max(limit, 1), 500))
        )
    ).scalars().all()

    return [
        {
            "id": str(r.id),
            "bank_code": r.bank_code,
            "account_ref": r.account_ref,
            "source_format": r.source_format,
            "fitid": r.fitid,
            "posted_at": r.posted_at.isoformat() if r.posted_at else None,
            "amount": float(r.amount),
            "tx_type": r.tx_type,
            "memo": r.memo,
            "reconciled": bool(r.reconciled),
            "matched_invoice_id": str(r.matched_invoice_id) if r.matched_invoice_id else None,
        }
        for r in rows
    ]


# ── Emissão Real PIX/Boleto Asaas & NFS-e Nacional ───────────────────

@router.post("/asaas/charge/{invoice_id}", response_model=dict)
async def generate_real_asaas_charge(
    invoice_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    idem: IdempotencyContext = Depends(optional_idempotency),
):
    if idem.is_replay:
        return idem.replay_response()

    business = await _get_user_business(db, current_user)
    invoice = (
        await db.execute(
            select(BillingInvoice).where(
                BillingInvoice.id == str(invoice_id),
                BillingInvoice.business_id == str(business.id),
            )
        )
    ).scalar_one_or_none()
    if invoice is None:
        raise HTTPException(status_code=404, detail="Fatura não encontrada.")

    result = await create_asaas_charge_for_invoice(db, invoice)
    await db.commit()
    await idem.store(result, status_code=200, business_id=str(business.id))
    return result


@router.post("/nfse/emit/{invoice_id}", response_model=dict)
async def emit_nfse_endpoint(
    invoice_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    idem: IdempotencyContext = Depends(optional_idempotency),
):
    if idem.is_replay:
        return idem.replay_response()

    business = await _get_user_business(db, current_user)
    result = await emit_nfse_for_invoice(
        db,
        str(invoice_id),
        business_id=str(business.id),
        dispatch_orbrick=True,
    )
    await idem.store(result, status_code=200, business_id=str(business.id))
    return result


@router.get("/nfse/emissions", response_model=List[dict])
async def list_nfse_emissions(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    business = await _get_user_business(db, current_user)
    rows = (
        await db.execute(
            select(NFSeEmission)
            .where(NFSeEmission.business_id == str(business.id))
            .order_by(NFSeEmission.created_at.desc())
        )
    ).scalars().all()

    return [
        {
            "id": str(r.id),
            "billing_invoice_id": str(r.billing_invoice_id),
            "dps_serie": r.dps_serie,
            "dps_number": r.dps_number,
            "dps_id": r.dps_id,
            "nfse_number": r.nfse_number,
            "chave_acesso": r.chave_acesso,
            "ambiente": r.ambiente,
            "status": r.status,
            "has_xml": bool(r.xml_nfse),
            "has_danfse": bool(r.danfse_pdf_b64),
            "orbrick_dispatched": bool(r.orbrick_dispatched),
            "error_code": r.error_code,
            "error_message": r.error_message,
            "issued_at": r.issued_at.isoformat() if r.issued_at else None,
        }
        for r in rows
    ]


@router.get("/nfse/{invoice_id}/xml")
async def download_nfse_xml(
    invoice_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    business = await _get_user_business(db, current_user)
    row = (
        await db.execute(
            select(NFSeEmission).where(
                NFSeEmission.billing_invoice_id == str(invoice_id),
                NFSeEmission.business_id == str(business.id),
            )
        )
    ).scalar_one_or_none()
    if row is None or not row.xml_nfse:
        raise HTTPException(status_code=404, detail="XML da NFS-e não encontrado para esta fatura.")
    return Response(
        content=row.xml_nfse,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="nfse_{row.nfse_number or row.dps_number}.xml"'},
    )


@router.get("/nfse/{invoice_id}/danfse")
async def download_nfse_danfse(
    invoice_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    business = await _get_user_business(db, current_user)
    row = (
        await db.execute(
            select(NFSeEmission).where(
                NFSeEmission.billing_invoice_id == str(invoice_id),
                NFSeEmission.business_id == str(business.id),
            )
        )
    ).scalar_one_or_none()
    if row is None or not row.danfse_pdf_b64:
        raise HTTPException(status_code=404, detail="DANFSe PDF não disponível para esta fatura.")
    pdf_bytes = base64.b64decode(row.danfse_pdf_b64)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="danfse_{row.nfse_number or row.dps_number}.pdf"'},
    )
