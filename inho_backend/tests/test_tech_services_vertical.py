"""
E2E & Multi-Tenant Security Suite — Vertical 5: INHO Tech & Serviços B2B (`TECH_SAAS_B2B` — Manual 53 & 54)
Valida:
  - TS-01: Feature Gate HTTP 402 Payment Required quando `tech_services_module_enabled=False`
  - TS-02: Isolamento Multi-Tenant Zero-Trust estrito entre Software House A e Software House B (contratos, projetos, chamados e FK cruzada)
  - TS-03: RBAC estrito (`.lower()`): VIEWER lê (`200 OK`), mas é bloqueado com `403 Forbidden` em `POST`/`PATCH`/`DELETE`
  - TS-04: Anti-Secret Guardrail (`422 Unprocessable Entity`) bloqueando senhas, chaves privadas PEM e tokens `sk_live_` em texto puro
  - TS-05: Fluxo E2E completo (Nó Orbe Systems c/ COOHRREIOS BR, vínculo read-only ao nó do cliente, geração de fatura MRR no Billing, checklist interativo, alerta de vencimento SSL/Domínio/A1, SLA de chamados, Meta de 5 Clientes e Termômetro do Teto MEI R$ 81.000/ano)
"""
from datetime import date, timedelta
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.deps import _USER_CACHE
from core.security import create_access_token, hash_password
from db.session import Base, get_db
from main import app
from models.models import Business, BusinessCategory, BusinessOperator, User
from routers.billing import _BIZ_CACHE

TEST_DB_URL = "sqlite+aiosqlite:///./test_tech_services.db"


@pytest.fixture
async def db_session():
    _USER_CACHE.clear()
    _BIZ_CACHE.clear()
    engine = create_async_engine(TEST_DB_URL, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with SessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    async with SessionLocal() as session:
        yield session
    app.dependency_overrides.clear()
    _USER_CACHE.clear()
    _BIZ_CACHE.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_ts01_feature_gate_blocks_unauthorized_tenant_with_http_402(db_session: AsyncSession):
    coop_uid = str(uuid.uuid4())
    coop_user = User(
        id=coop_uid,
        email="coop_sem_tech@orbesystems.com.br",
        password_hash=hash_password("Senha123!"),
        role="ADMIN",
        subscription_status="active",
        is_email_verified=True,
    )
    coop_biz = Business(
        id=str(uuid.uuid4()),
        user_id=coop_uid,
        name="Cooperativa Sem Tech B2B",
        category=BusinessCategory.COOPERATIVA,
        plan_tier="INHO_COOPERATIVA_OURO",
        vertical_type="COOPERATIVISMO",
        cooperativa_module_enabled=True,
        tech_services_module_enabled=False,
    )
    db_session.add(coop_user)
    await db_session.flush()
    db_session.add(coop_biz)
    await db_session.commit()

    tok = create_access_token(coop_uid, "ADMIN")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_metrics = await client.get("/api/v1/tech-services/metrics", headers={"Authorization": f"Bearer {tok}"})
        assert r_metrics.status_code == 402
        assert "PLAN_UPGRADE_REQUIRED" in r_metrics.json()["detail"]

        r_contracts = await client.get("/api/v1/tech-services/contracts", headers={"Authorization": f"Bearer {tok}"})
        assert r_contracts.status_code == 402


@pytest.mark.asyncio
async def test_ts02_ts03_multitenant_isolation_and_viewer_rbac(db_session: AsyncSession):
    # Software House A (com Admin e Viewer) vs Software House B
    adm_a_id = str(uuid.uuid4())
    view_a_id = str(uuid.uuid4())
    adm_b_id = str(uuid.uuid4())
    biz_a_id = str(uuid.uuid4())
    biz_b_id = str(uuid.uuid4())

    db_session.add_all([
        User(id=adm_a_id, email="adm_a@sh.com", password_hash=hash_password("Senha123!"), role="admin", subscription_status="active"),
        User(id=view_a_id, email="view_a@sh.com", password_hash=hash_password("Senha123!"), role="VIEWER", subscription_status="active"),
        User(id=adm_b_id, email="adm_b@sh.com", password_hash=hash_password("Senha123!"), role="ADMIN", subscription_status="active"),
    ])
    await db_session.flush()
    db_session.add_all([
        Business(
            id=biz_a_id, user_id=adm_a_id, name="Software House Alpha",
            category=BusinessCategory.SERVICOS, plan_tier="INHO_PILOTO_CUSTOM",
            vertical_type="TECH_SAAS_B2B", tech_services_module_enabled=True, entitlements_customized=True,
        ),
        Business(
            id=biz_b_id, user_id=adm_b_id, name="Agência Digital Beta",
            category=BusinessCategory.SERVICOS, plan_tier="INHO_PRO_IA",
            vertical_type="TECH_SAAS_B2B", tech_services_module_enabled=True,
        ),
    ])
    await db_session.flush()
    db_session.add(BusinessOperator(id=str(uuid.uuid4()), business_id=biz_a_id, user_id=view_a_id, role="viewer"))
    await db_session.commit()

    tok_adm_a = create_access_token(adm_a_id, "admin")
    tok_view_a = create_access_token(view_a_id, "VIEWER")
    tok_adm_b = create_access_token(adm_b_id, "ADMIN")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Admin A cria contrato
        r_create = await client.post(
            "/api/v1/tech-services/contracts",
            headers={"Authorization": f"Bearer {tok_adm_a}"},
            json={
                "client_name": "Cliente Exclusivo Alpha",
                "service_plan_name": "SaaS B2B Mensal",
                "mrr_cents": 150000,
            },
        )
        assert r_create.status_code == 201
        contract_a_id = r_create.json()["id"]

        # VIEWER de Alpha consegue ler (200 OK), mas NÃO pode criar, editar nem deletar (403 Forbidden)
        r_view_get = await client.get("/api/v1/tech-services/contracts", headers={"Authorization": f"Bearer {tok_view_a}"})
        assert r_view_get.status_code == 200
        assert len(r_view_get.json()) == 1

        r_view_post = await client.post(
            "/api/v1/tech-services/contracts",
            headers={"Authorization": f"Bearer {tok_view_a}"},
            json={"client_name": "Tentativa Viewer", "service_plan_name": "Plano X", "mrr_cents": 10000},
        )
        assert r_view_post.status_code == 403

        r_view_patch = await client.patch(
            f"/api/v1/tech-services/contracts/{contract_a_id}",
            headers={"Authorization": f"Bearer {tok_view_a}"},
            json={"mrr_cents": 999999},
        )
        assert r_view_patch.status_code == 403

        r_view_del = await client.delete(
            f"/api/v1/tech-services/contracts/{contract_a_id}",
            headers={"Authorization": f"Bearer {tok_view_a}"},
        )
        assert r_view_del.status_code == 403

        # Admin B (outro tenant) enxerga 0 contratos de Alpha e recebe 404 ao tentar editar ou criar projeto/ticket no contrato de Alpha
        r_b_list = await client.get("/api/v1/tech-services/contracts", headers={"Authorization": f"Bearer {tok_adm_b}"})
        assert r_b_list.status_code == 200
        assert r_b_list.json() == []

        r_b_cross_proj = await client.post(
            "/api/v1/tech-services/projects",
            headers={"Authorization": f"Bearer {tok_adm_b}"},
            json={"contract_id": contract_a_id, "project_name": "Injeção Cruzada"},
        )
        assert r_b_cross_proj.status_code == 404

        r_b_cross_del = await client.delete(
            f"/api/v1/tech-services/contracts/{contract_a_id}",
            headers={"Authorization": f"Bearer {tok_adm_b}"},
        )
        assert r_b_cross_del.status_code == 404

        # Software house comum não lista nós internos de outros clientes da plataforma
        r_nodes_b = await client.get("/api/v1/tech-services/available-client-nodes", headers={"Authorization": f"Bearer {tok_adm_b}"})
        assert r_nodes_b.status_code == 200
        assert r_nodes_b.json() == []


@pytest.mark.asyncio
async def test_ts04_ts05_orbe_dogfooding_e2e_mei_thermometer_and_anti_secret_guard(db_session: AsyncSession):
    orbe_uid = str(uuid.uuid4())
    cooh_uid = str(uuid.uuid4())
    orbe_biz_id = str(uuid.uuid4())
    cooh_biz_id = str(uuid.uuid4())

    db_session.add_all([
        User(id=orbe_uid, email="rafael@orbesystems.com.br", password_hash=hash_password("Root123!"), role="SUPER_ADMIN", subscription_status="active"),
        User(id=cooh_uid, email="coohrreiosbr@orbesystems.com.br", password_hash=hash_password("Cliente123!"), role="admin", subscription_status="active"),
    ])
    await db_session.flush()
    db_session.add_all([
        Business(
            id=orbe_biz_id, user_id=orbe_uid, name="Orbe Systems", cnpj="70.440.402/0001-92",
            category=BusinessCategory.SERVICOS, plan_tier="INHO_PILOTO_CUSTOM",
            vertical_type="TECH_SAAS_B2B", tech_services_module_enabled=True, entitlements_customized=True,
        ),
        Business(
            id=cooh_biz_id, user_id=cooh_uid, name="COOHRREIOS BR",
            category=BusinessCategory.COOPERATIVA, plan_tier="INHO_PILOTO_CUSTOM",
            vertical_type="COOPERATIVISMO", cooperativa_module_enabled=True, tech_services_module_enabled=False,
            max_operators=5, monthly_ai_quota=1000, monthly_ai_used=42, entitlements_customized=True,
        ),
    ])
    await db_session.commit()

    tok_orbe = create_access_token(orbe_uid, "SUPER_ADMIN")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Super Admin lista nós disponíveis read-only e encontra COOHRREIOS BR
        r_nodes = await client.get("/api/v1/tech-services/available-client-nodes", headers={"Authorization": f"Bearer {tok_orbe}"})
        assert r_nodes.status_code == 200
        assert any(n["id"] == cooh_biz_id and n["name"] == "COOHRREIOS BR" for n in r_nodes.json())

        # 2. Cadastra contrato real da COOHRREIOS BR (R$ 200/mês atual -> R$ 250/mês planejado 2027)
        r_contract = await client.post(
            "/api/v1/tech-services/contracts",
            headers={"Authorization": f"Bearer {tok_orbe}"},
            json={
                "client_name": "COOHRREIOS BR",
                "contact_name": "Paulo / Luiza",
                "contact_email": "coohrreiosbr@orbesystems.com.br",
                "client_business_id": cooh_biz_id,
                "service_plan_name": "Licenciamento INHO ERP Piloto Custom",
                "mrr_cents": 20000,
                "planned_mrr_cents": 25000,
                "readjustment_index": "FIXO_ACORDADO",
                "next_readjustment_date": "2027-01-01",
            },
        )
        assert r_contract.status_code == 201
        c_data = r_contract.json()
        assert c_data["mrr_brl"] == 200.0
        assert c_data["planned_mrr_brl"] == 250.0
        assert c_data["linked_client_node"]["name"] == "COOHRREIOS BR"
        assert c_data["linked_client_node"]["monthly_ai_used"] == 42
        assert c_data["crm_contact_id"] is not None
        cid = c_data["id"]

        # 3. Gera fatura MRR integrada ao Billing
        r_inv = await client.post(
            f"/api/v1/tech-services/contracts/{cid}/generate-invoice",
            headers={"Authorization": f"Bearer {tok_orbe}"},
            json={},
        )
        assert r_inv.status_code == 201
        assert r_inv.json()["amount_brl"] == 200.0
        assert r_inv.json()["pix_code"].startswith("000201")

        # 4. Anti-Secret Guardrail bloqueia tentativa de gravar senha/chave privada em texto puro no projeto (422)
        r_bad_secret = await client.post(
            "/api/v1/tech-services/projects",
            headers={"Authorization": f"Bearer {tok_orbe}"},
            json={
                "contract_id": cid,
                "project_name": "Projeto Inseguro",
                "technical_notes": "Chave Stripe " + "sk_" + "live_1234567890abcdefghijklmnop",
            },
        )
        assert r_bad_secret.status_code == 422
        assert "SECRET_IN_PLAINTEXT_BLOCKED" in r_bad_secret.json()["detail"]

        # 5. Cria projeto limpo com checklist e alerta de SSL vencendo em 10 dias
        soon_ssl = (date.today() + timedelta(days=10)).isoformat()
        r_proj = await client.post(
            "/api/v1/tech-services/projects",
            headers={"Authorization": f"Bearer {tok_orbe}"},
            json={
                "contract_id": cid,
                "project_name": "Portal INHO — COOHRREIOS BR",
                "production_url": "https://inho.orbesystems.com.br",
                "stage": "LIVE",
                "ssl_expires_at": soon_ssl,
                "checklist": [
                    {"id": "1", "label": "Provisionar RLS", "done": True},
                    {"id": "2", "label": "Treinar equipe", "done": False},
                ],
            },
        )
        assert r_proj.status_code == 201
        assert r_proj.json()["progress_pct"] == 50.0
        assert len(r_proj.json()["expiration_alerts"]) == 1
        assert r_proj.json()["expiration_alerts"][0]["severity"] == "CRITICAL"
        pid = r_proj.json()["id"]

        # Conclui checklist -> 100%
        r_proj_upd = await client.patch(
            f"/api/v1/tech-services/projects/{pid}",
            headers={"Authorization": f"Bearer {tok_orbe}"},
            json={
                "checklist": [
                    {"id": "1", "label": "Provisionar RLS", "done": True},
                    {"id": "2", "label": "Treinar equipe", "done": True},
                ]
            },
        )
        assert r_proj_upd.status_code == 200
        assert r_proj_upd.json()["progress_pct"] == 100.0

        # 6. Abre chamado HIGH (SLA 4h) e resolve
        r_ticket = await client.post(
            "/api/v1/tech-services/tickets",
            headers={"Authorization": f"Bearer {tok_orbe}"},
            json={
                "contract_id": cid,
                "project_id": pid,
                "title": "Ajustar filtro de projetos na cooperativa",
                "priority": "HIGH",
            },
        )
        assert r_ticket.status_code == 201
        t_data = r_ticket.json()
        assert t_data["protocol"].startswith("TECH-")
        assert t_data["sla_hours"] == 4
        assert t_data["sla_breached"] is False

        r_ticket_res = await client.patch(
            f"/api/v1/tech-services/tickets/{t_data['id']}",
            headers={"Authorization": f"Bearer {tok_orbe}"},
            json={"status": "RESOLVED", "resolution_notes": "Entregue e homologado em produção."},
        )
        assert r_ticket_res.status_code == 200
        assert r_ticket_res.json()["resolved_at"] is not None

        # 7. Valida Métricas Executivas: MRR R$ 200, Planejado R$ 250, Meta 1/5 (20%) e Termômetro Teto MEI R$ 81.000/ano
        r_metrics = await client.get("/api/v1/tech-services/metrics", headers={"Authorization": f"Bearer {tok_orbe}"})
        assert r_metrics.status_code == 200
        m = r_metrics.json()
        assert m["financial"]["mrr_brl"] == 200.0
        assert m["financial"]["planned_next_mrr_brl"] == 250.0
        assert m["financial"]["arr_projected_brl"] == 2400.0
        assert m["client_goal"] == {"target": 5, "current": 1, "progress_pct": 20.0}
        assert m["mei_thermometer"]["annual_ceiling_brl"] == 81000.0
        assert m["mei_thermometer"]["alert_level"] == "SAFE_GREEN"
        assert m["sla_overview"]["within_sla_pct"] == 100.0
        assert len(m["expiring_assets"]) == 1
