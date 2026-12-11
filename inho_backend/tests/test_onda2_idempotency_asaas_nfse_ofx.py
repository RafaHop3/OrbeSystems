"""
tests/test_onda2_idempotency_asaas_nfse_ofx.py — INHO Backend (Onda 2)
═══════════════════════════════════════════════════════════════════════════════
Suíte dos 4 Testes Obrigatórios de Idempotência Zero-Break + Automação Onda 2:
  1. [Sem Header Idempotency-Key] Retrocompatibilidade Zero-Break em POSTs financeiros;
  2. [Duplo POST c/ Idempotency-Key] Replay exato sem duplicar fatura + 422 em payload divergente;
  3. [Webhook Asaas Fail-Closed & Repetido + Auto NFS-e] 401 sem/errado token, baixa única,
     DPS único no pynfse-nacional (Cofre MultiFernet .pfx) e OrBrick deduplicado;
  4. [Importação OFX Repetida] INSERT ... ON CONFLICT DO NOTHING pelo fitid_hash + auto-conciliação.
═══════════════════════════════════════════════════════════════════════════════
"""
from __future__ import annotations

import base64
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
import pytest_asyncio
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")

from core.security import create_access_token, hash_password
from db.session import Base, get_db
from main import app, limiter
from models.models import (
    BankStatementOfx,
    BillingInvoice,
    BillingStatus,
    Business,
    BusinessCategory,
    NFSeEmission,
    OmnichannelLog,
    User,
    UserRole,
    WebhookEvent,
)

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"
engine_onda2 = create_async_engine(TEST_DB_URL, echo=False, connect_args={"check_same_thread": False}, poolclass=StaticPool)
AsyncSessionOnda2 = async_sessionmaker(engine_onda2, class_=AsyncSession, expire_on_commit=False)

ADMIN_ID = str(uuid.uuid4())
BIZ_ID = str(uuid.uuid4())
AUTH_HEADERS: dict[str, str] = {}


def _generate_test_pfx_b64(password: str = "SenhaForteA1#2026") -> str:
    """Gera um certificado digital X.509 + chave RSA em formato PKCS#12 (.pfx) válido em memória."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "BR"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "COOHRREIOS BR COOPERATIVA"),
            x509.NameAttribute(NameOID.COMMON_NAME, "COOHRREIOS BR:70440402000192"),
        ]
    )
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365))
        .sign(private_key, hashes.SHA256())
    )
    pfx_bytes = pkcs12.serialize_key_and_certificates(
        name=b"coohrreios-a1",
        key=private_key,
        cert=cert,
        cas=None,
        encryption_algorithm=serialization.BestAvailableEncryption(password.encode("utf-8")),
    )
    return base64.b64encode(pfx_bytes).decode("ascii")


async def _override_get_db():
    async with AsyncSessionOnda2() as session:
        yield session


@pytest_asyncio.fixture(scope="module", autouse=True)
async def setup_onda2_db():
    global AUTH_HEADERS
    prev_override = app.dependency_overrides.get(get_db)
    prev_limiter = limiter.enabled
    limiter.enabled = False
    if hasattr(app.state, "limiter"):
        app.state.limiter.enabled = False

    app.dependency_overrides[get_db] = _override_get_db
    async with engine_onda2.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionOnda2() as session:
        user = User(
            id=ADMIN_ID,
            email="onda2.admin@orbesystems.com.br",
            full_name_db="Rafael Onda 2 Admin",
            password_hash=hash_password("Onda2Safe#2026"),
            role=UserRole.ADMIN,
            is_email_verified=True,
            subscription_status="active",
        )
        biz = Business(
            id=BIZ_ID,
            user_id=ADMIN_ID,
            name="ORBE SYSTEMS & COOHRREIOS PILOT",
            cnpj="70440402000192",
            municipal_registration="1234567",
            category=BusinessCategory.SERVICOS,
            plan_tier="INHO_PRO_IA",
        )
        session.add(user)
        await session.flush()
        session.add(biz)
        await session.commit()

    token = create_access_token(subject=ADMIN_ID, role="admin")
    AUTH_HEADERS = {"Authorization": f"Bearer {token}"}
    yield

    if prev_override is not None:
        app.dependency_overrides[get_db] = prev_override
    else:
        app.dependency_overrides.pop(get_db, None)
    limiter.enabled = prev_limiter


@pytest.mark.asyncio
async def test_onda2_1_optional_idempotency_without_header_zero_break():
    """[Teste 1/4] Sem header Idempotency-Key: rota financeira segue 100% retrocompatível (Zero-Break)."""
    due = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
    payload = {
        "customer_name": "Cliente Sem Header Legado",
        "customer_doc": "11122233344",
        "amount": "50.00",
        "due_date": due,
        "payment_method": "PIX",
        "description": "Teste Zero-Break sem header",
    }
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        r1 = await ac.post("/api/v1/billing/", json=payload, headers=AUTH_HEADERS)
        r2 = await ac.post("/api/v1/billing/", json=payload, headers=AUTH_HEADERS)

    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r1.headers.get("X-Idempotent-Replay") is None
    assert r2.headers.get("X-Idempotent-Replay") is None
    assert r1.json()["id"] != r2.json()["id"]


@pytest.mark.asyncio
async def test_onda2_2_double_post_with_idempotency_key_deduplicates():
    """[Teste 2/4] Duplo POST com mesmo Idempotency-Key retorna a mesma fatura sem duplicar no banco."""
    idem_key = f"onda2-post-{uuid.uuid4()}"
    due = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    payload = {
        "customer_name": "Cliente Duplo Clique PIX",
        "customer_doc": "52998224725",
        "amount": "5.00",
        "due_date": due,
        "payment_method": "PIX",
        "description": "PIX Real Teste Idempotente R$ 5,00",
    }
    headers = {**AUTH_HEADERS, "Idempotency-Key": idem_key}

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        r1 = await ac.post("/api/v1/billing/", json=payload, headers=headers)
        r2 = await ac.post("/api/v1/billing/", json=payload, headers=headers)

        # Reuso indevido da mesma chave com valor diferente deve ser barrado com HTTP 422
        divergent_payload = {**payload, "amount": "99.00"}
        r_mismatch = await ac.post("/api/v1/billing/", json=divergent_payload, headers=headers)

    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r2.headers.get("X-Idempotent-Replay") == "true"
    assert r1.json()["id"] == r2.json()["id"]
    assert r_mismatch.status_code == 422

    inv_id = r1.json()["id"]
    async with AsyncSessionOnda2() as session:
        count = (
            await session.execute(select(func.count(BillingInvoice.id)).where(BillingInvoice.id == inv_id))
        ).scalar()
        assert count == 1


@pytest.mark.asyncio
async def test_onda2_3_repeated_asaas_webhook_fail_closed_auto_nfse_and_orbrick_dedup(monkeypatch):
    """
    [Teste 3/4] Webhook Asaas repetido + fail-closed + Cofre MultiFernet (.pfx) + Auto NFS-e + OrBrick:
    - Sem/errado asaas-access-token -> HTTP 401;
    - 1º PAYMENT_RECEIVED -> liquida fatura, emite 1 única NFS-e (DPS=1) e 1 disparo OrBrick;
    - 2º PAYMENT_RECEIVED idêntico -> replay idempotente sem reemitir nota nem duplicar WhatsApp.
    """
    pfx_pwd = "CertCoohrreios#2026"
    pfx_b64 = _generate_test_pfx_b64(pfx_pwd)
    webhook_secret = "whsec_onda2_asaas_32chars_minimum_secret_key"

    sefin_calls: list[int] = []

    class _FakeSefinClient:
        def __init__(self, cert_path: str, cert_password: str, ambiente: str = "producao", timeout: float = 30.0):
            assert os.path.exists(cert_path)
            assert cert_password == pfx_pwd

        def submit_dps(self, dps):
            sefin_calls.append(int(dps.numero))
            return SimpleNamespace(
                success=True,
                chave_acesso=f"432612704404020001925600000000000{dps.numero:04d}",
                nfse_number=str(1000 + int(dps.numero)),
                xml_nfse=f"<NFSe><Numero>{1000 + int(dps.numero)}</Numero></NFSe>",
                error_code=None,
                error_message=None,
            )

        def download_danfse(self, chave_acesso: str) -> bytes:
            return b"%PDF-1.4 FAKE DANFSE ONDA 2%"

    import pynfse_nacional

    monkeypatch.setattr(pynfse_nacional, "NFSeClient", _FakeSefinClient)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # Passo 1 do Wizard: grava .pfx + senha no Cofre MultiFernet
        s1 = await ac.post(
            "/api/v1/fiscal-banking/wizard/step1-fiscal",
            headers={**AUTH_HEADERS, "Idempotency-Key": "wiz-s1-test"},
            json={
                "cnpj": "70.440.402/0001-92",
                "municipal_registration": "998877",
                "ibge_municipality_code": "4314902",
                "nfse_dps_serie": "900",
                "nfse_service_code": "010501",
                "tax_regime": "simples_nacional",
                "nfse_environment": "producao",
                "nfse_auto_issue": True,
                "cep": "90010-000",
                "uf": "RS",
                "bairro": "Centro Histórico",
                "logradouro": "Rua dos Andradas",
                "numero": "1000",
                "pfx_base64": pfx_b64,
                "pfx_password": pfx_pwd,
            },
        )
        assert s1.status_code == 200
        assert s1.json()["has_certificate_pfx"] is True

        # Passo 2 do Wizard: grava Webhook Secret do Asaas no Cofre MultiFernet
        s2 = await ac.post(
            "/api/v1/fiscal-banking/wizard/step2-asaas",
            headers=AUTH_HEADERS,
            json={
                "use_platform_gateway": True,
                "asaas_webhook_secret": webhook_secret,
                "verify_online": False,
            },
        )
        assert s2.status_code == 200

        # Cria fatura PIX de R$ 5,00 para teste E2E do webhook
        inv_res = await ac.post(
            "/api/v1/billing/",
            headers=AUTH_HEADERS,
            json={
                "customer_name": "COOHRREIOS BR TESTE PIX",
                "customer_doc": "19131243000197",
                "customer_phone": "51999887766",
                "amount": "5.00",
                "due_date": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
                "payment_method": "PIX",
                "description": "Licenciamento SaaS INHO - PIX Teste R$ 5,00",
            },
        )
        assert inv_res.status_code == 201
        invoice_id = inv_res.json()["id"]

        webhook_body = {
            "id": "evt_asaas_onda2_pix_5reais_001",
            "event": "PAYMENT_RECEIVED",
            "payment": {
                "id": "pay_asaas_5reais_001",
                "value": 5.00,
                "billingType": "PIX",
                "externalReference": invoice_id,
            },
        }

        # Fail-closed: sem token e com token inválido -> HTTP 401
        unauth_missing = await ac.post("/api/v1/webhooks/asaas", json=webhook_body)
        assert unauth_missing.status_code == 401

        unauth_wrong = await ac.post(
            "/api/v1/webhooks/asaas",
            json=webhook_body,
            headers={"asaas-access-token": "token_forjado_invalido"},
        )
        assert unauth_wrong.status_code == 401

        # 1ª entrega legítima do Webhook Asaas -> liquida fatura + emite NFS-e + envia no OrBrick
        wh1 = await ac.post(
            "/api/v1/webhooks/asaas",
            json=webhook_body,
            headers={"asaas-access-token": webhook_secret},
        )
        assert wh1.status_code == 200
        wh1_data = wh1.json()
        assert wh1_data["status"] == "settled"
        assert wh1_data["cached_replay"] is False
        assert wh1_data["nfse"]["status"] == "ISSUED"
        assert wh1_data["nfse"]["dps_number"] == 1

        # 2ª entrega repetida do mesmo Webhook Asaas -> idempotent_ok sem reemitir nota!
        wh2 = await ac.post(
            "/api/v1/webhooks/asaas",
            json=webhook_body,
            headers={"asaas-access-token": webhook_secret},
        )
        assert wh2.status_code == 200
        wh2_data = wh2.json()
        assert wh2_data["status"] == "idempotent_ok"
        assert wh2_data["cached_replay"] is True

        # Tentativa manual extra de emitir NFS-e para a mesma fatura -> trava idempotente devolve a mesma nota!
        manual_reemit = await ac.post(
            f"/api/v1/fiscal-banking/nfse/emit/{invoice_id}",
            headers=AUTH_HEADERS,
        )
        assert manual_reemit.status_code == 200
        assert manual_reemit.json()["idempotent_replay"] is True
        assert manual_reemit.json()["dps_number"] == 1

    # Confirma que a SEFIN foi acionada EXATAMENTE 1 vez e o banco possui apenas 1 evento, 1 NFS-e e fatura PAID
    assert sefin_calls == [1]
    async with AsyncSessionOnda2() as session:
        inv_db = (await session.execute(select(BillingInvoice).where(BillingInvoice.id == invoice_id))).scalar_one()
        assert inv_db.status == BillingStatus.PAID

        nfse_rows = (
            await session.execute(select(NFSeEmission).where(NFSeEmission.billing_invoice_id == invoice_id))
        ).scalars().all()
        assert len(nfse_rows) == 1

        evt_rows = (
            await session.execute(
                select(WebhookEvent).where(WebhookEvent.provider_event_id == "evt_asaas_onda2_pix_5reais_001")
            )
        ).scalars().all()
        assert len(evt_rows) == 1

        omni_rows = (
            await session.execute(select(OmnichannelLog).where(OmnichannelLog.business_id == BIZ_ID))
        ).scalars().all()
        # 1 recibo de pagamento Asaas + 1 recibo de emissão NFS-e (nenhum duplicado no replay!)
        assert len(omni_rows) == 2


@pytest.mark.asyncio
async def test_onda2_4_repeated_ofx_import_on_conflict_do_nothing_and_reconcile():
    """[Teste 4/4] Reimportação do mesmo arquivo .OFX usa ON CONFLICT DO NOTHING (0 duplicatas) e concilia fatura."""
    ofx_sample = """OFXHEADER:100
DATA:OFXSGML
VERSION:102
SECURITY:NONE
ENCODING:USASCII
CHARSET:1252
<OFX>
  <BANKMSGSRSV1>
    <STMTTRNRS>
      <STMTRS>
        <BANKACCTFROM>
          <BANKID>756
          <ACCTID>00019999-8
          <ACCTTYPE>CHECKING
        </BANKACCTFROM>
        <BANKTRANLIST>
          <STMTTRN>
            <TRNTYPE>CREDIT
            <DTPOSTED>20261211080000[-3:BRT]
            <TRNAMT>250.00
            <FITID>SICOOB-20261211-0001
            <MEMO>PIX RECEBIDO COOHRREIOS MENSALIDADE
          </STMTTRN>
          <STMTTRN>
            <TRNTYPE>DEBIT
            <DTPOSTED>20261211083000[-3:BRT]
            <TRNAMT>-18.90
            <FITID>SICOOB-20261211-0002
            <MEMO>TARIFA MANUTENCAO PACOTE
          </STMTTRN>
        </BANKTRANLIST>
      </STMTRS>
    </STMTTRNRS>
  </BANKMSGSRSV1>
</OFX>"""

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # Cria uma fatura em aberto de R$ 250,00 para validar conciliação automática pelo OFX
        inv_res = await ac.post(
            "/api/v1/billing/",
            headers=AUTH_HEADERS,
            json={
                "customer_name": "COOHRREIOS MENSALIDADE",
                "customer_doc": "19131243000197",
                "amount": "250.00",
                "due_date": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
                "payment_method": "PIX",
                "description": "Acordo Mensalidade Coohrreios BR",
            },
        )
        assert inv_res.status_code == 201
        target_inv_id = inv_res.json()["id"]

        # 1ª importação do OFX -> 2 novos lançamentos + 1 fatura conciliada automaticamente
        imp1 = await ac.post(
            "/api/v1/fiscal-banking/ofx/import",
            headers=AUTH_HEADERS,
            json={
                "filename": "extrato_sicoob_dez2026.ofx",
                "content_text": ofx_sample,
                "bank_code": "SICOOB",
                "auto_reconcile": True,
            },
        )
        assert imp1.status_code == 200
        d1 = imp1.json()
        assert d1["imported_count"] == 2
        assert d1["skipped_duplicates"] == 0
        assert d1["reconciled_invoices_count"] == 1
        assert target_inv_id in d1["reconciled_invoice_ids"]

        # 2ª importação do EXATO mesmo arquivo OFX -> ON CONFLICT DO NOTHING (0 inseridos, 2 ignorados)
        imp2 = await ac.post(
            "/api/v1/fiscal-banking/ofx/import",
            headers=AUTH_HEADERS,
            json={
                "filename": "extrato_sicoob_dez2026.ofx",
                "content_text": ofx_sample,
                "bank_code": "SICOOB",
                "auto_reconcile": True,
            },
        )
        assert imp2.status_code == 200
        d2 = imp2.json()
        assert d2["imported_count"] == 0
        assert d2["skipped_duplicates"] == 2

    async with AsyncSessionOnda2() as session:
        total_ofx = (
            await session.execute(select(func.count(BankStatementOfx.id)).where(BankStatementOfx.business_id == BIZ_ID))
        ).scalar()
        assert total_ofx == 2
        settled_inv = (
            await session.execute(select(BillingInvoice).where(BillingInvoice.id == target_inv_id))
        ).scalar_one()
        assert settled_inv.status == BillingStatus.PAID
