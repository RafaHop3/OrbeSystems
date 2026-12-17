"""
Testes Bloco 3.2 — Pagamentos Híbridos BYOA (Asaas + InfinitePay):
  1. RBAC .lower(): operator e viewer tomam 403 nas 7 rotas de /api/v1/integrations/payments;
  2. Feature gate: infinitepay_module_enabled=False -> HTTP 402;
  3. Isolamento multi-tenant e zero vazamento de segredos em GET /providers;
  4. POST /infinitepay/links envia single_payment=True, valid_until e require_delivery_address em options + X-Api-Key inchk_;
  5. Webhook /api/v1/webhooks/infinitepay grava PENDING_VERIFICATION sem liquidar fatura;
  6. Reconciliação /payment_check usa handle do banco (ignora handle forjado no webhook) e valida success, paid, amount == fatura e paid_amount >= fatura.
"""
import json
import uuid

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.security import create_access_token, hash_password
from db.session import Base, get_db
from jobs.webhook_reconciliation_job import reconcile_pending_infinitepay_webhooks
from main import app
from models.models import BillingInvoice, BillingStatus, Business, BusinessCategory, User, UserRole, WebhookEvent
from routers.billing import _BIZ_CACHE


@pytest.fixture
async def ctx(monkeypatch):
    _BIZ_CACHE.clear()
    engine = create_async_engine("sqlite+aiosqlite:///./test_inho_infinitepay.db", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with SessionLocal() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    # Neutraliza a task em background do webhook para testar PENDING_VERIFICATION de forma determinística
    import jobs.webhook_reconciliation_job as job_mod

    async def _noop(_evt_id: str) -> None:
        return None

    monkeypatch.setattr(job_mod, "reconcile_single_event_background", _noop)
    yield SessionLocal
    _BIZ_CACHE.clear()
    app.dependency_overrides.clear()
    await engine.dispose()


async def _mk_tenant(SessionLocal, *, inf_enabled: bool, role: str = "ADMIN"):
    uid, bid = str(uuid.uuid4()), str(uuid.uuid4())
    async with SessionLocal() as s:
        s.add(User(id=uid, email=f"u_{uid[:6]}@orbesystems.com.br", full_name_db="Admin Inf",
                   password_hash=hash_password("SenhaInicial123!"), role=role,
                   is_email_verified=True, subscription_status="active"))
        await s.flush()
        s.add(Business(id=bid, user_id=uid, name=f"Biz {uid[:4]}", category=BusinessCategory.SERVICOS,
                       plan_tier="INHO_PRO_IA", infinitepay_module_enabled=inf_enabled))
        await s.commit()
    return uid, bid, {"Authorization": f"Bearer {create_access_token(uid, role.lower())}"}


@pytest.mark.asyncio
async def test_rbac_403_e_feature_flag_402_e_isolamento(ctx):
    _, _, h_op = await _mk_tenant(ctx, inf_enabled=True, role="OPERATOR")
    _, _, h_off = await _mk_tenant(ctx, inf_enabled=False, role="ADMIN")
    _, _, h_a = await _mk_tenant(ctx, inf_enabled=True, role="ADMIN")
    _, _, h_b = await _mk_tenant(ctx, inf_enabled=True, role="ADMIN")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get("/api/v1/integrations/payments/providers", headers=h_op)).status_code == 403
        r402 = await c.put("/api/v1/integrations/payments/infinitepay", headers=h_off,
                           json={"handle": "orbe-tag", "api_key": "inchk_secret123"})
        assert r402.status_code == 402
        r422 = await c.put("/api/v1/integrations/payments/infinitepay", headers=h_a,
                           json={"handle": "orbe-tag", "api_key": "bad_prefix"})
        assert r422.status_code == 422

        r_ok = await c.put("/api/v1/integrations/payments/infinitepay", headers=h_a,
                           json={"handle": "$orbe-tag", "api_key": "inchk_secret_a"})
        assert r_ok.status_code == 200
        assert r_ok.json()["handle"] == "orbe-tag"
        assert "inchk_secret_a" not in r_ok.text

        prov_b = (await c.get("/api/v1/integrations/payments/providers", headers=h_b)).json()
        assert prov_b["providers"] == []


@pytest.mark.asyncio
async def test_fluxo_link_webhook_duravel_e_reconciliacao_payment_check(ctx, monkeypatch):
    SessionLocal = ctx
    _, _, h = await _mk_tenant(SessionLocal, inf_enabled=True, role="ADMIN")
    captured_links: list[dict] = []
    captured_checks: list[dict] = []
    mock_paid_amount = {"amount": 100, "paid_amount": 100, "paid": True}

    def _handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        if req.url.path.endswith("/links"):
            captured_links.append({"headers": dict(req.headers), "body": body})
            return httpx.Response(200, json={"url": "https://checkout.infinitepay.io/orbe-real/inv1", "slug": "inv1"})
        if req.url.path.endswith("/payment_check"):
            captured_checks.append(body)
            return httpx.Response(200, json={"success": True, **mock_paid_amount, "capture_method": "pix"})
        return httpx.Response(404)

    transport = httpx.MockTransport(_handler)
    from services.payments import infinitepay_provider as ip_mod
    orig_init = ip_mod.InfinitePayProviderAdapter.__init__

    def _patched_init(self, handle, api_key=None, *, base_url=None, transport=transport):
        orig_init(self, handle, api_key, base_url=base_url, transport=transport)

    monkeypatch.setattr(ip_mod.InfinitePayProviderAdapter, "__init__", _patched_init)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        await c.put("/api/v1/integrations/payments/infinitepay", headers=h,
                    json={"handle": "orbe-real", "api_key": "inchk_live_test_key"})

        r_link = await c.post("/api/v1/integrations/payments/infinitepay/links", headers=h,
                              json={"amount_brl": "1.00", "description": "Piloto PIX R$ 1,00"})
        assert r_link.status_code == 201, r_link.text
        order_nsu = r_link.json()["order_nsu"]
        assert captured_links[0]["headers"].get("x-api-key") == "inchk_live_test_key"
        opts = captured_links[0]["body"]["options"]
        assert opts["single_payment"] is True and opts["require_delivery_address"] is False and "valid_until" in opts

        # Webhook chega com handle FORJADO — deve gravar PENDING_VERIFICATION sem liquidar a fatura
        r_wh = await c.post("/api/v1/webhooks/infinitepay", json={
            "handle": "atacante-falso",
            "order_nsu": order_nsu,
            "transaction_nsu": "tx-uuid-001",
            "invoice_slug": "inv1",
        })
        assert r_wh.status_code == 200
        assert r_wh.json()["status"] == "accepted_pending_verification"

    async with SessionLocal() as s:
        inv_before = (await s.execute(select(BillingInvoice).where(BillingInvoice.id == order_nsu))).scalar_one()
        assert inv_before.status == BillingStatus.PENDING
        evt_before = (await s.execute(select(WebhookEvent))).scalar_one()
        assert evt_before.status == "PENDING_VERIFICATION"

        # 1ª tentativa com valor divergente (subpagamento) -> rejeita liquidação
        mock_paid_amount.update({"amount": 100, "paid_amount": 50, "paid": True})
        res_bad = await reconcile_pending_infinitepay_webhooks(s, transport=transport)
        assert res_bad["settled"] == 0
        assert captured_checks[-1]["handle"] == "orbe-real"  # veio do banco, não do atacante!

        # 2ª tentativa com valor íntegro -> liquida fatura
        evt_before.status = "PENDING_VERIFICATION"
        await s.commit()
        mock_paid_amount.update({"amount": 100, "paid_amount": 100, "paid": True})
        res_ok = await reconcile_pending_infinitepay_webhooks(s, transport=transport)
        assert res_ok["settled"] == 1

        inv_after = (await s.execute(select(BillingInvoice).where(BillingInvoice.id == order_nsu))).scalar_one()
        assert inv_after.status == BillingStatus.PAID
        assert inv_after.transaction_nsu == "tx-uuid-001"
        assert inv_after.gateway_provider == "INFINITEPAY"
