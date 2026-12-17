"""
Testes Plano 17/12/2026 — Bloco 2 (UX, Sócios & Cabeçalho) e Bloco 1 (BOLETO sem quebrar enum):
  1. CPF duplicado em POST /cooperados/ -> HTTP 409 (sem sobrescrever o sócio existente);
  2. PUT com CPF de outro sócio -> HTTP 409;
  3. Banco bidirecional (nome -> COMPE) e sem padrão 756 forçado;
  4. Telefone sanitizado apenas dígitos (sem mutilar o 9º dígito no phones_json);
  5. GET /users/me expõe business_name (cabeçalho com tenant ativo) e full_name sem duplicação;
  6. POST /billing/ aceita payment_method=BOLETO sem quebrar o ENUM legado (retrocompatível).
"""
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.security import create_access_token, hash_password
from db.session import Base, get_db
from main import app
from models.models import Business, BusinessCategory, User, UserRole

TEST_DB_URL = "sqlite+aiosqlite:///./test_inho_socios_ux.db"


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


async def _seed(db: AsyncSession, biz_name: str, user_name: str):
    uid = str(uuid.uuid4())
    db.add(
        User(
            id=uid,
            email=f"adm_{uid[:6]}@orbesystems.com.br",
            full_name_db=user_name,
            password_hash=hash_password("SenhaInicial123!"),
            role=UserRole.ADMIN,
            is_email_verified=True,
            subscription_status="active",
        )
    )
    await db.flush()
    db.add(
        Business(
            id=str(uuid.uuid4()),
            user_id=uid,
            name=biz_name,
            category=BusinessCategory.COOPERATIVA,
            plan_tier="INHO_COOPERATIVA_OURO",
        )
    )
    await db.commit()
    return {"Authorization": f"Bearer {create_access_token(uid, 'admin')}"}


@pytest.mark.asyncio
async def test_cpf_duplicado_retorna_409_sem_sobrescrever(db_session: AsyncSession):
    h = await _seed(db_session, "Coop 409", "Admin Coop")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r1 = await c.post("/api/v1/crm/cooperados/", headers=h, json={"name": "Maria Original", "document": "111.222.333-44"})
        assert r1.status_code == 201, r1.text
        r2 = await c.post("/api/v1/crm/cooperados/", headers=h, json={"name": "Outra Pessoa", "document": "11122233344"})
        assert r2.status_code == 409, r2.text
        lst = (await c.get("/api/v1/crm/cooperados/", headers=h)).json()
        assert len(lst) == 1 and lst[0]["name"] == "Maria Original"

        r3 = await c.post("/api/v1/crm/cooperados/", headers=h, json={"name": "João", "document": "999.888.777-66"})
        assert r3.status_code == 201
        r_put = await c.put(f"/api/v1/crm/cooperados/{r3.json()['id']}", headers=h, json={"document": "111.222.333-44"})
        assert r_put.status_code == 409, r_put.text


@pytest.mark.asyncio
async def test_banco_bidirecional_sem_padrao_e_telefone_somente_digitos(db_session: AsyncSession):
    h = await _seed(db_session, "Coop Banco", "Admin Banco")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r_sem = await c.post("/api/v1/crm/cooperados/", headers=h, json={"name": "Sem Banco", "document": "123.456.789-09"})
        assert r_sem.status_code == 201
        assert not r_sem.json().get("bank_code")

        r = await c.post(
            "/api/v1/crm/cooperados/",
            headers=h,
            json={
                "name": "Com Banco Nome",
                "document": "987.654.321-00",
                "phones": [{"number": "(51) 99111-2233", "type": "PROPRIO", "label": "Telefone Próprio"}],
                "bank_accounts": [{"bank_name": "Sicredi", "agency": "0112", "account": "1-2"}],
            },
        )
        assert r.status_code == 201, r.text
        data = r.json()
        assert data["bank_accounts"][0]["bank_code"] == "748"
        assert data["phones"][0]["number"] == "51991112233"
        assert not data["phones"][0].get("label")


@pytest.mark.asyncio
async def test_users_me_expoe_business_name_e_full_name_sem_duplicacao(db_session: AsyncSession):
    h = await _seed(db_session, "COOHRREIOS BR", "Carlos Operador SulCarlos Operador Sul")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        me = (await c.get("/api/v1/users/me", headers=h)).json()
        assert me["business_name"] == "COOHRREIOS BR"
        assert me["full_name"] == "Carlos Operador Sul"


@pytest.mark.asyncio
async def test_billing_boleto_nao_quebra_enum(db_session: AsyncSession):
    h = await _seed(db_session, "Coop Boleto", "Admin Boleto")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post(
            "/api/v1/billing/",
            headers=h,
            json={
                "customer_name": "Cliente Boleto",
                "customer_doc": "52998224725",
                "amount": "10.00",
                "due_date": "2027-01-10T00:00:00Z",
                "payment_method": "BOLETO",
            },
        )
        assert r.status_code == 201, r.text
