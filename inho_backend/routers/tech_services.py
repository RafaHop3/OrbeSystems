"""
INHO – Router: Vertical 5 — INHO Tech & Serviços B2B (`TECH_SAAS_B2B` — Manual 53)
═══════════════════════════════════════════════════════════════════════════════════════
Gerencia operações B2B de software houses, agências e da própria Orbe Systems (dogfooding):
  1. GET    /api/v1/tech-services/metrics                MRR, inadimplência, meta 5 clientes, Termômetro Teto MEI R$ 81.000/ano, SLA e vencimentos
  2. GET    /api/v1/tech-services/available-client-nodes Lista read-only de nós INHO (restrita a super_admin p/ vínculo dogfooding)
  3. CRUD   /api/v1/tech-services/contracts              Contratos recorrentes/MRR, reajustes, vínculo read-only ao nó e geração de fatura
  4. CRUD   /api/v1/tech-services/projects               Projetos, ambientes, checklists de onboarding e vencimentos (Domínio/SSL/A1 sem senhas em texto puro)
  5. CRUD   /api/v1/tech-services/tickets                Chamados técnicos com protocolo automático e controle de SLA

Regras Zero-Break (Manuais 02, 06, 16, 45a, 49 e 51):
  - Feature gate obrigatório `ensure_plan_feature(biz, "tech_services_module_enabled")` -> HTTP 402.
  - Isolamento estrito por `business_id` da sessão autenticada.
  - RBAC sempre normalizado com `.lower()` e bloqueio `HTTP 403` de escrita para `VIEWER`.
  - Proibido armazenar senhas, chaves privadas ou tokens de API em texto puro nos registros de projetos/contratos.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import String, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.deps import get_current_user, normalize_user_role, require_write_access
from core.entitlements import ensure_plan_feature
from db.session import get_db
from models.models import (
    AuditAction,
    BillingInvoice,
    BillingStatus,
    Business,
    BusinessOperator,
    ContactCategory,
    CRMContact,
    InvoiceType,
    PaymentMethod,
    ServiceContract,
    ServiceProject,
    ServiceTicket,
    User,
)
from routers.billing import _generate_authenticated_pix_code, _get_user_business
from services.audit import write_audit

router = APIRouter(prefix="/api/v1/tech-services", tags=["INHO Tech & Serviços B2B"])

MEI_ANNUAL_CEILING_CENTS = 8_100_000   # R$ 81.000,00 / ano
MEI_MONTHLY_PRORATA_CENTS = 675_000    # R$ 6.750,00 / mês
DEFAULT_CLIENT_GOAL = 5

_SLA_HOURS_BY_PRIORITY: Dict[str, int] = {
    "CRITICAL": 2,
    "HIGH": 4,
    "MEDIUM": 8,
    "LOW": 24,
}

_SECRET_LEAK_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----", re.IGNORECASE),
    re.compile(r"\b(?:sk_live|rk_live|whsec|ghp|gho|xoxb|AIza)[_\-A-Za-z0-9]{12,}"),
    re.compile(r"(?:postgres(?:ql)?|mysql|redis|mongodb(?:\+srv)?)://[^/\s:@]+:[^/\s@]+@", re.IGNORECASE),
    re.compile(r"\b(?:password|passwd|senha|api_secret|client_secret|pfx_password)\s*[:=]\s*\S+", re.IGNORECASE),
]


def _assert_no_plaintext_secrets(*values: Optional[str]) -> None:
    """Impede persistência acidental de senhas, chaves privadas ou tokens em campos descritivos."""
    for raw in values:
        if not raw:
            continue
        for pat in _SECRET_LEAK_PATTERNS:
            if pat.search(raw):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        "SECRET_IN_PLAINTEXT_BLOCKED: Detectado padrão de senha, chave privada ou token de API em texto puro. "
                        "Armazene credenciais sensíveis exclusivamente no cofre criptografado MultiFernet."
                    ),
                )


async def _require_tech_services_business(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Business:
    biz = await _get_user_business(db, current_user)
    ensure_plan_feature(biz, "tech_services_module_enabled")
    return biz


def _parse_iso_date(val: Optional[str]) -> Optional[date]:
    if not val:
        return None
    clean = val.strip()[:10]
    try:
        return date.fromisoformat(clean)
    except ValueError:
        return None


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


# ── Pydantic Schemas ─────────────────────────────────────────────────────────

class ChecklistItemSchema(BaseModel):
    id: str
    label: str = Field(..., min_length=1, max_length=240)
    done: bool = False


class ServiceContractCreate(BaseModel):
    client_name: str = Field(..., min_length=2, max_length=200)
    client_document: Optional[str] = Field(None, max_length=30)
    contact_name: Optional[str] = Field(None, max_length=150)
    contact_phone: Optional[str] = Field(None, max_length=40)
    contact_email: Optional[str] = Field(None, max_length=200)
    crm_contact_id: Optional[str] = None
    client_business_id: Optional[str] = None
    service_plan_name: str = Field(..., min_length=2, max_length=160)
    mrr_cents: int = Field(0, ge=0)
    setup_fee_cents: int = Field(0, ge=0)
    billing_day: int = Field(10, ge=1, le=28)
    status: str = "ACTIVE"
    readjustment_index: str = "IPCA"
    next_readjustment_date: Optional[str] = None
    planned_mrr_cents: Optional[int] = Field(None, ge=0)
    start_date: Optional[str] = None
    notes: Optional[str] = None


class ServiceContractUpdate(BaseModel):
    client_name: Optional[str] = Field(None, min_length=2, max_length=200)
    client_document: Optional[str] = Field(None, max_length=30)
    contact_name: Optional[str] = Field(None, max_length=150)
    contact_phone: Optional[str] = Field(None, max_length=40)
    contact_email: Optional[str] = Field(None, max_length=200)
    client_business_id: Optional[str] = None
    service_plan_name: Optional[str] = Field(None, min_length=2, max_length=160)
    mrr_cents: Optional[int] = Field(None, ge=0)
    setup_fee_cents: Optional[int] = Field(None, ge=0)
    billing_day: Optional[int] = Field(None, ge=1, le=28)
    status: Optional[str] = None
    readjustment_index: Optional[str] = None
    next_readjustment_date: Optional[str] = None
    planned_mrr_cents: Optional[int] = Field(None, ge=0)
    start_date: Optional[str] = None
    notes: Optional[str] = None


class GenerateContractInvoiceRequest(BaseModel):
    due_date: Optional[str] = None
    description: Optional[str] = None


class ServiceProjectCreate(BaseModel):
    contract_id: str
    project_name: str = Field(..., min_length=2, max_length=200)
    environment_type: str = "PRODUCTION"
    production_url: Optional[str] = Field(None, max_length=500)
    repo_or_stack: Optional[str] = Field(None, max_length=255)
    stage: str = "ONBOARDING"
    checklist: Optional[List[ChecklistItemSchema]] = None
    domain_expires_at: Optional[str] = None
    ssl_expires_at: Optional[str] = None
    cert_a1_expires_at: Optional[str] = None
    technical_notes: Optional[str] = None


class ServiceProjectUpdate(BaseModel):
    project_name: Optional[str] = Field(None, min_length=2, max_length=200)
    environment_type: Optional[str] = None
    production_url: Optional[str] = Field(None, max_length=500)
    repo_or_stack: Optional[str] = Field(None, max_length=255)
    stage: Optional[str] = None
    checklist: Optional[List[ChecklistItemSchema]] = None
    domain_expires_at: Optional[str] = None
    ssl_expires_at: Optional[str] = None
    cert_a1_expires_at: Optional[str] = None
    technical_notes: Optional[str] = None


class ServiceTicketCreate(BaseModel):
    contract_id: str
    project_id: Optional[str] = None
    title: str = Field(..., min_length=3, max_length=220)
    description: Optional[str] = None
    category: str = "SUPORTE"
    priority: str = "MEDIUM"
    sla_hours: Optional[int] = Field(None, ge=1, le=720)
    assigned_to_name: Optional[str] = Field(None, max_length=150)


class ServiceTicketUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=3, max_length=220)
    description: Optional[str] = None
    category: Optional[str] = None
    priority: Optional[str] = None
    status: Optional[str] = None
    resolution_notes: Optional[str] = None
    assigned_to_name: Optional[str] = Field(None, max_length=150)


# ── Helpers de Serialização ──────────────────────────────────────────────────

async def _build_client_node_snapshots(
    db: AsyncSession,
    client_biz_ids: List[str],
) -> Dict[str, Dict[str, Any]]:
    """
    Carrega metadados estritamente read-only do nó INHO vinculado (nome, plano, status, uso de operadores/IA),
    sem expor registros financeiros, contatos ou cooperados internos do cliente.
    """
    clean_ids = list({cid for cid in client_biz_ids if cid})
    if not clean_ids:
        return {}

    biz_rows = (
        await db.execute(
            select(Business).where(cast(Business.id, String).in_(clean_ids))
        )
    ).scalars().all()

    op_counts_rows = (
        await db.execute(
            select(cast(BusinessOperator.business_id, String), func.count(BusinessOperator.id))
            .where(cast(BusinessOperator.business_id, String).in_(clean_ids))
            .group_by(cast(BusinessOperator.business_id, String))
        )
    ).all()
    op_counts = {str(r[0]): int(r[1] or 0) for r in op_counts_rows}

    snapshots: Dict[str, Dict[str, Any]] = {}
    for b in biz_rows:
        bid_str = str(b.id)
        snapshots[bid_str] = {
            "id": bid_str,
            "short_id": bid_str[:8],
            "name": b.name,
            "plan_tier": getattr(b, "plan_tier", "INHO_ESSENCIAL"),
            "vertical_type": getattr(b, "vertical_type", "SERVICOS_B2B"),
            "subscription_status": getattr(b, "subscription_status", "active"),
            "operators_count": max(1, op_counts.get(bid_str, 1)),
            "max_operators": int(getattr(b, "max_operators", 3) or 3),
            "monthly_ai_used": int(getattr(b, "monthly_ai_used", 0) or 0),
            "monthly_ai_quota": int(getattr(b, "monthly_ai_quota", 0) or 0),
        }
    return snapshots


def _serialize_contract(
    c: ServiceContract,
    node_snapshots: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    cbid = str(c.client_business_id) if c.client_business_id else None
    return {
        "id": str(c.id),
        "business_id": str(c.business_id),
        "crm_contact_id": str(c.crm_contact_id) if c.crm_contact_id else None,
        "client_business_id": cbid,
        "linked_client_node": node_snapshots.get(cbid) if cbid else None,
        "client_name": c.client_name,
        "client_document": c.client_document,
        "contact_name": c.contact_name,
        "contact_phone": c.contact_phone,
        "contact_email": c.contact_email,
        "service_plan_name": c.service_plan_name,
        "mrr_cents": int(c.mrr_cents or 0),
        "mrr_brl": round(int(c.mrr_cents or 0) / 100.0, 2),
        "setup_fee_cents": int(c.setup_fee_cents or 0),
        "billing_day": int(c.billing_day or 10),
        "status": (c.status or "ACTIVE").upper(),
        "readjustment_index": (c.readjustment_index or "IPCA").upper(),
        "next_readjustment_date": c.next_readjustment_date,
        "planned_mrr_cents": int(c.planned_mrr_cents) if c.planned_mrr_cents is not None else None,
        "planned_mrr_brl": round(int(c.planned_mrr_cents) / 100.0, 2) if c.planned_mrr_cents is not None else None,
        "start_date": c.start_date,
        "notes": c.notes,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    }


def _compute_expiration_alerts(p: ServiceProject, contract_name: str, today: date) -> List[Dict[str, Any]]:
    alerts: List[Dict[str, Any]] = []
    for kind, label, raw_dt in [
        ("DOMAIN", "Domínio", p.domain_expires_at),
        ("SSL", "Certificado SSL", p.ssl_expires_at),
        ("CERT_A1", "Certificado Digital A1", p.cert_a1_expires_at),
    ]:
        dt_val = _parse_iso_date(raw_dt)
        if not dt_val:
            continue
        days_left = (dt_val - today).days
        if days_left <= 45:
            severity = "EXPIRED" if days_left < 0 else ("CRITICAL" if days_left <= 15 else "WARNING")
            alerts.append({
                "project_id": str(p.id),
                "project_name": p.project_name,
                "client_name": contract_name,
                "asset_type": kind,
                "asset_label": label,
                "expires_at": dt_val.isoformat(),
                "days_left": days_left,
                "severity": severity,
            })
    return alerts


def _serialize_project(p: ServiceProject, contract_map: Dict[str, str], today: date) -> Dict[str, Any]:
    try:
        checklist = json.loads(p.checklist_json or "[]")
        if not isinstance(checklist, list):
            checklist = []
    except Exception:
        checklist = []
    total_items = len(checklist)
    done_items = sum(1 for item in checklist if isinstance(item, dict) and item.get("done"))
    progress_pct = round((done_items / total_items) * 100.0, 1) if total_items > 0 else 0.0
    c_name = contract_map.get(str(p.contract_id), "Cliente B2B")

    return {
        "id": str(p.id),
        "business_id": str(p.business_id),
        "contract_id": str(p.contract_id),
        "client_name": c_name,
        "project_name": p.project_name,
        "environment_type": (p.environment_type or "PRODUCTION").upper(),
        "production_url": p.production_url,
        "repo_or_stack": p.repo_or_stack,
        "stage": (p.stage or "ONBOARDING").upper(),
        "checklist": checklist,
        "checklist_done": done_items,
        "checklist_total": total_items,
        "progress_pct": progress_pct,
        "domain_expires_at": p.domain_expires_at,
        "ssl_expires_at": p.ssl_expires_at,
        "cert_a1_expires_at": p.cert_a1_expires_at,
        "expiration_alerts": _compute_expiration_alerts(p, c_name, today),
        "technical_notes": p.technical_notes,
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }


def _serialize_ticket(t: ServiceTicket, contract_map: Dict[str, str], now_utc: datetime) -> Dict[str, Any]:
    st = (t.status or "OPEN").upper()
    due_utc = _ensure_utc(t.sla_due_at) or now_utc
    res_utc = _ensure_utc(t.resolved_at)
    is_closed = st in ("RESOLVED", "CLOSED")
    if is_closed and res_utc:
        breached = res_utc > due_utc
        rem_hours = 0.0
    elif is_closed:
        breached = False
        rem_hours = 0.0
    else:
        breached = now_utc > due_utc
        rem_hours = round((due_utc - now_utc).total_seconds() / 3600.0, 2)

    return {
        "id": str(t.id),
        "business_id": str(t.business_id),
        "contract_id": str(t.contract_id),
        "client_name": contract_map.get(str(t.contract_id), "Cliente B2B"),
        "project_id": str(t.project_id) if t.project_id else None,
        "protocol": t.protocol,
        "title": t.title,
        "description": t.description,
        "category": (t.category or "SUPORTE").upper(),
        "priority": (t.priority or "MEDIUM").upper(),
        "status": st,
        "sla_hours": int(t.sla_hours or 4),
        "sla_due_at": due_utc.isoformat(),
        "sla_breached": breached,
        "sla_remaining_hours": rem_hours,
        "resolved_at": res_utc.isoformat() if res_utc else None,
        "resolution_notes": t.resolution_notes,
        "assigned_to_name": t.assigned_to_name,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/available-client-nodes")
async def list_available_client_nodes(
    current_user: User = Depends(get_current_user),
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    """
    Para o super_admin da Orbe Systems (dogfooding), lista metadados read-only dos nós INHO
    para vínculo opcional `client_business_id`. Para software houses clientes comuns, retorna `[]`
    preservando 100% de isolamento multi-tenant.
    """
    role_val = normalize_user_role(current_user)
    if role_val not in ("super_admin", "superadmin"):
        return []

    rows = (
        await db.execute(
            select(Business)
            .where(cast(Business.id, String) != str(biz.id))
            .order_by(Business.created_at.desc())
        )
    ).scalars().all()

    out = []
    for b in rows:
        if str(b.name or "").startswith("Empresa de "):
            continue
        out.append({
            "id": str(b.id),
            "short_id": str(b.id)[:8],
            "name": b.name,
            "plan_tier": getattr(b, "plan_tier", "INHO_ESSENCIAL"),
            "vertical_type": getattr(b, "vertical_type", "SERVICOS_B2B"),
            "subscription_status": getattr(b, "subscription_status", "active"),
        })
    return out


@router.get("/metrics")
async def get_tech_services_metrics(
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    """
    Painel Executivo MRR, Inadimplência, Meta de 5 Clientes, SLA e Termômetro do Teto MEI (R$ 81.000/ano).
    """
    bid_str = str(biz.id)
    now_utc = datetime.now(timezone.utc)
    today = now_utc.date()

    contracts = (
        await db.execute(
            select(ServiceContract).where(cast(ServiceContract.business_id, String) == bid_str)
        )
    ).scalars().all()

    projects = (
        await db.execute(
            select(ServiceProject).where(cast(ServiceProject.business_id, String) == bid_str)
        )
    ).scalars().all()

    tickets = (
        await db.execute(
            select(ServiceTicket).where(cast(ServiceTicket.business_id, String) == bid_str)
        )
    ).scalars().all()

    active_contracts = [c for c in contracts if (c.status or "ACTIVE").upper() == "ACTIVE"]
    trial_contracts = [c for c in contracts if (c.status or "").upper() == "TRIAL"]
    past_due_contracts = [c for c in contracts if (c.status or "").upper() == "PAST_DUE"]
    paused_or_canceled = [c for c in contracts if (c.status or "").upper() in ("PAUSED", "CANCELED")]

    billable_contracts = active_contracts + past_due_contracts
    mrr_cents = sum(int(c.mrr_cents or 0) for c in billable_contracts)
    planned_next_mrr_cents = sum(
        int(c.planned_mrr_cents if c.planned_mrr_cents is not None else (c.mrr_cents or 0))
        for c in billable_contracts
    )
    past_due_mrr_cents = sum(int(c.mrr_cents or 0) for c in past_due_contracts)

    # Soma faturas reais pagas no ano corrente e faturas vencidas em inho.billing_invoices deste nó
    year_start = datetime(today.year, 1, 1, tzinfo=timezone.utc)
    invoices = (
        await db.execute(
            select(BillingInvoice).where(cast(BillingInvoice.business_id, String) == bid_str)
        )
    ).scalars().all()

    ytd_paid_cents = 0
    overdue_invoices_cents = 0
    for inv in invoices:
        inv_st = inv.status.value if hasattr(inv.status, "value") else str(inv.status or "")
        amt_cents = int(round(float(inv.amount or 0) * 100))
        inv_dt = _ensure_utc(inv.data_competencia or inv.due_date or inv.created_at)
        if inv_st == BillingStatus.PAID.value and inv_dt and inv_dt >= year_start:
            ytd_paid_cents += amt_cents
        elif inv_st in (BillingStatus.PENDING.value, BillingStatus.OVERDUE.value):
            due_dt = _ensure_utc(inv.due_date)
            if inv_st == BillingStatus.OVERDUE.value or (due_dt and due_dt < now_utc):
                overdue_invoices_cents += amt_cents

    total_overdue_cents = max(past_due_mrr_cents, overdue_invoices_cents)
    delinquency_rate_pct = round((total_overdue_cents / mrr_cents) * 100.0, 2) if mrr_cents > 0 else 0.0

    # Termômetro do Teto Anual do MEI (R$ 81.000,00 / ano = 8.100.000 centavos)
    remaining_months = max(0, 12 - today.month)
    effective_ytd_cents = max(ytd_paid_cents, mrr_cents)
    projected_year_total_cents = effective_ytd_cents + (mrr_cents * remaining_months)
    annualized_run_rate_cents = mrr_cents * 12

    mei_reference_cents = max(projected_year_total_cents, annualized_run_rate_cents)
    mei_usage_pct = round((mei_reference_cents / MEI_ANNUAL_CEILING_CENTS) * 100.0, 2)
    mei_headroom_cents = max(0, MEI_ANNUAL_CEILING_CENTS - mei_reference_cents)
    if mei_usage_pct >= 85.0:
        mei_alert_level = "CRITICAL_RED"
        mei_alert_message = "Atenção crítica (> 85% do teto MEI): planejar migração imediata para ME (Simples Nacional)."
    elif mei_usage_pct >= 70.0:
        mei_alert_level = "WARNING_AMBER"
        mei_alert_message = "Alerta preventivo (70%–85% do teto MEI): preparar transição contábil para ME."
    else:
        mei_alert_level = "SAFE_GREEN"
        mei_alert_message = "Enquadramento MEI 100% seguro e dentro da margem anual de R$ 81.000,00."

    # Meta inicial de 5 clientes pagantes
    client_goal_current = len(billable_contracts)
    client_goal_pct = min(100.0, round((client_goal_current / DEFAULT_CLIENT_GOAL) * 100.0, 1))

    # Vencimentos técnicos (Domínio / SSL / A1)
    contract_map = {str(c.id): c.client_name for c in contracts}
    expiring_assets: List[Dict[str, Any]] = []
    for p in projects:
        expiring_assets.extend(_compute_expiration_alerts(p, contract_map.get(str(p.contract_id), "Cliente B2B"), today))
    expiring_assets.sort(key=lambda x: x["days_left"])

    # SLA de Chamados
    serialized_tickets = [_serialize_ticket(t, contract_map, now_utc) for t in tickets]
    open_tickets = [t for t in serialized_tickets if t["status"] not in ("RESOLVED", "CLOSED")]
    breached_tickets = [t for t in serialized_tickets if t["sla_breached"]]
    within_sla_pct = (
        round(((len(serialized_tickets) - len(breached_tickets)) / len(serialized_tickets)) * 100.0, 1)
        if serialized_tickets
        else 100.0
    )

    return {
        "business_id": bid_str,
        "business_name": biz.name,
        "business_cnpj": getattr(biz, "cnpj", None),
        "contracts_summary": {
            "active_count": len(active_contracts),
            "trial_count": len(trial_contracts),
            "past_due_count": len(past_due_contracts),
            "paused_or_canceled_count": len(paused_or_canceled),
            "total_count": len(contracts),
        },
        "financial": {
            "mrr_cents": mrr_cents,
            "mrr_brl": round(mrr_cents / 100.0, 2),
            "arr_projected_cents": annualized_run_rate_cents,
            "arr_projected_brl": round(annualized_run_rate_cents / 100.0, 2),
            "planned_next_mrr_cents": planned_next_mrr_cents,
            "planned_next_mrr_brl": round(planned_next_mrr_cents / 100.0, 2),
            "overdue_cents": total_overdue_cents,
            "overdue_brl": round(total_overdue_cents / 100.0, 2),
            "delinquency_rate_pct": delinquency_rate_pct,
        },
        "client_goal": {
            "target": DEFAULT_CLIENT_GOAL,
            "current": client_goal_current,
            "progress_pct": client_goal_pct,
        },
        "mei_thermometer": {
            "annual_ceiling_cents": MEI_ANNUAL_CEILING_CENTS,
            "annual_ceiling_brl": round(MEI_ANNUAL_CEILING_CENTS / 100.0, 2),
            "monthly_prorata_cents": MEI_MONTHLY_PRORATA_CENTS,
            "monthly_prorata_brl": round(MEI_MONTHLY_PRORATA_CENTS / 100.0, 2),
            "ytd_recognized_cents": effective_ytd_cents,
            "ytd_recognized_brl": round(effective_ytd_cents / 100.0, 2),
            "projected_annual_cents": mei_reference_cents,
            "projected_annual_brl": round(mei_reference_cents / 100.0, 2),
            "headroom_cents": mei_headroom_cents,
            "headroom_brl": round(mei_headroom_cents / 100.0, 2),
            "usage_pct": mei_usage_pct,
            "alert_level": mei_alert_level,
            "alert_message": mei_alert_message,
        },
        "sla_overview": {
            "total_tickets": len(serialized_tickets),
            "open_tickets": len(open_tickets),
            "breached_sla_count": len(breached_tickets),
            "within_sla_pct": within_sla_pct,
        },
        "expiring_assets": expiring_assets,
    }


@router.get("/contracts")
async def list_service_contracts(
    status_filter: Optional[str] = Query(None, alias="status"),
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(ServiceContract)
        .where(cast(ServiceContract.business_id, String) == str(biz.id))
        .order_by(ServiceContract.created_at.desc())
    )
    if status_filter:
        stmt = stmt.where(func.upper(ServiceContract.status) == status_filter.strip().upper())

    rows = (await db.execute(stmt)).scalars().all()
    snapshots = await _build_client_node_snapshots(
        db, [str(r.client_business_id) for r in rows if r.client_business_id]
    )
    return [_serialize_contract(r, snapshots) for r in rows]


@router.post("/contracts", status_code=status.HTTP_201_CREATED)
async def create_service_contract(
    body: ServiceContractCreate,
    request: Request,
    current_user: User = Depends(require_write_access),
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    _assert_no_plaintext_secrets(body.notes, body.service_plan_name)
    bid_str = str(biz.id)

    # Vincula ou cria automaticamente o CRMContact(CUSTOMER) no nó do prestador para Billing/Repasses/OrBrick
    crm_cid: Optional[str] = None
    if body.crm_contact_id:
        existing_c = (
            await db.execute(
                select(CRMContact).where(
                    cast(CRMContact.id, String) == str(body.crm_contact_id),
                    cast(CRMContact.business_id, String) == bid_str,
                )
            )
        ).scalar_one_or_none()
        if not existing_c:
            raise HTTPException(status_code=404, detail="Contato CRM informado não pertence a esta empresa.")
        crm_cid = str(existing_c.id)
    else:
        existing_by_name = (
            await db.execute(
                select(CRMContact).where(
                    cast(CRMContact.business_id, String) == bid_str,
                    func.lower(CRMContact.name) == body.client_name.strip().lower(),
                )
            )
        ).scalars().first()
        if existing_by_name:
            crm_cid = str(existing_by_name.id)
        else:
            new_contact = CRMContact(
                id=str(uuid.uuid4()),
                business_id=biz.id,
                name=body.client_name.strip(),
                document=(body.client_document or "").strip() or None,
                email=(body.contact_email or "").strip() or None,
                phone=(body.contact_phone or "").strip() or None,
                contact_person=(body.contact_name or "").strip() or None,
                category=ContactCategory.CUSTOMER,
                is_active=True,
                notes=f"Cliente B2B vinculado ao módulo INHO Tech & Serviços ({body.service_plan_name}).",
            )
            db.add(new_contact)
            await db.flush()
            crm_cid = str(new_contact.id)

    client_biz_id: Optional[str] = None
    if body.client_business_id:
        # Vínculo read-only a outro nó da plataforma só é permitido para super_admin (dogfooding Orbe)
        if normalize_user_role(current_user) in ("super_admin", "superadmin"):
            target_node = (
                await db.execute(
                    select(Business).where(cast(Business.id, String) == str(body.client_business_id))
                )
            ).scalar_one_or_none()
            if target_node:
                client_biz_id = str(target_node.id)

    contract = ServiceContract(
        id=str(uuid.uuid4()),
        business_id=biz.id,
        crm_contact_id=crm_cid,
        client_business_id=client_biz_id,
        client_name=body.client_name.strip(),
        client_document=(body.client_document or "").strip() or None,
        contact_name=(body.contact_name or "").strip() or None,
        contact_phone=(body.contact_phone or "").strip() or None,
        contact_email=(body.contact_email or "").strip() or None,
        service_plan_name=body.service_plan_name.strip(),
        mrr_cents=int(body.mrr_cents),
        setup_fee_cents=int(body.setup_fee_cents),
        billing_day=int(body.billing_day),
        status=(body.status or "ACTIVE").strip().upper(),
        readjustment_index=(body.readjustment_index or "IPCA").strip().upper(),
        next_readjustment_date=(body.next_readjustment_date or "").strip() or None,
        planned_mrr_cents=body.planned_mrr_cents,
        start_date=(body.start_date or "").strip() or date.today().isoformat(),
        notes=body.notes,
    )
    db.add(contract)
    await db.flush()

    await write_audit(
        db,
        AuditAction.CREATE,
        "ServiceContract",
        user_id=current_user.id,
        user_name=current_user.full_name,
        business_id=biz.id,
        entity_id=str(contract.id),
        detail={"client_name": contract.client_name, "mrr_cents": contract.mrr_cents},
        request=request,
    )
    await db.commit()

    snapshots = await _build_client_node_snapshots(db, [client_biz_id] if client_biz_id else [])
    return _serialize_contract(contract, snapshots)


@router.patch("/contracts/{contract_id}")
async def update_service_contract(
    contract_id: str,
    body: ServiceContractUpdate,
    request: Request,
    current_user: User = Depends(require_write_access),
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    _assert_no_plaintext_secrets(body.notes, body.service_plan_name)
    contract = (
        await db.execute(
            select(ServiceContract).where(
                cast(ServiceContract.id, String) == contract_id,
                cast(ServiceContract.business_id, String) == str(biz.id),
            )
        )
    ).scalar_one_or_none()
    if not contract:
        raise HTTPException(status_code=404, detail="Contrato B2B não encontrado neste nó.")

    patch_data = body.model_dump(exclude_unset=True)
    if "client_business_id" in patch_data:
        raw_cbid = patch_data.pop("client_business_id")
        if not raw_cbid:
            contract.client_business_id = None
        elif normalize_user_role(current_user) in ("super_admin", "superadmin"):
            contract.client_business_id = str(raw_cbid)

    for field, val in patch_data.items():
        if field in ("status", "readjustment_index") and isinstance(val, str):
            val = val.strip().upper()
        setattr(contract, field, val)

    contract.updated_at = datetime.now(timezone.utc)
    await write_audit(
        db,
        AuditAction.UPDATE,
        "ServiceContract",
        user_id=current_user.id,
        user_name=current_user.full_name,
        business_id=biz.id,
        entity_id=str(contract.id),
        detail=patch_data,
        request=request,
    )
    await db.commit()

    cbid = str(contract.client_business_id) if contract.client_business_id else None
    snapshots = await _build_client_node_snapshots(db, [cbid] if cbid else [])
    return _serialize_contract(contract, snapshots)


@router.delete("/contracts/{contract_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_service_contract(
    contract_id: str,
    request: Request,
    current_user: User = Depends(require_write_access),
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    contract = (
        await db.execute(
            select(ServiceContract).where(
                cast(ServiceContract.id, String) == contract_id,
                cast(ServiceContract.business_id, String) == str(biz.id),
            )
        )
    ).scalar_one_or_none()
    if not contract:
        raise HTTPException(status_code=404, detail="Contrato B2B não encontrado neste nó.")

    await db.delete(contract)
    await write_audit(
        db,
        AuditAction.DELETE,
        "ServiceContract",
        user_id=current_user.id,
        user_name=current_user.full_name,
        business_id=biz.id,
        entity_id=contract_id,
        detail={"client_name": contract.client_name},
        request=request,
    )
    await db.commit()
    return None


@router.post("/contracts/{contract_id}/generate-invoice", status_code=status.HTTP_201_CREATED)
async def generate_contract_mrr_invoice(
    contract_id: str,
    body: GenerateContractInvoiceRequest,
    request: Request,
    current_user: User = Depends(require_write_access),
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    """
    Integra o contrato MRR diretamente ao motor de faturamento (`/api/v1/billing`) e à régua OrBrick.
    """
    contract = (
        await db.execute(
            select(ServiceContract).where(
                cast(ServiceContract.id, String) == contract_id,
                cast(ServiceContract.business_id, String) == str(biz.id),
            )
        )
    ).scalar_one_or_none()
    if not contract:
        raise HTTPException(status_code=404, detail="Contrato B2B não encontrado neste nó.")
    if int(contract.mrr_cents or 0) <= 0:
        raise HTTPException(status_code=400, detail="O contrato possui MRR igual a R$ 0,00.")

    now_utc = datetime.now(timezone.utc)
    if body.due_date and _parse_iso_date(body.due_date):
        d = _parse_iso_date(body.due_date)
        due_dt = datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=timezone.utc)
    else:
        day = min(max(int(contract.billing_day or 10), 1), 28)
        candidate = datetime(now_utc.year, now_utc.month, day, 23, 59, 59, tzinfo=timezone.utc)
        if candidate < now_utc:
            next_m = 1 if now_utc.month == 12 else now_utc.month + 1
            next_y = now_utc.year + 1 if now_utc.month == 12 else now_utc.year
            candidate = datetime(next_y, next_m, day, 23, 59, 59, tzinfo=timezone.utc)
        due_dt = candidate

    inv_uuid = uuid.uuid4()
    amount_dec = (Decimal(int(contract.mrr_cents)) / Decimal("100")).quantize(Decimal("0.01"))
    pix_code, _ = await _generate_authenticated_pix_code(
        db=db,
        business_id=biz.id,
        invoice_id=inv_uuid,
        amount=amount_dec,
        customer_name=contract.client_name,
    )

    desc = (body.description or "").strip() or f"Mensalidade {contract.service_plan_name} — {contract.client_name}"
    inv = BillingInvoice(
        id=str(inv_uuid),
        business_id=biz.id,
        crm_contact_id=contract.crm_contact_id,
        invoice_type=InvoiceType.OUTROS,
        customer_name=contract.client_name,
        customer_phone=contract.contact_phone,
        customer_email=contract.contact_email,
        customer_doc=contract.client_document,
        amount=amount_dec,
        due_date=due_dt,
        data_competencia=now_utc,
        status=BillingStatus.PENDING,
        payment_method=PaymentMethod.PIX,
        pix_code=pix_code,
        description=desc,
        created_by_id=str(current_user.id),
        created_by_name=current_user.full_name,
    )
    db.add(inv)
    await write_audit(
        db,
        AuditAction.CREATE,
        "BillingInvoice",
        user_id=current_user.id,
        user_name=current_user.full_name,
        business_id=biz.id,
        entity_id=str(inv.id),
        detail={"source": "tech_services_contract", "contract_id": str(contract.id), "amount": str(amount_dec)},
        request=request,
    )
    await db.commit()

    return {
        "invoice_id": str(inv.id),
        "contract_id": str(contract.id),
        "customer_name": inv.customer_name,
        "amount_brl": float(amount_dec),
        "due_date": due_dt.isoformat(),
        "pix_code": pix_code,
        "status": "PENDING",
    }


# ── Projects & Environments CRUD ─────────────────────────────────────────────

@router.get("/projects")
async def list_service_projects(
    contract_id: Optional[str] = Query(None),
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    bid_str = str(biz.id)
    contracts = (
        await db.execute(
            select(ServiceContract).where(cast(ServiceContract.business_id, String) == bid_str)
        )
    ).scalars().all()
    contract_map = {str(c.id): c.client_name for c in contracts}

    stmt = (
        select(ServiceProject)
        .where(cast(ServiceProject.business_id, String) == bid_str)
        .order_by(ServiceProject.created_at.desc())
    )
    if contract_id:
        stmt = stmt.where(cast(ServiceProject.contract_id, String) == contract_id)

    projects = (await db.execute(stmt)).scalars().all()
    today = datetime.now(timezone.utc).date()
    return [_serialize_project(p, contract_map, today) for p in projects]


@router.post("/projects", status_code=status.HTTP_201_CREATED)
async def create_service_project(
    body: ServiceProjectCreate,
    request: Request,
    current_user: User = Depends(require_write_access),
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    _assert_no_plaintext_secrets(body.production_url, body.repo_or_stack, body.technical_notes)
    bid_str = str(biz.id)

    parent_contract = (
        await db.execute(
            select(ServiceContract).where(
                cast(ServiceContract.id, String) == str(body.contract_id),
                cast(ServiceContract.business_id, String) == bid_str,
            )
        )
    ).scalar_one_or_none()
    if not parent_contract:
        raise HTTPException(status_code=404, detail="Contrato B2B vinculado não encontrado neste nó.")

    default_checklist = [
        {"id": "1", "label": "Provisionamento do nó e variáveis de ambiente seguras", "done": False},
        {"id": "2", "label": "Importação assistida da base inicial do cliente", "done": False},
        {"id": "3", "label": "Homologação de domínio, SSL e acessos RBAC", "done": False},
        {"id": "4", "label": "Treinamento da equipe e entrega em produção (Go-Live)", "done": False},
    ]
    checklist_payload = (
        [item.model_dump() for item in body.checklist]
        if body.checklist is not None
        else default_checklist
    )

    proj = ServiceProject(
        id=str(uuid.uuid4()),
        business_id=biz.id,
        contract_id=parent_contract.id,
        project_name=body.project_name.strip(),
        environment_type=(body.environment_type or "PRODUCTION").strip().upper(),
        production_url=(body.production_url or "").strip() or None,
        repo_or_stack=(body.repo_or_stack or "").strip() or None,
        stage=(body.stage or "ONBOARDING").strip().upper(),
        checklist_json=json.dumps(checklist_payload, ensure_ascii=False),
        domain_expires_at=(body.domain_expires_at or "").strip() or None,
        ssl_expires_at=(body.ssl_expires_at or "").strip() or None,
        cert_a1_expires_at=(body.cert_a1_expires_at or "").strip() or None,
        technical_notes=body.technical_notes,
    )
    db.add(proj)
    await write_audit(
        db,
        AuditAction.CREATE,
        "ServiceProject",
        user_id=current_user.id,
        user_name=current_user.full_name,
        business_id=biz.id,
        entity_id=str(proj.id),
        detail={"project_name": proj.project_name, "contract_id": str(parent_contract.id)},
        request=request,
    )
    await db.commit()

    return _serialize_project(proj, {str(parent_contract.id): parent_contract.client_name}, datetime.now(timezone.utc).date())


@router.patch("/projects/{project_id}")
async def update_service_project(
    project_id: str,
    body: ServiceProjectUpdate,
    request: Request,
    current_user: User = Depends(require_write_access),
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    _assert_no_plaintext_secrets(body.production_url, body.repo_or_stack, body.technical_notes)
    bid_str = str(biz.id)

    proj = (
        await db.execute(
            select(ServiceProject).where(
                cast(ServiceProject.id, String) == project_id,
                cast(ServiceProject.business_id, String) == bid_str,
            )
        )
    ).scalar_one_or_none()
    if not proj:
        raise HTTPException(status_code=404, detail="Projeto não encontrado neste nó.")

    patch_data = body.model_dump(exclude_unset=True)
    if "checklist" in patch_data:
        raw_cl = patch_data.pop("checklist") or []
        proj.checklist_json = json.dumps(raw_cl, ensure_ascii=False)

    for field, val in patch_data.items():
        if field in ("environment_type", "stage") and isinstance(val, str):
            val = val.strip().upper()
        setattr(proj, field, val)

    proj.updated_at = datetime.now(timezone.utc)
    await write_audit(
        db,
        AuditAction.UPDATE,
        "ServiceProject",
        user_id=current_user.id,
        user_name=current_user.full_name,
        business_id=biz.id,
        entity_id=str(proj.id),
        detail={"project_name": proj.project_name, "stage": proj.stage},
        request=request,
    )
    await db.commit()

    parent_contract = (
        await db.execute(
            select(ServiceContract).where(cast(ServiceContract.id, String) == str(proj.contract_id))
        )
    ).scalar_one_or_none()
    c_map = {str(proj.contract_id): parent_contract.client_name if parent_contract else "Cliente B2B"}
    return _serialize_project(proj, c_map, datetime.now(timezone.utc).date())


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_service_project(
    project_id: str,
    request: Request,
    current_user: User = Depends(require_write_access),
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    proj = (
        await db.execute(
            select(ServiceProject).where(
                cast(ServiceProject.id, String) == project_id,
                cast(ServiceProject.business_id, String) == str(biz.id),
            )
        )
    ).scalar_one_or_none()
    if not proj:
        raise HTTPException(status_code=404, detail="Projeto não encontrado neste nó.")

    await db.delete(proj)
    await write_audit(
        db,
        AuditAction.DELETE,
        "ServiceProject",
        user_id=current_user.id,
        user_name=current_user.full_name,
        business_id=biz.id,
        entity_id=project_id,
        detail={"project_name": proj.project_name},
        request=request,
    )
    await db.commit()
    return None


# ── Tickets & SLA CRUD ───────────────────────────────────────────────────────

@router.get("/tickets")
async def list_service_tickets(
    status_filter: Optional[str] = Query(None, alias="status"),
    contract_id: Optional[str] = Query(None),
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    bid_str = str(biz.id)
    contracts = (
        await db.execute(
            select(ServiceContract).where(cast(ServiceContract.business_id, String) == bid_str)
        )
    ).scalars().all()
    contract_map = {str(c.id): c.client_name for c in contracts}

    stmt = (
        select(ServiceTicket)
        .where(cast(ServiceTicket.business_id, String) == bid_str)
        .order_by(ServiceTicket.created_at.desc())
    )
    if status_filter:
        stmt = stmt.where(func.upper(ServiceTicket.status) == status_filter.strip().upper())
    if contract_id:
        stmt = stmt.where(cast(ServiceTicket.contract_id, String) == contract_id)

    rows = (await db.execute(stmt)).scalars().all()
    now_utc = datetime.now(timezone.utc)
    return [_serialize_ticket(t, contract_map, now_utc) for t in rows]


@router.post("/tickets", status_code=status.HTTP_201_CREATED)
async def create_service_ticket(
    body: ServiceTicketCreate,
    request: Request,
    current_user: User = Depends(require_write_access),
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    _assert_no_plaintext_secrets(body.description, body.title)
    bid_str = str(biz.id)

    parent_contract = (
        await db.execute(
            select(ServiceContract).where(
                cast(ServiceContract.id, String) == str(body.contract_id),
                cast(ServiceContract.business_id, String) == bid_str,
            )
        )
    ).scalar_one_or_none()
    if not parent_contract:
        raise HTTPException(status_code=404, detail="Contrato B2B vinculado não encontrado neste nó.")

    proj_id: Optional[str] = None
    if body.project_id:
        parent_proj = (
            await db.execute(
                select(ServiceProject).where(
                    cast(ServiceProject.id, String) == str(body.project_id),
                    cast(ServiceProject.business_id, String) == bid_str,
                )
            )
        ).scalar_one_or_none()
        if not parent_proj:
            raise HTTPException(status_code=404, detail="Projeto informado não pertence a este nó.")
        proj_id = str(parent_proj.id)

    count_existing = (
        await db.execute(
            select(func.count(ServiceTicket.id)).where(cast(ServiceTicket.business_id, String) == bid_str)
        )
    ).scalar() or 0

    now_utc = datetime.now(timezone.utc)
    prio = (body.priority or "MEDIUM").strip().upper()
    sla_h = int(body.sla_hours) if body.sla_hours is not None else _SLA_HOURS_BY_PRIORITY.get(prio, 8)
    protocol = f"TECH-{now_utc.year}-{int(count_existing) + 1:04d}"

    ticket = ServiceTicket(
        id=str(uuid.uuid4()),
        business_id=biz.id,
        contract_id=parent_contract.id,
        project_id=proj_id,
        protocol=protocol,
        title=body.title.strip(),
        description=body.description,
        category=(body.category or "SUPORTE").strip().upper(),
        priority=prio,
        status="OPEN",
        sla_hours=sla_h,
        sla_due_at=now_utc + timedelta(hours=sla_h),
        assigned_to_name=(body.assigned_to_name or current_user.full_name or "").strip() or None,
        created_by_id=str(current_user.id),
    )
    db.add(ticket)
    await write_audit(
        db,
        AuditAction.CREATE,
        "ServiceTicket",
        user_id=current_user.id,
        user_name=current_user.full_name,
        business_id=biz.id,
        entity_id=str(ticket.id),
        detail={"protocol": protocol, "priority": prio, "sla_hours": sla_h},
        request=request,
    )
    await db.commit()

    return _serialize_ticket(ticket, {str(parent_contract.id): parent_contract.client_name}, now_utc)


@router.patch("/tickets/{ticket_id}")
async def update_service_ticket(
    ticket_id: str,
    body: ServiceTicketUpdate,
    request: Request,
    current_user: User = Depends(require_write_access),
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    _assert_no_plaintext_secrets(body.description, body.resolution_notes, body.title)
    bid_str = str(biz.id)

    ticket = (
        await db.execute(
            select(ServiceTicket).where(
                cast(ServiceTicket.id, String) == ticket_id,
                cast(ServiceTicket.business_id, String) == bid_str,
            )
        )
    ).scalar_one_or_none()
    if not ticket:
        raise HTTPException(status_code=404, detail="Chamado não encontrado neste nó.")

    now_utc = datetime.now(timezone.utc)
    patch_data = body.model_dump(exclude_unset=True)
    for field, val in patch_data.items():
        if field in ("category", "priority", "status") and isinstance(val, str):
            val = val.strip().upper()
        setattr(ticket, field, val)

    if (ticket.status or "").upper() in ("RESOLVED", "CLOSED") and not ticket.resolved_at:
        ticket.resolved_at = now_utc
    elif (ticket.status or "").upper() in ("OPEN", "IN_PROGRESS", "WAITING_CLIENT"):
        ticket.resolved_at = None

    ticket.updated_at = now_utc
    await write_audit(
        db,
        AuditAction.UPDATE,
        "ServiceTicket",
        user_id=current_user.id,
        user_name=current_user.full_name,
        business_id=biz.id,
        entity_id=str(ticket.id),
        detail={"protocol": ticket.protocol, "status": ticket.status},
        request=request,
    )
    await db.commit()

    parent_contract = (
        await db.execute(
            select(ServiceContract).where(cast(ServiceContract.id, String) == str(ticket.contract_id))
        )
    ).scalar_one_or_none()
    c_map = {str(ticket.contract_id): parent_contract.client_name if parent_contract else "Cliente B2B"}
    return _serialize_ticket(ticket, c_map, now_utc)


@router.delete("/tickets/{ticket_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_service_ticket(
    ticket_id: str,
    request: Request,
    current_user: User = Depends(require_write_access),
    biz: Business = Depends(_require_tech_services_business),
    db: AsyncSession = Depends(get_db),
):
    ticket = (
        await db.execute(
            select(ServiceTicket).where(
                cast(ServiceTicket.id, String) == ticket_id,
                cast(ServiceTicket.business_id, String) == str(biz.id),
            )
        )
    ).scalar_one_or_none()
    if not ticket:
        raise HTTPException(status_code=404, detail="Chamado não encontrado neste nó.")

    await db.delete(ticket)
    await write_audit(
        db,
        AuditAction.DELETE,
        "ServiceTicket",
        user_id=current_user.id,
        user_name=current_user.full_name,
        business_id=biz.id,
        entity_id=ticket_id,
        detail={"protocol": ticket.protocol},
        request=request,
    )
    await db.commit()
    return None
