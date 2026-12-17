"""Webhook Asaas: PAYMENT_REFUNDED não altera status financeiro, audita e alerta OrBrick (deduplicado); fail-closed 401."""
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.security import hash_password
from db.session import Base, get_db
from main import app
from models.models import (
    BillingInvoice, BillingStatus, Business, BusinessCategory, OmnichannelLog, User, UserRole,
)

TOKEN = "whsec_test_refund_token_0123456789abcdef"


@pytest.fixture
async def ctx(monkeypatch):
    monkeypatch.setenv("ASAAS_WEBHOOK_TOKEN", TOKEN)
    engine = create_async_engine("sqlite+aiosqlite:///./test_inho_refund.db", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with SessionLocal() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    uid, bid, iid = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    async with SessionLocal() as s:
        s.add(User(id=uid, email=f"r_{uid[:6]}@orbesystems.com.br", full_name_db="Admin Refund",
                   password_hash=hash_password("SenhaInicial123!"), role=UserRole.ADMIN,
                   is_email_verified=True, subscription_status="active"))
        await s.flush()
        s.add(Business(id=bid, user_id=uid, name="Coop Refund", category=BusinessCategory.COOPERATIVA,
                       plan_tier="INHO_COOPERATIVA_OURO"))
        await s.flush()
        s.add(BillingInvoice(id=iid, business_id=bid, customer_name="Cliente Estorno", amount=Decimal("5.00"),
                             due_date=datetime.now(timezone.utc) + timedelta(days=3),
                             status=BillingStatus.PAID, external_payment_id="pay_refund_1"))
        await s.commit()
    yield SessionLocal, iid
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_refund_alerta_dedup_e_fail_closed(ctx):
    SessionLocal, iid = ctx
    body = {"id": "evt_refund_1", "event": "PAYMENT_REFUNDED",
            "payment": {"id": "pay_refund_1", "externalReference": iid, "value": 5.0}}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r401 = await c.post("/api/v1/webhooks/asaas", json=body)
        assert r401.status_code == 401
        r1 = await c.post("/api/v1/webhooks/asaas", json=body, headers={"asaas-access-token": TOKEN})
        assert r1.status_code == 200, r1.text
        assert r1.json()["status"] == "refund_alerted"
        r2 = await c.post("/api/v1/webhooks/asaas", json=body, headers={"asaas-access-token": TOKEN})
        assert r2.json()["status"] == "idempotent_ok"
    async with SessionLocal() as s:
        inv = (await s.execute(select(BillingInvoice).where(BillingInvoice.id == iid))).scalar_one()
        assert inv.status == BillingStatus.PAID
        logs = (await s.execute(select(OmnichannelLog))).scalars().all()
        assert len([l for l in logs if "ESTORNO ASAAS" in l.message_content]) == 1
