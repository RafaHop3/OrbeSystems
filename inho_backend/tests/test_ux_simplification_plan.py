"""
Suíte E2E de Homologação — Plano de Melhoria do Orbe INHO para Usuários Finais (Manuais 43 e 44):
1. Canal de Anotações e Reporte de Problemas (/api/v1/notes/feedback) com RBAC Operador vs Gestor e UUID seguro
2. Importador Guiado de Planilhas (/api/v1/crm/contacts/bulk-import) com validação linha por linha (dry_run) e gravação
3. Orbe IA no Modo Tutora da Tela (/api/v1/copilot/root_assist) sensível a context_screen em linguagem leiga
"""
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from main import app
from db.session import Base, get_db
from core.security import hash_password, create_access_token
from models.models import User, UserRole, Business, BusinessCategory, BusinessOperator


TEST_DB_URL = "sqlite+aiosqlite:///./test_inho_ux.db"


@pytest.fixture
async def db_session():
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
    await engine.dispose()


async def _seed_admin_and_operator(db: AsyncSession):
    admin_id = str(uuid.uuid4())
    op_id = str(uuid.uuid4())

    admin_user = User(
        id=admin_id,
        email=f"gestor_{admin_id[:6]}@orbesystems.com.br",
        full_name_db="Gestora Ana",
        password_hash=hash_password("SenhaGestor123!"),
        role=UserRole.ADMIN,
        is_email_verified=True,
        subscription_status="active",
    )
    op_user = User(
        id=op_id,
        email=f"operadora_{op_id[:6]}@orbesystems.com.br",
        full_name_db="Operadora Carla",
        password_hash=hash_password("SenhaOperador123!"),
        role=UserRole.OPERATOR,
        is_email_verified=True,
        subscription_status="active",
    )
    db.add_all([admin_user, op_user])
    await db.flush()

    bid = str(uuid.uuid4())
    biz = Business(
        id=bid,
        user_id=admin_id,
        name="Cooperativa Simplificada Teste",
        category=BusinessCategory.COOPERATIVA,
        plan_tier="INHO_COOPERATIVA_OURO",
    )
    db.add(biz)
    await db.flush()

    link = BusinessOperator(
        id=str(uuid.uuid4()),
        business_id=bid,
        user_id=op_id,
        role="operator",
    )
    db.add(link)
    await db.commit()

    return {
        "admin_token": create_access_token(admin_id, "admin"),
        "op_token": create_access_token(op_id, "operator"),
        "biz_id": bid,
    }


@pytest.mark.asyncio
async def test_ui_feedback_operator_report_and_manager_visibility(db_session: AsyncSession):
    ctx = await _seed_admin_and_operator(db_session)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Operadora registra falha/dúvida na tela de cadastros
        r_post = await client.post(
            "/api/v1/notes/feedback",
            headers={"Authorization": f"Bearer {ctx['op_token']}"},
            json={
                "category": "FALHA",
                "context_screen": "/dashboard/contacts",
                "screen_label": "Cadastros de Clientes e Fornecedores",
                "message": "O cliente João não possui e-mail ainda, precisei salvar com etiqueta Sem e-mail.",
            },
        )
        assert r_post.status_code == 201, r_post.text
        created = r_post.json()
        assert created["category"] == "FALHA"
        assert created["context_screen"] == "/dashboard/contacts"
        assert created["author_name"] == "Operadora Carla"

        # Gestora lista todos os reportes da equipe
        r_admin_list = await client.get(
            "/api/v1/notes/feedback",
            headers={"Authorization": f"Bearer {ctx['admin_token']}"},
        )
        assert r_admin_list.status_code == 200, r_admin_list.text
        items = r_admin_list.json()
        assert len(items) == 1
        assert items[0]["message"].startswith("O cliente João")


@pytest.mark.asyncio
async def test_guided_bulk_import_dry_run_and_commit(db_session: AsyncSession):
    ctx = await _seed_admin_and_operator(db_session)
    headers = {"Authorization": f"Bearer {ctx['op_token']}"}
    transport = ASGITransport(app=app)

    rows_payload = [
        {
            "row_number": 2,
            "name": "Maria das Graças",
            "document": "123.456.789-01",
            "phone": "(51) 99888-7766",
            "email": "",
            "category": "Cliente",
            "city": "Porto Alegre",
            "state": "RS",
        },
        {
            "row_number": 3,
            "name": "",
            "document": "12345",
            "phone": "999",
            "email": "email-invalido",
            "category": "Fornecedor",
        },
    ]

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Conferência linha por linha antes de gravar (dry_run=True)
        r_dry = await client.post(
            "/api/v1/crm/contacts/bulk-import",
            headers=headers,
            json={"rows": rows_payload, "dry_run": True},
        )
        assert r_dry.status_code == 200, r_dry.text
        dry = r_dry.json()
        assert dry["total_rows"] == 2
        assert dry["valid_rows"] == 1
        assert dry["error_rows"] == 1
        assert dry["created_count"] == 0
        assert "Sem e-mail" in dry["rows"][0]["warnings"]
        assert len(dry["rows"][1]["errors"]) >= 3

        # 2. Gravação das linhas válidas (dry_run=False)
        r_commit = await client.post(
            "/api/v1/crm/contacts/bulk-import",
            headers=headers,
            json={"rows": [rows_payload[0]], "dry_run": False},
        )
        assert r_commit.status_code == 200, r_commit.text
        saved = r_commit.json()
        assert saved["created_count"] == 1

        # 3. Confere cadastro gravado com etiqueta estruturada [Sem e-mail]
        r_contacts = await client.get("/api/v1/crm/contacts/", headers=headers)
        assert r_contacts.status_code == 200
        contacts = r_contacts.json()
        assert any(c["name"] == "Maria das Graças" and "[Sem e-mail]" in (c.get("notes") or "") for c in contacts)


@pytest.mark.asyncio
async def test_orbe_ia_screen_tutor_mode(db_session: AsyncSession):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_tutor = await client.post(
            "/api/v1/copilot/root_assist",
            json={
                "query": "Como usar esta tela passo a passo?",
                "context_screen": "/dashboard/contacts",
            },
        )
        assert r_tutor.status_code == 200, r_tutor.text
        data = r_tutor.json()
        assert data["root_status"] == "ROOT_PRIVILEGE_ACTIVE"
        assert "PODER ROOT ATIVO" in data["reply"]
        assert "Tutora desta Tela" in data["reply"]
        assert len(data["suggested_actions"]) >= 2
