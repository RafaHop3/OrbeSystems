"""
Homologação — Cobrança de Despesas Repassáveis com Rateio e Vínculo Obrigatório de NF (Manual 45).
"""
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from main import app
from db.session import Base, get_db
from core.security import hash_password, create_access_token
from models.models import (
    User, UserRole, Business, BusinessCategory, BusinessOperator, CRMContact, ContactCategory,
)

TEST_DB_URL = "sqlite+aiosqlite:///./test_inho_recharge.db"
COOP_CNPJ = "12.345.678/0001-90"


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


async def _seed(db: AsyncSession, tag: str):
    admin_id, op_id = str(uuid.uuid4()), str(uuid.uuid4())
    db.add_all([
        User(id=admin_id, email=f"adm_{tag}_{admin_id[:5]}@orbesystems.com.br", full_name_db=f"Gestor {tag}",
             password_hash=hash_password("Senha123!x"), role=UserRole.ADMIN, is_email_verified=True, subscription_status="active"),
        User(id=op_id, email=f"op_{tag}_{op_id[:5]}@orbesystems.com.br", full_name_db=f"Operador {tag}",
             password_hash=hash_password("Senha123!x"), role=UserRole.OPERATOR, is_email_verified=True, subscription_status="active"),
    ])
    await db.flush()
    bid = str(uuid.uuid4())
    db.add(Business(id=bid, user_id=admin_id, name=f"Orbe {tag}", category=BusinessCategory.SERVICOS))
    await db.flush()
    db.add(BusinessOperator(id=str(uuid.uuid4()), business_id=bid, user_id=op_id, role="operator"))
    cid = str(uuid.uuid4())
    db.add(CRMContact(id=cid, business_id=bid, category=ContactCategory.CUSTOMER, name="Cooperativa Cliente",
                      document=COOP_CNPJ, phone="5551999998888"))
    await db.commit()
    return {
        "admin": {"Authorization": f"Bearer {create_access_token(admin_id, 'admin')}"},
        "op": {"Authorization": f"Bearer {create_access_token(op_id, 'operator')}"},
        "contact_id": cid,
    }


def _payload(contact_id, aws_origin="1000.00", pct="40"):
    return {
        "crm_contact_id": contact_id,
        "title": "Infraestrutura AWS e Energia — Novembro/2026",
        "due_date": "2026-12-20T00:00:00Z",
        "items": [
            {"description": "Servidores AWS", "supplier_name": "Amazon Web Services", "origin_amount": aws_origin,
             "share_mode": "PERCENT", "share_value": pct, "proof_filename": "aws.pdf", "proof_file_url": "https://files.example.com/aws.pdf"},
            {"description": "Energia elétrica", "origin_amount": "300.00", "share_mode": "FIXED", "share_value": "150.00",
             "proof_filename": "luz.pdf", "proof_file_url": "https://files.example.com/luz.pdf"},
        ],
    }


@pytest.mark.asyncio
async def test_rateio_nf_gate_release_and_dossier(db_session: AsyncSession):
    ctx = await _seed(db_session, "A")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        r = await c.post("/api/v1/recharges/", headers=ctx["op"], json=_payload(ctx["contact_id"]))
        assert r.status_code == 201, r.text
        rec = r.json()
        assert rec["status"] == "AWAITING_INVOICE"
        assert float(rec["total_amount"]) == 550.00  # 40% de 1000 + 150 fixo
        rid = rec["id"]

        # Trava: sem NF não libera
        r = await c.post(f"/api/v1/recharges/{rid}/release", headers=ctx["op"])
        assert r.status_code == 409 and "AWAITING_INVOICE" in r.text

        # NF no CNPJ errado
        r = await c.post(f"/api/v1/recharges/{rid}/invoice", headers=ctx["op"],
                         json={"nf_number": "1001", "nf_tomador_cnpj": "99.999.999/0001-99", "nf_amount": "550.00"})
        assert r.status_code == 422 and "CNPJ" in r.text

        # NF com valor divergente
        r = await c.post(f"/api/v1/recharges/{rid}/invoice", headers=ctx["op"],
                         json={"nf_number": "1001", "nf_tomador_cnpj": COOP_CNPJ, "nf_amount": "999.00"})
        assert r.status_code == 422

        # NF correta
        r = await c.post(f"/api/v1/recharges/{rid}/invoice", headers=ctx["op"],
                         json={"nf_number": "1001", "nf_tomador_cnpj": COOP_CNPJ, "nf_amount": "550.00",
                               "nf_file_url": "https://files.example.com/nf1001.pdf"})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "INVOICED"

        # Libera e gera a fatura PIX
        r = await c.post(f"/api/v1/recharges/{rid}/release", headers=ctx["op"])
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "RELEASED" and r.json()["billing_invoice_id"]

        # Não libera duas vezes
        r = await c.post(f"/api/v1/recharges/{rid}/release", headers=ctx["op"])
        assert r.status_code == 409

        # A fatura entrou em Recebimentos
        inv = await c.get("/api/v1/billing/", headers=ctx["op"])
        assert any(i["id"] == rec["id"] or "NF 1001" in (i.get("description") or "") for i in inv.json())

        # Dossiê consolidado
        d = await c.get(f"/api/v1/recharges/{rid}/dossier", headers=ctx["op"])
        assert d.status_code == 200
        assert "Servidores AWS" in d.text and "NF nº 1001" in d.text and "aws.pdf" in d.text


@pytest.mark.asyncio
async def test_dual_control_isolation_and_validation(db_session: AsyncSession):
    a = await _seed(db_session, "A")
    b = await _seed(db_session, "B")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        # > R$ 5.000: operador não libera, gestor libera
        r = await c.post("/api/v1/recharges/", headers=a["op"], json=_payload(a["contact_id"], aws_origin="20000.00", pct="50"))
        assert r.status_code == 201
        rid, total = r.json()["id"], r.json()["total_amount"]
        r = await c.post(f"/api/v1/recharges/{rid}/invoice", headers=a["op"],
                         json={"nf_number": "77", "nf_tomador_cnpj": COOP_CNPJ, "nf_amount": str(total)})
        assert r.status_code == 200, r.text
        r = await c.post(f"/api/v1/recharges/{rid}/release", headers=a["op"])
        assert r.status_code == 403 and "DUAL_CONTROL_REQUIRED" in r.text
        r = await c.post(f"/api/v1/recharges/{rid}/release", headers=a["admin"])
        assert r.status_code == 200, r.text

        # Outra empresa não enxerga nem mexe
        assert (await c.get(f"/api/v1/recharges/{rid}", headers=b["admin"])).status_code == 404
        assert (await c.post(f"/api/v1/recharges/{rid}/cancel", headers=b["admin"])).status_code == 404
        assert (await c.get("/api/v1/recharges/", headers=b["admin"])).json() == []

        # Cliente de outra empresa é rejeitado
        r = await c.post("/api/v1/recharges/", headers=b["admin"], json=_payload(a["contact_id"]))
        assert r.status_code == 404

        # Percentual > 100 e URL inválida
        bad = _payload(b["contact_id"], pct="150")
        assert (await c.post("/api/v1/recharges/", headers=b["admin"], json=bad)).status_code == 422
        bad = _payload(b["contact_id"])
        bad["items"][0]["proof_file_url"] = "javascript:alert(1)"
        assert (await c.post("/api/v1/recharges/", headers=b["admin"], json=bad)).status_code == 422
