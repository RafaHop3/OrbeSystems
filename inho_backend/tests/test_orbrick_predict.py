"""
Testes Bloco 3.3 — OrBrick Predict (Fases 0 e 1, CPU-Only):
  1. HTTP 402 quando cbm_predictive_enabled=False;
  2. Computa projeções 30/60/90d, semáforo e top 3 motivos cruzando faturas vencidas, cooperados e contratos B2B;
  3. Grava PredictEvent com reason_code, PredictRun, AuditLog em POST /recompute e scrub_pii_lgpd_strict (zero CPF em top_reasons);
  4. Batch runner.py processa apenas tenants com cbm_predictive_enabled=True (1 business_id por vez).
"""
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.security import create_access_token, hash_password
from db.session import Base, get_db
from main import app
from models.models import (
    AuditLog,
    BillingInvoice,
    BillingStatus,
    Business,
    BusinessCategory,
    Cooperado,
    CooperadoStatus,
    PredictEvent,
    PredictRun,
    ServiceContract,
    User,
)
from routers.billing import _BIZ_CACHE


@pytest.fixture
async def ctx(monkeypatch):
    _BIZ_CACHE.clear()
    engine = create_async_engine("sqlite+aiosqlite:///./test_inho_predict.db", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with SessionLocal() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    import jobs.runner as runner_mod
    monkeypatch.setattr(runner_mod, "AsyncSessionLocal", SessionLocal)
    yield SessionLocal
    _BIZ_CACHE.clear()
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_predict_feature_gate_402_overview_recompute_audit_e_runner(ctx):
    SessionLocal = ctx
    uid_off, bid_off = str(uuid.uuid4()), str(uuid.uuid4())
    uid_on, bid_on = str(uuid.uuid4()), str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    async with SessionLocal() as s:
        s.add_all([
            User(id=uid_off, email=f"off_{uid_off[:5]}@orbesystems.com.br", full_name_db="Off",
                 password_hash=hash_password("SenhaInicial123!"), role="ADMIN", is_email_verified=True, subscription_status="active"),
            User(id=uid_on, email=f"on_{uid_on[:5]}@orbesystems.com.br", full_name_db="On",
                 password_hash=hash_password("SenhaInicial123!"), role="ADMIN", is_email_verified=True, subscription_status="active"),
        ])
        await s.flush()
        s.add_all([
            Business(id=bid_off, user_id=uid_off, name="Sem Predict", category=BusinessCategory.SERVICOS,
                     plan_tier="INHO_ESSENCIAL", cbm_predictive_enabled=False, entitlements_customized=True),
            Business(id=bid_on, user_id=uid_on, name="Coop + Tech Piloto", category=BusinessCategory.COOPERATIVA,
                     plan_tier="INHO_PILOTO_CUSTOM", cbm_predictive_enabled=True, entitlements_customized=True),
        ])
        await s.flush()
        s.add(Cooperado(id=str(uuid.uuid4()), business_id=bid_on, name="Sócio Regularização",
                        document="111.222.333-44", status=CooperadoStatus.EM_REGULARIZACAO))
        s.add(ServiceContract(id=str(uuid.uuid4()), business_id=bid_on, client_name="COOHRREIOS BR",
                              service_plan_name="INHO Piloto", mrr_cents=25000, status="ACTIVE"))
        s.add(BillingInvoice(id=str(uuid.uuid4()), business_id=bid_on, customer_name="Atrasado",
                             customer_doc="111.222.333-44", amount=Decimal("300.00"),
                             due_date=now - timedelta(days=5), status=BillingStatus.OVERDUE))
        await s.commit()

    h_off = {"Authorization": f"Bearer {create_access_token(uid_off, 'admin')}"}
    h_on = {"Authorization": f"Bearer {create_access_token(uid_on, 'admin')}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get("/api/v1/predict/overview", headers=h_off)).status_code == 402

        r_ov = await c.get("/api/v1/predict/overview", headers=h_on)
        assert r_ov.status_code == 200, r_ov.text
        body = r_ov.json()
        assert len(body["horizons"]) == 3
        assert [h["horizon_days"] for h in body["horizons"]] == [30, 60, 90]
        assert body["at_risk_entities_count"] >= 2
        assert "111.222.333-44" not in r_ov.text  # zero PII nos motivos

        r_rec = await c.post("/api/v1/predict/recompute", headers=h_on)
        assert r_rec.status_code == 200

    from jobs.runner import run_orbrick_predict_batch
    batch_res = await run_orbrick_predict_batch()
    assert batch_res["processed"] == 1

    async with SessionLocal() as s:
        evts = (await s.execute(select(PredictEvent).where(PredictEvent.business_id == bid_on))).scalars().all()
        assert any(e.reason_code == "ATRASO_FATURA_VENCIDA" for e in evts)
        runs = (await s.execute(select(PredictRun).where(PredictRun.business_id == bid_on))).scalars().all()
        assert len(runs) >= 2
        audits = (await s.execute(select(AuditLog).where(AuditLog.entity == "orbrick_predict_run"))).scalars().all()
        assert len(audits) == 1
