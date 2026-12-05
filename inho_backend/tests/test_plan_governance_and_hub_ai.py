"""
Tests for Manual 49 — Governança de Planos, Feature Gates (HTTP 402),
Correção de Login (401 vs 403 PAYMENT_REQUIRED), Perfil INHO_PILOTO_CUSTOM (COOHRREIOS BR)
e IA Central Orquestradora Hub-and-Spoke (Scrubber LGPD + Cache Semântico Multi-Tenant).
"""
import os
import sys
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_plan_governance.db"

from main import app, limiter  # noqa: E402
from db.session import Base, get_db  # noqa: E402
from core.security import create_access_token, hash_password  # noqa: E402
from models.models import Business, BusinessCategory, User, UserRole  # noqa: E402
from services.ai_agent import (  # noqa: E402
    build_hub_spoke_json_envelope,
    get_tenant_semantic_cache,
    scrub_pii_lgpd_strict,
    set_tenant_semantic_cache,
)

limiter.enabled = False


@pytest_asyncio.fixture
async def db_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with SessionLocal() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    async with SessionLocal() as session:
        yield session
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_login_distinguishes_typo_401_from_suspended_403(db_session: AsyncSession):
    active_uid = str(uuid.uuid4())
    susp_uid = str(uuid.uuid4())
    db_session.add_all([
        User(
            id=active_uid,
            email="coohrreiosbr@orbesystems.com.br",
            full_name_db="COOHRREIOS BR",
            password_hash=hash_password("admin123"),
            role=UserRole.ADMIN,
            is_email_verified=True,
            subscription_status="active",
        ),
        User(
            id=susp_uid,
            email="pausado@orbesystems.com.br",
            full_name_db="Empresa Pausada",
            password_hash=hash_password("admin123"),
            role=UserRole.ADMIN,
            is_email_verified=True,
            subscription_status="suspended",
        ),
    ])
    await db_session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Erro de digitação em conta inexistente -> DEVE retornar 401 (jamais 403 PAYMENT_REQUIRED!)
        r_typo = await client.post(
            "/api/v1/auth/login",
            json={"email": "empresa.inexistente@orbesystems.com.br", "password": "admin123"},
        )
        assert r_typo.status_code == 401
        assert "PAYMENT_REQUIRED" not in r_typo.text

        # 1b. Alias protegido coohrreiorbr / coorreiosbr -> DEVE autenticar normalmente (200 OK)
        r_alias = await client.post(
            "/api/v1/auth/login",
            json={"email": "coohrreiorbr", "password": "admin123"},
        )
        assert r_alias.status_code == 200

        # 2. Conta genuinamente suspensa -> DEVE retornar 403 PAYMENT_REQUIRED
        r_susp = await client.post(
            "/api/v1/auth/login",
            json={"email": "pausado@orbesystems.com.br", "password": "admin123"},
        )
        assert r_susp.status_code == 403
        assert "PAYMENT_REQUIRED" in r_susp.text

        # 3. E-mail exato e ativo -> 200 OK
        r_ok = await client.post(
            "/api/v1/auth/login",
            json={"email": "coohrreiosbr@orbesystems.com.br", "password": "admin123"},
        )
        assert r_ok.status_code == 200


@pytest.mark.asyncio
async def test_essencial_feature_gates_402_and_piloto_custom_toggles(db_session: AsyncSession):
    # Nó 1: INHO_ESSENCIAL PME Serviços
    uid_ess = str(uuid.uuid4())
    biz_ess_id = str(uuid.uuid4())
    db_session.add(
        User(
            id=uid_ess,
            email="pme.essencial@empresa.com.br",
            full_name_db="PME Essencial",
            password_hash=hash_password("Senha123!"),
            role=UserRole.ADMIN,
            is_email_verified=True,
            subscription_status="active",
        )
    )
    await db_session.flush()
    biz_ess = Business(
        id=biz_ess_id,
        user_id=uid_ess,
        name="Consultoria Essencial Ltda",
        category=BusinessCategory.SERVICOS,
        plan_tier="INHO_ESSENCIAL",
        vertical_type="SERVICOS_B2B",
    )
    db_session.add(biz_ess)

    # Nó 2: INHO_PILOTO_CUSTOM (perfil COOHRREIOS BR: Coop + RAG c/ teto 2 chunks + Smart POS desligado)
    uid_piloto = str(uuid.uuid4())
    biz_piloto_id = str(uuid.uuid4())
    db_session.add(
        User(
            id=uid_piloto,
            email="piloto.coop@orbesystems.com.br",
            full_name_db="COOHRREIOS BR",
            password_hash=hash_password("Senha123!"),
            role=UserRole.ADMIN,
            is_email_verified=True,
            subscription_status="active",
        )
    )
    await db_session.flush()
    biz_piloto = Business(
        id=biz_piloto_id,
        user_id=uid_piloto,
        name="COOHRREIOS BR",
        category=BusinessCategory.COOPERATIVA,
        plan_tier="INHO_PILOTO_CUSTOM",
        vertical_type="COOPERATIVISMO",
        cooperativa_module_enabled=True,
        ai_rag_enabled=True,
        ai_rag_max_chunks=2,
        cbm_predictive_enabled=False,
        turismo_module_enabled=False,
        pdv_terminal_enabled=False,
        entitlements_customized=True,
    )
    db_session.add(biz_piloto)
    await db_session.commit()

    h_ess = {"Authorization": f"Bearer {create_access_token(uid_ess, 'admin')}"}
    h_piloto = {"Authorization": f"Bearer {create_access_token(uid_piloto, 'admin')}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # A. INHO_ESSENCIAL bloqueado com HTTP 402 em módulos pagos
        r_rag = await client.post(
            "/api/v1/crm/cbm/ai-knowledge",
            headers=h_ess,
            json={"title": "Norma 1", "content": "Texto de teste RAG"},
        )
        assert r_rag.status_code == 402
        assert "PLAN_UPGRADE_REQUIRED" in r_rag.text

        r_cbm = await client.post(
            "/api/v1/crm/cbm/campaigns",
            headers=h_ess,
            json={"name": "Retenção", "trigger_type": "HIGH_CHURN", "channels": ["WHATSAPP"]},
        )
        assert r_cbm.status_code == 402

        r_coop = await client.get("/api/v1/crm/cooperados/", headers=h_ess)
        assert r_coop.status_code == 402

        r_tur = await client.get("/api/v1/turismo/quotes", headers=h_ess)
        assert r_tur.status_code == 402

        # B. INHO_PILOTO_CUSTOM acessa Cooperativismo (200) e RAG até o teto, mas bloqueia Smart POS (402)
        r_piloto_coop = await client.get("/api/v1/crm/cooperados/", headers=h_piloto)
        assert r_piloto_coop.status_code == 200

        r_pos_blocked = await client.post("/api/v1/terminal/connection_token", headers=h_piloto)
        assert r_pos_blocked.status_code == 402
        assert "PLAN_UPGRADE_REQUIRED" in r_pos_blocked.text

        # Teto de chunks RAG (2 chunks permitidos, 3º bloqueado com 402 QUOTA_EXCEEDED)
        c1 = await client.post("/api/v1/crm/cbm/ai-knowledge", headers=h_piloto, json={"title": "Art 1", "content": "Regra 1"})
        c2 = await client.post("/api/v1/crm/cbm/ai-knowledge", headers=h_piloto, json={"title": "Art 2", "content": "Regra 2"})
        c3 = await client.post("/api/v1/crm/cbm/ai-knowledge", headers=h_piloto, json={"title": "Art 3", "content": "Regra 3"})
        assert c1.status_code == 201
        assert c2.status_code == 201
        assert c3.status_code == 402
        assert "QUOTA_EXCEEDED" in c3.text

        # C. Atualização dinâmica de entitlements libera o módulo imediatamente
        from routers.billing import _BIZ_CACHE
        biz_ess.turismo_module_enabled = True
        biz_ess.entitlements_customized = True
        await db_session.commit()
        _BIZ_CACHE.clear()

        r_tur_unlocked = await client.get("/api/v1/turismo/quotes", headers=h_ess)
        assert r_tur_unlocked.status_code == 200


def test_hub_spoke_lgpd_scrubber_semantic_cache_and_dual_control():
    raw_sensitive = (
        "O cooperado CPF 123.456.789-00 da CNPJ 12.345.678/0001-90 "
        "(e-mail socio@cooperativa.com.br, tel (51) 99876-5432, CEP 90010-150) "
        "pediu liberação de R$ 8.500,00."
    )
    report = scrub_pii_lgpd_strict(raw_sensitive, mask_financial_values=True)
    assert report["pii_detected"] is True
    cleaned = report["cleaned_text"]
    assert "123.456.789-00" not in cleaned
    assert "12.345.678/0001-90" not in cleaned
    assert "socio@cooperativa.com.br" not in cleaned
    assert "99876-5432" not in cleaned
    assert "90010-150" not in cleaned
    assert "8.500,00" not in cleaned
    assert "[CPF_REDACTED_LGPD]" in cleaned
    assert "[AMOUNT_REDACTED_LGPD]" in cleaned

    # Isolamento lateral estrito no Cache Semântico por business_id
    biz_a = str(uuid.uuid4())
    biz_b = str(uuid.uuid4())
    set_tenant_semantic_cache(biz_a, "Qual o prazo de integralização da cota?", "30 dias conforme estatuto A.", "ORBE_GROQ")
    hit_a = get_tenant_semantic_cache(biz_a, "qual o prazo de integralizacao da cota?")
    miss_b = get_tenant_semantic_cache(biz_b, "Qual o prazo de integralização da cota?")
    assert hit_a is not None
    assert hit_a["reply_text"] == "30 dias conforme estatuto A."
    assert miss_b is None

    # Envelope JSON Hub-and-Spoke bloqueia propostas acima de R$ 5.000 (Dual-Control)
    env = build_hub_spoke_json_envelope(
        business_id=biz_a,
        intent="NEGOCIACAO_PRAZO",
        pii_report=report,
        provider_used="ORBE_GROQ_OPENWEIGHT",
        cache_hit=True,
        proposed_amount_brl=8500.0,
    )
    assert env["meta_orchestrator"] == "ORBE_CORE_BRAIN"
    assert env["policy_gate"]["status"] == "BLOCKED_DUAL_CONTROL"
    assert env["policy_gate"]["direct_db_write_permitted"] is False
    assert env["lgpd_governance"]["pii_scrubbed"] is True
