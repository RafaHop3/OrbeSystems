"""
OrBrick Predict — Motor Preditivo Determinístico 100% Python CPU-Only (Manual 57).
Restrição anti-OOM obrigatória: zero PyTorch, zero embeddings/rerank locais pesados, zero Ollama local.
Cobre Retenção/Inadimplência de Cooperados & Contratos B2B + Projeção de Caixa 30/60/90d + Top 3 motivos.
Todo texto explicativo passa por `scrub_pii_lgpd_strict`.
"""
from __future__ import annotations

import json
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.models import (
    AccountPayable,
    BillingInvoice,
    BillingStatus,
    Cooperado,
    CooperadoStatus,
    PayableStatus,
    PredictEvent,
    PredictForecast,
    PredictRun,
    PredictTenantConfig,
    ServiceContract,
)
from services.ai_agent import scrub_pii_lgpd_strict

REASON_LABELS_PT: Dict[str, str] = {
    "ATRASO_FATURA_VENCIDA": "Faturas em atraso impactando recebimento",
    "COOPERADO_INATIVO_OU_EM_REGULARIZACAO": "Cooperados sem movimentação recente ou em regularização",
    "CONTRATO_B2B_EM_ATRASO": "Contratos recorrentes B2B com mensalidade pendente",
    "CONCENTRACAO_SAIDAS_CURTO_PRAZO": "Contas a pagar concentradas nos próximos 30 dias",
    "OPERACAO_ESTAVEL": "Carteira adimplente e fluxo previsível",
}


def _utc(dt: Optional[datetime]) -> datetime:
    if not dt:
        return datetime.now(timezone.utc)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


async def get_or_create_predict_config(db: AsyncSession, business_id: str) -> PredictTenantConfig:
    cfg = (
        await db.execute(select(PredictTenantConfig).where(PredictTenantConfig.business_id == str(business_id)))
    ).scalar_one_or_none()
    if cfg is None:
        cfg = PredictTenantConfig(business_id=str(business_id))
        db.add(cfg)
        await db.flush()
    return cfg


async def record_predict_event(
    db: AsyncSession,
    *,
    business_id: str,
    entity_type: str,
    entity_id: str,
    event_kind: str,
    reason_code: str,
    weight: float = 1.0,
    detail: Optional[Dict[str, Any]] = None,
) -> PredictEvent:
    safe_detail = None
    if detail:
        raw_str = json.dumps(detail, ensure_ascii=False)
        safe_detail = scrub_pii_lgpd_strict(raw_str, mask_financial_values=False)["cleaned_text"]
    evt = PredictEvent(
        business_id=str(business_id),
        entity_type=entity_type,
        entity_id=str(entity_id),
        event_kind=event_kind,
        reason_code=reason_code,
        weight=weight,
        detail_json=safe_detail,
    )
    db.add(evt)
    return evt


async def compute_business_predictions(db: AsyncSession, business_id: str) -> Dict[str, Any]:
    """Calcula projeções 30/60/90d, semáforo e top 3 motivos para 1 único `business_id` (CPU-only)."""
    t0 = time.perf_counter()
    bid = str(business_id)
    now = datetime.now(timezone.utc)
    cfg = await get_or_create_predict_config(db, bid)

    invoices = (await db.execute(select(BillingInvoice).where(BillingInvoice.business_id == bid))).scalars().all()
    payables = (await db.execute(select(AccountPayable).where(AccountPayable.business_id == bid))).scalars().all()
    coops = (await db.execute(select(Cooperado).where(Cooperado.business_id == bid))).scalars().all()
    contracts = (await db.execute(select(ServiceContract).where(ServiceContract.business_id == bid))).scalars().all()

    reasons: Counter[str] = Counter()
    events_recorded = 0
    at_risk_ids: set[str] = set()

    overdue_cents = 0
    total_open_cents = 0
    for inv in invoices:
        st = inv.status.value if hasattr(inv.status, "value") else str(inv.status or "")
        if st in (BillingStatus.PAID.value, BillingStatus.CANCELLED.value):
            continue
        cents = int(round(float(inv.amount or 0) * 100))
        total_open_cents += cents
        due = _utc(inv.due_date)
        if st == BillingStatus.OVERDUE.value or due < now:
            overdue_cents += cents
            reasons["ATRASO_FATURA_VENCIDA"] += 2
            at_risk_ids.add(f"inv:{inv.id}")
            await record_predict_event(
                db, business_id=bid, entity_type="INVOICE", entity_id=str(inv.id),
                event_kind="OVERDUE", reason_code="ATRASO_FATURA_VENCIDA", weight=2.0,
            )
            events_recorded += 1

    warn_cutoff = now - timedelta(days=int(cfg.inactivity_warn_days or 45))
    for cp in coops:
        st = cp.status.value if hasattr(cp.status, "value") else str(cp.status or "")
        if st == CooperadoStatus.DESLIGADO.value:
            continue
        upd = _utc(getattr(cp, "updated_at", None) or getattr(cp, "created_at", None))
        if st in ("INADIMPLENTE", "EM_REGULARIZACAO", "SUSPENSO") or upd < warn_cutoff:
            reasons["COOPERADO_INATIVO_OU_EM_REGULARIZACAO"] += 1
            at_risk_ids.add(f"coop:{cp.id}")
            await record_predict_event(
                db, business_id=bid, entity_type="COOPERADO", entity_id=str(cp.id),
                event_kind="CHURN_SIGNAL", reason_code="COOPERADO_INATIVO_OU_EM_REGULARIZACAO", weight=1.5,
            )
            events_recorded += 1

    active_mrr_cents = 0
    for sc in contracts:
        sc_st = (sc.status or "ACTIVE").upper()
        if sc_st == "ACTIVE":
            active_mrr_cents += int(sc.mrr_cents or 0)
        elif sc_st == "PAST_DUE":
            active_mrr_cents += int(sc.mrr_cents or 0)
            reasons["CONTRATO_B2B_EM_ATRASO"] += 2
            at_risk_ids.add(f"contract:{sc.id}")
            await record_predict_event(
                db, business_id=bid, entity_type="CONTRACT", entity_id=str(sc.id),
                event_kind="OVERDUE", reason_code="CONTRATO_B2B_EM_ATRASO", weight=2.0,
            )
            events_recorded += 1

    default_rate = min(0.65, (overdue_cents / total_open_cents) if total_open_cents > 0 else 0.0)

    horizons_out: List[Dict[str, Any]] = []
    for h_days in (30, 60, 90):
        horizon_end = now + timedelta(days=h_days)
        months_factor = h_days // 30
        inv_inflow = sum(
            int(round(float(i.amount or 0) * 100))
            for i in invoices
            if (i.status.value if hasattr(i.status, "value") else str(i.status)) == BillingStatus.PENDING.value
            and now <= _utc(i.due_date) <= horizon_end
        )
        expected_inflow = inv_inflow + (active_mrr_cents * months_factor)
        risk_adj_inflow = int(round(expected_inflow * (1.0 - default_rate * 0.5)))

        expected_outflow = sum(
            int(round(float(p.amount or 0) * 100))
            for p in payables
            if (p.status.value if hasattr(p.status, "value") else str(p.status)) not in (PayableStatus.PAID.value, PayableStatus.CANCELLED.value)
            and _utc(p.due_date) <= horizon_end
        )
        if h_days == 30 and expected_outflow > risk_adj_inflow and expected_outflow > 0:
            reasons["CONCENTRACAO_SAIDAS_CURTO_PRAZO"] += 2

        net_proj = risk_adj_inflow - expected_outflow
        if net_proj < 0 or default_rate >= 0.35:
            light = "RED"
        elif default_rate >= 0.15 or len(at_risk_ids) >= 3:
            light = "AMBER"
        else:
            light = "GREEN"

        top3_codes = [rc for rc, _ in reasons.most_common(3)] or ["OPERACAO_ESTAVEL"]
        top3 = []
        for code in top3_codes:
            clean_lbl = scrub_pii_lgpd_strict(REASON_LABELS_PT.get(code, code), mask_financial_values=True)["cleaned_text"]
            top3.append({"reason_code": code, "label": clean_lbl, "occurrences": int(reasons.get(code, 0))})

        fc = (
            await db.execute(
                select(PredictForecast).where(
                    PredictForecast.business_id == bid, PredictForecast.horizon_days == h_days
                )
            )
        ).scalar_one_or_none()
        if fc is None:
            fc = PredictForecast(business_id=bid, horizon_days=h_days)
            db.add(fc)
        fc.traffic_light = light
        fc.expected_inflow_cents = expected_inflow
        fc.risk_adjusted_inflow_cents = risk_adj_inflow
        fc.expected_outflow_cents = expected_outflow
        fc.net_projected_cents = net_proj
        fc.at_risk_entities_count = len(at_risk_ids)
        fc.top_reasons_json = json.dumps(top3, ensure_ascii=False)
        fc.computed_at = now

        horizons_out.append({
            "horizon_days": h_days,
            "traffic_light": light,
            "expected_inflow_brl": round(expected_inflow / 100.0, 2),
            "risk_adjusted_inflow_brl": round(risk_adj_inflow / 100.0, 2),
            "expected_outflow_brl": round(expected_outflow / 100.0, 2),
            "net_projected_brl": round(net_proj / 100.0, 2),
            "at_risk_entities_count": len(at_risk_ids),
            "top_reasons": top3,
        })

    dur_ms = max(1, int((time.perf_counter() - t0) * 1000))
    entities_total = len(invoices) + len(coops) + len(contracts)
    run = PredictRun(
        business_id=bid,
        status="COMPLETED",
        entities_scored=entities_total,
        events_recorded=events_recorded,
        duration_ms=dur_ms,
        summary_json=json.dumps({"at_risk": len(at_risk_ids), "default_rate": round(default_rate, 4)}),
        finished_at=datetime.now(timezone.utc),
    )
    db.add(run)
    await db.commit()
    return {
        "engine": "OrBrick Predict (CPU-Only Deterministic v1)",
        "business_id": bid,
        "overall_traffic_light": horizons_out[0]["traffic_light"],
        "at_risk_entities_count": len(at_risk_ids),
        "top_reasons": horizons_out[0]["top_reasons"],
        "horizons": horizons_out,
        "duration_ms": dur_ms,
    }
