import os
import uuid
import pytest
from httpx import AsyncClient, ASGITransport
from main import app


@pytest.mark.asyncio
async def test_01_public_checkout_creation():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {
            "plan_tier": "INHO_PRO_IA",
            "billing_cycle": "MONTHLY",
            "business_name": "Supermercado Modelo Teste",
            "email": "contato@mercadomodelo.com.br",
            "phone": "11988887777",
        }
        res = await client.post("/api/v1/billing/public-checkout", json=payload)
        assert res.status_code == 200, res.text
        data = res.json()
        assert "checkout_url" in data
        assert "session_id" in data
        assert data["plan_tier"] == "INHO_PRO_IA"
        assert data["billing_cycle"] == "MONTHLY"


@pytest.mark.asyncio
async def test_02_session_info_retrieval():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/api/v1/billing/session-info?session_id=cs_test_mock_123")
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["session_id"] == "cs_test_mock_123"
        assert "email" in data
        assert "business_name" in data


@pytest.mark.asyncio
async def test_03_welcome_setup_subscriber_and_anti_takeover():
    unique_tag = uuid.uuid4().hex[:8]
    test_email = f"novo.assinante.{unique_tag}@mercadomodelo.com.br"
    session_id = f"cs_test_mock_{unique_tag}"

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {
            "session_id": session_id,
            "password": "SenhaSegura123!",
            "email": test_email,
            "business_name": "Supermercado Modelo Teste",
            "phone": "11988887777",
        }
        res = await client.post("/api/v1/auth/welcome-setup", json=payload)
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["status"] == "success"
        assert "access_token" in data
        assert data["redirect_url"] == "/dashboard"
        assert data["email"] == test_email

        # Replay of the same session_id MUST fail (409)
        replay = await client.post("/api/v1/auth/welcome-setup", json=payload)
        assert replay.status_code == 409

        # Overwriting password of an EXISTING account with another session_id MUST fail (409)
        takeover_attempt = await client.post("/api/v1/auth/welcome-setup", json={
            "session_id": f"cs_test_mock_other_{unique_tag}",
            "password": "NovaSenhaInvasor999!",
            "email": test_email,
            "business_name": "Invasor",
            "phone": "51900000000",
        })
        assert takeover_attempt.status_code == 409

        # cs_test_mock in production MUST fail (403)
        os.environ["FORCE_PRODUCTION_WELCOME_GUARD"] = "true"
        try:
            prod_mock = await client.post("/api/v1/auth/welcome-setup", json={
                "session_id": f"cs_test_mock_prod_{unique_tag}",
                "password": "SenhaSegura123!",
                "email": f"outro.{unique_tag}@mercadomodelo.com.br",
                "business_name": "Teste Prod",
                "phone": "51900000000",
            })
            assert prod_mock.status_code == 403
        finally:
            os.environ.pop("FORCE_PRODUCTION_WELCOME_GUARD", None)

        # GET /api/v1/billing/fix_schema MUST NOT execute public DDL anymore
        fix_res = await client.get("/api/v1/billing/fix_schema")
        assert fix_res.status_code in (401, 404, 422)
