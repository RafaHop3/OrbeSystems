"""
INHO – Router: Cobrança de Despesas Repassáveis (Rateio + Vínculo Obrigatório de NF)

Fluxo (Manual 45):
  1. POST   /api/v1/recharges/                 cria cobrança com itens rateáveis + comprovante por item  -> AWAITING_INVOICE
  2. POST   /api/v1/recharges/{id}/invoice     anexa NF emitida no CNPJ do tomador (valida CNPJ e valor) -> INVOICED
  3. POST   /api/v1/recharges/{id}/release     gera BillingInvoice (PIX) e libera p/ régua OrBrick       -> RELEASED
  4. GET    /api/v1/recharges/{id}/dossier     dossiê consolidado imprimível (espelho + NF + comprovantes)
Regras: tenant sempre da sessão; > R$ 5.000,00 só Administrador libera (Dual-Control, Manual 06/10).
"""
import html
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.deps import get_current_user
from db.session import get_db
from models.models import (
    AuditAction, BillingInvoice, BillingStatus, CRMContact, ExpenseRecharge,
    ExpenseRechargeItem, InvoiceType, PaymentMethod, User,
)
from routers.billing import _generate_authenticated_pix_code, _get_user_business
from routers.crm import get_uuid
from services.audit import write_audit

router = APIRouter(prefix="/api/v1/recharges", tags=["Cobrança de Despesas Repassáveis"])

DUAL_CONTROL_LIMIT = Decimal("5000.00")
_CENT = Decimal("0.01")


def _q(v) -> Decimal:
    return Decimal(str(v)).quantize(_CENT, rounding=ROUND_HALF_UP)


def _digits(v: Optional[str]) -> str:
    return re.sub(r"\D", "", v or "")


def _is_admin(user: User) -> bool:
    return str(getattr(user, "role", "") or "").lower() in ("admin", "super_admin", "userrole.admin", "userrole.super_admin")


def _safe_url(url: str) -> str:
    u = (url or "").strip()
    if not re.match(r"^https?://", u, re.IGNORECASE):
        raise HTTPException(422, "O link do comprovante/arquivo deve começar com http:// ou https:// (envie o arquivo pelo repositório de anexos).")
    return u


# ── Schemas ─────────────────────────────────────────────────────────
class RechargeItemIn(BaseModel):
    description: str = Field(min_length=2, max_length=255)
    supplier_name: Optional[str] = None
    origin_amount: Decimal = Field(gt=0)
    share_mode: str = "PERCENT"  # PERCENT | FIXED
    share_value: Decimal = Field(gt=0)
    proof_filename: Optional[str] = None
    proof_file_url: str


class RechargeCreate(BaseModel):
    crm_contact_id: uuid.UUID
    title: str = Field(min_length=2, max_length=255)
    notes: Optional[str] = None
    due_date: datetime
    competence_date: Optional[datetime] = None
    items: List[RechargeItemIn] = Field(min_length=1, max_length=100)


class RechargeInvoiceAttach(BaseModel):
    nf_number: str = Field(min_length=1, max_length=60)
    nf_tomador_cnpj: str
    nf_amount: Decimal = Field(gt=0)
    nf_key: Optional[str] = None
    nf_issued_at: Optional[datetime] = None
    nf_file_url: Optional[str] = None


class RechargeItemOut(BaseModel):
    id: uuid.UUID
    description: str
    supplier_name: Optional[str] = None
    origin_amount: Decimal
    share_mode: str
    share_value: Decimal
    charged_amount: Decimal
    proof_filename: Optional[str] = None
    proof_file_url: str

    class Config:
        from_attributes = True


class RechargeOut(BaseModel):
    id: uuid.UUID
    crm_contact_id: uuid.UUID
    title: str
    notes: Optional[str] = None
    status: str
    total_amount: Decimal
    due_date: datetime
    nf_number: Optional[str] = None
    nf_key: Optional[str] = None
    nf_tomador_cnpj: Optional[str] = None
    nf_amount: Optional[Decimal] = None
    nf_file_url: Optional[str] = None
    billing_invoice_id: Optional[uuid.UUID] = None
    created_by_name: Optional[str] = None
    created_at: datetime
    items: List[RechargeItemOut] = []


# ── Helpers ─────────────────────────────────────────────────────────
async def _load(db: AsyncSession, business, recharge_id: str):
    rec = (await db.execute(select(ExpenseRecharge).where(
        ExpenseRecharge.id == get_uuid(recharge_id),
        ExpenseRecharge.business_id == get_uuid(business.id),
    ))).scalars().first()
    if not rec:
        raise HTTPException(404, "Cobrança não encontrada.")
    items = (await db.execute(select(ExpenseRechargeItem).where(
        ExpenseRechargeItem.recharge_id == rec.id,
        ExpenseRechargeItem.business_id == get_uuid(business.id),
    ).order_by(ExpenseRechargeItem.created_at.asc()))).scalars().all()
    return rec, items


def _out(rec: ExpenseRecharge, items) -> RechargeOut:
    out = RechargeOut.model_validate(rec, from_attributes=True)
    out.items = [RechargeItemOut.model_validate(i, from_attributes=True) for i in items]
    return out


def _compute_charged(item: RechargeItemIn) -> Decimal:
    mode = (item.share_mode or "PERCENT").upper()
    origin = _q(item.origin_amount)
    if mode == "PERCENT":
        if item.share_value > 100:
            raise HTTPException(422, f"Item '{item.description}': o percentual não pode passar de 100%.")
        return _q(origin * Decimal(str(item.share_value)) / Decimal("100"))
    if mode == "FIXED":
        if _q(item.share_value) > origin:
            raise HTTPException(422, f"Item '{item.description}': o valor dedicado não pode ser maior que o valor do comprovante (R$ {origin}).")
        return _q(item.share_value)
    raise HTTPException(422, "share_mode deve ser PERCENT ou FIXED.")


async def _audit(db, user, business, action, rec, detail):
    await write_audit(
        db, action=action, entity="expense_recharge", entity_id=str(rec.id),
        user_id=user.id, user_name=user.full_name, user_role=user.role_label,
        business_id=business.id, detail=detail,
    )


# ── Endpoints ───────────────────────────────────────────────────────
@router.post("/", response_model=RechargeOut, status_code=status.HTTP_201_CREATED)
async def create_recharge(
    payload: RechargeCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    business = await _get_user_business(db, current_user)
    b_id = get_uuid(business.id)
    contact = (await db.execute(select(CRMContact).where(
        CRMContact.id == get_uuid(str(payload.crm_contact_id)), CRMContact.business_id == b_id,
    ))).scalars().first()
    if not contact:
        raise HTTPException(404, "Cliente/Cooperativa não encontrado nesta empresa.")
    if len(_digits(contact.document)) != 14:
        raise HTTPException(422, "O cadastro precisa ter um CNPJ válido (14 números) para receber a cobrança e a nota fiscal.")

    rec = ExpenseRecharge(
        id=get_uuid(str(uuid.uuid4())), business_id=b_id, crm_contact_id=contact.id,
        title=payload.title.strip(), notes=payload.notes, status="AWAITING_INVOICE",
        due_date=payload.due_date, competence_date=payload.competence_date or payload.due_date,
        total_amount=Decimal("0"),
        created_by_id=str(current_user.id), created_by_name=current_user.full_name,
    )
    total = Decimal("0")
    new_items = []
    for it in payload.items:
        charged = _compute_charged(it)
        total += charged
        new_items.append(ExpenseRechargeItem(
            id=get_uuid(str(uuid.uuid4())), business_id=b_id, recharge_id=rec.id,
            description=it.description.strip(), supplier_name=it.supplier_name,
            origin_amount=_q(it.origin_amount), share_mode=it.share_mode.upper(),
            share_value=it.share_value, charged_amount=charged,
            proof_filename=it.proof_filename, proof_file_url=_safe_url(it.proof_file_url),
        ))
    rec.total_amount = _q(total)
    db.add(rec)
    await db.flush()
    db.add_all(new_items)
    await db.commit()
    await db.refresh(rec)
    await _audit(db, current_user, business, AuditAction.CREATE, rec,
                 {"title": rec.title, "total": float(rec.total_amount), "items": len(new_items), "contact": contact.name})
    return _out(rec, new_items)


@router.get("/", response_model=List[RechargeOut])
async def list_recharges(
    status_filter: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    business = await _get_user_business(db, current_user)
    q = select(ExpenseRecharge).where(ExpenseRecharge.business_id == get_uuid(business.id))
    if status_filter:
        q = q.where(ExpenseRecharge.status == status_filter.upper())
    recs = (await db.execute(q.order_by(ExpenseRecharge.created_at.desc()).limit(200))).scalars().all()
    return [RechargeOut.model_validate(r, from_attributes=True) for r in recs]


@router.get("/{recharge_id}", response_model=RechargeOut)
async def get_recharge(
    recharge_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    business = await _get_user_business(db, current_user)
    rec, items = await _load(db, business, recharge_id)
    return _out(rec, items)


@router.post("/{recharge_id}/invoice", response_model=RechargeOut)
async def attach_invoice(
    recharge_id: str,
    payload: RechargeInvoiceAttach,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Anexa a NF emitida contra o CNPJ do tomador. Valida CNPJ, chave e valor antes de avançar."""
    business = await _get_user_business(db, current_user)
    rec, items = await _load(db, business, recharge_id)
    if rec.status not in ("AWAITING_INVOICE", "INVOICED"):
        raise HTTPException(409, f"Não é possível alterar a NF com a cobrança em status {rec.status}.")

    contact = (await db.execute(select(CRMContact).where(
        CRMContact.id == rec.crm_contact_id, CRMContact.business_id == get_uuid(business.id),
    ))).scalars().first()
    expected_cnpj = _digits(contact.document if contact else "")
    nf_cnpj = _digits(payload.nf_tomador_cnpj)
    if not expected_cnpj or nf_cnpj != expected_cnpj:
        raise HTTPException(422, "A nota fiscal precisa estar emitida no CNPJ do cliente/cooperativa desta cobrança. O CNPJ informado na NF é diferente do cadastro.")
    if payload.nf_key:
        key = _digits(payload.nf_key)
        if len(key) != 44:
            raise HTTPException(422, "A chave de acesso da NF deve ter 44 números.")
        rec.nf_key = key
    if abs(_q(payload.nf_amount) - _q(rec.total_amount)) > _CENT:
        raise HTTPException(422, f"O valor da NF (R$ {_q(payload.nf_amount)}) deve ser igual ao total da cobrança (R$ {_q(rec.total_amount)}).")

    rec.nf_number = payload.nf_number.strip()
    rec.nf_tomador_cnpj = nf_cnpj
    rec.nf_amount = _q(payload.nf_amount)
    rec.nf_issued_at = payload.nf_issued_at or datetime.now(timezone.utc)
    rec.nf_file_url = _safe_url(payload.nf_file_url) if payload.nf_file_url else None
    rec.status = "INVOICED"
    await db.commit()
    await db.refresh(rec)
    await _audit(db, current_user, business, AuditAction.UPDATE, rec,
                 {"event": "NF_ATTACHED", "nf_number": rec.nf_number, "nf_amount": float(rec.nf_amount)})
    return _out(rec, items)


@router.post("/{recharge_id}/release", response_model=RechargeOut)
async def release_recharge(
    recharge_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Gera a fatura PIX (BillingInvoice) e libera para a régua D-3/D0/D+3 do OrBrick."""
    from routers.accounting import ensure_period_not_closed

    business = await _get_user_business(db, current_user)
    rec, items = await _load(db, business, recharge_id)
    if rec.status == "RELEASED":
        raise HTTPException(409, "Esta cobrança já foi liberada.")
    if rec.status != "INVOICED" or not rec.nf_number:
        raise HTTPException(409, "AWAITING_INVOICE: anexe a nota fiscal emitida no CNPJ do cliente/cooperativa antes de liberar a cobrança.")
    if _q(rec.total_amount) > DUAL_CONTROL_LIMIT and not _is_admin(current_user):
        raise HTTPException(403, "DUAL_CONTROL_REQUIRED: cobranças acima de R$ 5.000,00 só podem ser liberadas pelo gestor.")

    await ensure_period_not_closed(db, business.id, rec.competence_date or rec.due_date)
    contact = (await db.execute(select(CRMContact).where(
        CRMContact.id == rec.crm_contact_id, CRMContact.business_id == get_uuid(business.id),
    ))).scalars().first()

    invoice_id = uuid.uuid4()
    amount = _q(rec.total_amount)
    pix_code, _ = await _generate_authenticated_pix_code(db, get_uuid(business.id), invoice_id, amount, contact.name)
    inv = BillingInvoice(
        id=get_uuid(invoice_id), business_id=get_uuid(business.id), crm_contact_id=contact.id,
        invoice_type=InvoiceType.OUTROS, customer_name=contact.name, customer_phone=contact.phone,
        customer_email=contact.email, customer_doc=contact.document, amount=amount,
        due_date=rec.due_date, data_competencia=rec.competence_date or rec.due_date,
        status=BillingStatus.PENDING, pix_code=pix_code,
        payment_method=PaymentMethod.PIX,
        description=f"{rec.title} | NF {rec.nf_number} | Repasse de despesas",
        created_by_id=get_uuid(current_user.id), created_by_name=current_user.full_name,
        updated_by_id=get_uuid(current_user.id), updated_by_name=current_user.full_name,
    )
    db.add(inv)
    rec.billing_invoice_id = inv.id
    rec.status = "RELEASED"
    rec.released_by_name = current_user.full_name
    rec.released_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(rec)
    await _audit(db, current_user, business, AuditAction.UPDATE, rec,
                 {"event": "RELEASED", "invoice_id": str(inv.id), "amount": float(amount), "nf_number": rec.nf_number})
    return _out(rec, items)


@router.post("/{recharge_id}/cancel", response_model=RechargeOut)
async def cancel_recharge(
    recharge_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    business = await _get_user_business(db, current_user)
    rec, items = await _load(db, business, recharge_id)
    if rec.status == "RELEASED":
        raise HTTPException(409, "Cobrança já liberada: cancele a fatura gerada em Recebimentos.")
    rec.status = "CANCELLED"
    await db.commit()
    await db.refresh(rec)
    await _audit(db, current_user, business, AuditAction.UPDATE, rec, {"event": "CANCELLED"})
    return _out(rec, items)


@router.get("/{recharge_id}/dossier", response_class=HTMLResponse)
async def recharge_dossier(
    recharge_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Dossiê único (espelho + NF + comprovantes) pronto para imprimir / Salvar como PDF."""
    business = await _get_user_business(db, current_user)
    rec, items = await _load(db, business, recharge_id)
    contact = (await db.execute(select(CRMContact).where(
        CRMContact.id == rec.crm_contact_id, CRMContact.business_id == get_uuid(business.id),
    ))).scalars().first()
    e = html.escape

    def brl(v) -> str:
        return "R$ " + f"{_q(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    rows = "".join(
        f"<tr><td>{e(i.description)}<br><small>{e(i.supplier_name or '')}</small></td>"
        f"<td class='n'>{brl(i.origin_amount)}</td>"
        f"<td class='n'>{e(str(i.share_value))}{'%' if i.share_mode == 'PERCENT' else ' (fixo)'}</td>"
        f"<td class='n'><b>{brl(i.charged_amount)}</b></td>"
        f"<td><a href='{e(i.proof_file_url)}' target='_blank' rel='noopener'>{e(i.proof_filename or 'Comprovante')}</a></td></tr>"
        for i in items
    )
    nf_block = (
        f"<p><b>NF nº {e(rec.nf_number)}</b> — CNPJ tomador {e(rec.nf_tomador_cnpj or '')} — {brl(rec.nf_amount or 0)}"
        + (f"<br>Chave: {e(rec.nf_key)}" if rec.nf_key else "")
        + (f"<br><a href='{e(rec.nf_file_url)}' target='_blank' rel='noopener'>Abrir arquivo da NF</a>" if rec.nf_file_url else "")
        + "</p>"
        if rec.nf_number else "<p style='color:#b45309'><b>Nota fiscal ainda não anexada.</b></p>"
    )
    body = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><title>Dossiê de Cobrança — {e(rec.title)}</title>
<style>body{{font-family:Arial,sans-serif;margin:32px;color:#0f172a}}h1{{font-size:20px}}table{{width:100%;border-collapse:collapse;margin:12px 0}}
th,td{{border:1px solid #cbd5e1;padding:8px;font-size:12px;text-align:left}}th{{background:#f1f5f9}}.n{{text-align:right}}
.tot{{font-size:16px;text-align:right}}@media print{{.np{{display:none}}}}</style></head><body>
<button class="np" onclick="window.print()">Imprimir / Salvar como PDF</button>
<h1>Dossiê de Prestação de Contas — {e(rec.title)}</h1>
<p><b>{e(business.name)}</b> → <b>{e(contact.name if contact else '')}</b> (CNPJ {e(contact.document if contact else '')})<br>
Vencimento: {rec.due_date.strftime('%d/%m/%Y')} — Status: {e(rec.status)}</p>
<h2>1. Espelho da Cobrança</h2>
<table><tr><th>Item</th><th>Valor do comprovante</th><th>Rateio</th><th>Valor cobrado</th><th>Comprovante de origem</th></tr>{rows}</table>
<p class="tot">Total cobrado: <b>{brl(rec.total_amount)}</b></p>
<h2>2. Nota Fiscal no CNPJ do Tomador</h2>{nf_block}
<p><small>Gerado em {datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M UTC')} — Orbe INHO</small></p></body></html>"""
    return HTMLResponse(content=body)
