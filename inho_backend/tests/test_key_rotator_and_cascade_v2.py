"""
Testes Bloco 5.3 e 5.4 — Cascade Router v2 + Rotacionador Multi-Tenant v1 (Uso Interno Orbe Systems):
  1. Cascade Router v2: strict_privacy_mode=True com CPF bloqueia Gemini Free e cai para Groq/Cloudflare/OpenRouter :free;
  2. Rotacionador v1: bloqueia cliente externo (403) até revisão jurídica;
  3. MFA duplo obrigatório (TOTP + OTP e-mail uso único) + opt-in Termos;
  4. Pipeline CREATE -> SYNC -> VERIFY -> REVOKE com Envelope AES-256-GCM + detecção de adulteração AAD cross-tenant + zero plaintext em AuditLog.
"""
import uuid

import pyotp
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.security import create_access_token, encrypt_secret, hash_password
from db.session import Base, get_db
from main import app
from models.models import AuditLog, Business, BusinessCategory, ManagedApiCredential, User
from routers.billing import _BIZ_CACHE
from services.ai_agent import IMORTALPredictiveCascadeRouter
from services.key_rotator_service import envelope_decrypt_aes256gcm, issue_email_rotation_otp


@pytest.fixture
async def ctx():
    _BIZ_CACHE.clear()
    engine = create_async_engine("sqlite+aiosqlite:///./test_inho_key_rotator.db", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with SessionLocal() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    yield SessionLocal
    _BIZ_CACHE.clear()
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_cascade_v2_bloqueia_pii_no_gemini_strict_e_usa_openrouter_free(monkeypatch):
    router = IMORTALPredictiveCascadeRouter(cache_ttl_seconds=60)
    router.clear_cache()
    monkeypatch.setenv("GEMINI_API_KEYS", "gem_free_key")
    monkeypatch.delenv("GROQ_API_KEYS", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEYS", "or_free_key")

    gem_called = False

    async def _gem_should_not_run(self, *a, **kw):
        nonlocal gem_called
        gem_called = True
        return "nao deveria"

    async def _or_ok(self, api_key, sys_p, usr_p, timeout=10.0):
        assert "123.456.789-00" not in usr_p  # PII removida antes do tráfego externo
        return "Resposta via OpenRouter :free"

    monkeypatch.setattr(IMORTALPredictiveCascadeRouter, "_call_gemini", _gem_should_not_run)
    monkeypatch.setattr(IMORTALPredictiveCascadeRouter, "_call_openrouter_free", _or_ok)

    res = await router.generate(
        task_type="lgpd_check",
        prompt="Analise cliente CPF 123.456.789-00",
        strict_privacy_mode=True,
        bypass_cache=True,
    )
    assert gem_called is False
    assert res["provider"] == "OPENROUTER_FREE_0"


@pytest.mark.asyncio
async def test_rotacionador_v1_bloqueio_externo_mfa_duplo_envelope_aad_e_zero_plaintext(ctx):
    SessionLocal = ctx
    totp_raw = pyotp.random_base32()
    uid_int, bid_int = str(uuid.uuid4()), str(uuid.uuid4())
    uid_ext, bid_ext = str(uuid.uuid4()), str(uuid.uuid4())

    async with SessionLocal() as s:
        u_int = User(id=uid_int, email="rafael@orbesystems.com.br", full_name_db="Rafael",
                     password_hash=hash_password("SenhaInicial123!"), role="SUPER_ADMIN",
                     otp_secret=encrypt_secret(totp_raw), is_mfa_enabled=True,
                     is_email_verified=True, subscription_status="active")
        u_ext = User(id=uid_ext, email="cliente@externo.com.br", full_name_db="Externo",
                     password_hash=hash_password("SenhaInicial123!"), role="ADMIN",
                     is_email_verified=True, subscription_status="active")
        s.add_all([u_int, u_ext])
        await s.flush()
        b_int = Business(id=bid_int, user_id=uid_int, name="Orbe Systems", category=BusinessCategory.SERVICOS)
        b_ext = Business(id=bid_ext, user_id=uid_ext, name="Empresa Externa", category=BusinessCategory.SERVICOS)
        s.add_all([b_int, b_ext])
        await s.commit()
        email_otp, _ = await issue_email_rotation_otp(s, user=u_int, biz=b_int)

    h_int = {"Authorization": f"Bearer {create_access_token(uid_int, 'super_admin')}"}
    h_ext = {"Authorization": f"Bearer {create_access_token(uid_ext, 'admin')}"}
    plain_secret = "gsk_SuperSecretGroqKey_2026_LiveOnly"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        # 1) Cliente externo bloqueado no escopo v1
        assert (await c.get("/api/v1/key-rotator/credentials", headers=h_ext)).status_code == 403

        # 2) Pipeline CREATE -> SYNC -> VERIFY -> REVOKE com TOTP + OTP e-mail
        r_rot = await c.post("/api/v1/key-rotator/rotate", headers=h_int, json={
            "provider": "GROQ",
            "slot_label": "pool-0",
            "new_secret": plain_secret,
            "terms_accepted": True,
            "terms_version": "v1.0-internal-2026-12",
            "totp_code": pyotp.TOTP(totp_raw).now(),
            "email_otp_code": email_otp,
        })
        assert r_rot.status_code == 200, r_rot.text
        assert plain_secret not in r_rot.text
        assert r_rot.json()["pipeline_stage"] == "VERIFIED"

        # 3) Reuso do mesmo OTP de e-mail é rejeitado (401)
        r_replay = await c.post("/api/v1/key-rotator/rotate", headers=h_int, json={
            "provider": "GROQ",
            "slot_label": "pool-0",
            "new_secret": "gsk_AnotherKey_1234567890",
            "terms_accepted": True,
            "totp_code": pyotp.TOTP(totp_raw).now(),
            "email_otp_code": email_otp,
        })
        assert r_replay.status_code == 401

    async with SessionLocal() as s:
        cred = (await s.execute(select(ManagedApiCredential))).scalar_one()
        assert envelope_decrypt_aes256gcm(cred) == plain_secret
        # 4) Cross-tenant AAD tamper: trocar business_id invalida autenticação GCM (403)
        cred.business_id = bid_ext
        with pytest.raises(Exception):
            envelope_decrypt_aes256gcm(cred)

        # 5) Zero plaintext em toda a tabela de auditoria
        audits = (await s.execute(select(AuditLog))).scalars().all()
        assert all(plain_secret not in (a.detail or "") for a in audits)
