"""
Rotas FastAPI do OrBrick Predict (`/api/v1/predict/...` — Manual 57).
Protegidas por `ensure_plan_feature(biz, "cbm_predictive_enabled")` (HTTP 402),
`scrub_pii_lgpd_strict` e registro em `AuditLog`.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.deps import get_current_user, require_write_access
from core.entitlements import ensure_plan_feature
from db.session import get_db
from models.models import AuditAction, Business, PredictForecast, PredictRun, User
from routers.billing import _get_user_business
from services.audit import write_audit
from services.orbrick_predict import compute_business_predictions

router = APIRouter(prefix="/api/v1/predict", tags=["OrBrick Predict (CPU-Only)"])


async def _require_predict_biz(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Business:
    biz = await _get_user_business(db, user)
    role_norm = (user.role.value if hasattr(user.role, "value") else str(user.role or "")).strip().lower()
    if role_norm not in ("super_admin", "superadmin"):
        ensure_plan_feature(biz, "cbm_predictive_enabled")
    return biz


@router.get("/overview")
async def get_predict_overview(
    biz: Business = Depends(_require_predict_biz),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    rows = (
        await db.execute(
            select(PredictForecast)
            .where(PredictForecast.business_id == str(biz.id))
            .order_by(PredictForecast.horizon_days.asc())
        )
    ).scalars().all()
    if not rows:
        return await compute_business_predictions(db, str(biz.id))

    horizons: List[Dict[str, Any]] = []
    for fc in rows:
        try:
            reasons = json.loads(fc.top_reasons_json or "[]")
        except Exception:
            reasons = []
        horizons.append({
            "horizon_days": fc.horizon_days,
            "traffic_light": fc.traffic_light,
            "expected_inflow_brl": round(int(fc.expected_inflow_cents or 0) / 100.0, 2),
            "risk_adjusted_inflow_brl": round(int(fc.risk_adjusted_inflow_cents or 0) / 100.0, 2),
            "expected_outflow_brl": round(int(fc.expected_outflow_cents or 0) / 100.0, 2),
            "net_projected_brl": round(int(fc.net_projected_cents or 0) / 100.0, 2),
            "at_risk_entities_count": int(fc.at_risk_entities_count or 0),
            "top_reasons": reasons,
        })
    return {
        "engine": "OrBrick Predict (CPU-Only Deterministic v1)",
        "business_id": str(biz.id),
        "overall_traffic_light": horizons[0]["traffic_light"],
        "at_risk_entities_count": horizons[0]["at_risk_entities_count"],
        "top_reasons": horizons[0]["top_reasons"],
        "horizons": horizons,
    }


@router.post("/recompute")
async def recompute_predict_now(
    request: Request,
    user: User = Depends(require_write_access),
    biz: Business = Depends(_require_predict_biz),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    res = await compute_business_predictions(db, str(biz.id))
    await write_audit(
        db, AuditAction.CREATE, "orbrick_predict_run",
        user_id=user.id, user_name=user.full_name, business_id=biz.id, entity_id=str(biz.id),
        detail={"traffic_light": res["overall_traffic_light"], "at_risk": res["at_risk_entities_count"]},
        request=request,
    )
    await db.commit()
    return res


@router.get("/runs")
async def list_predict_runs(
    biz: Business = Depends(_require_predict_biz),
    db: AsyncSession = Depends(get_db),
) -> List[Dict[str, Any]]:
    runs = (
        await db.execute(
            select(PredictRun)
            .where(PredictRun.business_id == str(biz.id))
            .order_by(PredictRun.started_at.desc())
            .limit(10)
        )
    ).scalars().all()
    return [
        {
            "id": str(r.id),
            "status": r.status,
            "entities_scored": r.entities_scored,
            "events_recorded": r.events_recorded,
            "duration_ms": r.duration_ms,
            "started_at": r.started_at.isoformat() if r.started_at else None,
        }
        for r in runs
    ]
