"""
Security Regression Suite — Lote 1 (Manual 51 / Revisão 04-12-2026)
Valida todos os itens P0 e P1:
  - P0 Cripto: MultiFernet 100% desacoplado de SECRET_KEY
  - P0 Auth (#2): Dono da plataforma exclusivamente por role super_admin (sem e-mail hardcoded)
  - P1 (#3): DEBUG=False por padrão e guard de boot em produção
  - P1 (#5): Webhook WhatsApp fail-closed (sem segredo -> False / 503)
  - P1 (#7): RBAC estrito (.lower(), require_super_admin, require_admin, VIEWER somente-leitura)
  - P1 (#8): Revogação persistente no banco (sobrevive a restart) + cookie Path=/api/v1/auth + bloqueio de cookie refresh fora de /auth
  - P1 (#9): ENFORCE_ADMIN_MFA exige TOTP apenas para admin/super_admin, mantendo operadores/clientes livres
  - P1 (#10): CORS bloqueia domínios curinga inho-frontend*.vercel.app e aceita domínios oficiais
"""
import hashlib
import hmac
import uuid

from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.config import Settings
from core.deps import _USER_CACHE
from core.security import create_access_token, decrypt_secret, encrypt_secret, hash_password
from core.token_blacklist import token_blacklist
from db.session import Base, get_db
from main import app
from models.models import Business, BusinessCategory, User, UserRole
from routers.admin import _is_platform_owner
from services.ai_agent import verify_whatsapp_webhook_signature

TEST_DB_URL = "sqlite+aiosqlite:///./test_security_lote1.db"


@pytest.fixture
async def db_session():
    _USER_CACHE.clear()
    token_blacklist._revoked_hashes.clear()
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
    await engine.dispose()


def test_p1_3_config_defaults_and_production_boot_guard(monkeypatch):
    monkeypatch.delenv("DEBUG", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("FERNET_KEYS", raising=False)

    default_cfg = Settings(_env_file=None)
    assert default_cfg.DEBUG is False

    # DEBUG=True em produção deve impedir o boot
    with pytest.raises(RuntimeError, match="DEBUG=True"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=True,
            SECRET_KEY="a" * 64,
            FERNET_KEYS=Fernet.generate_key().decode(),
            DATABASE_URL="postgresql+asyncpg://u:p@localhost:5432/db",
        ).validate_production_security()

    # SECRET_KEY padrão/fraca em produção deve impedir o boot
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=False,
            SECRET_KEY="CHANGE_ME_IN_PRODUCTION_USE_OPENSSL_RAND",
            FERNET_KEYS=Fernet.generate_key().decode(),
            DATABASE_URL="postgresql+asyncpg://u:p@localhost:5432/db",
        ).validate_production_security()

    # FERNET_KEYS ausente em produção deve impedir o boot
    with pytest.raises(RuntimeError, match="FERNET_KEYS"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            DEBUG=False,
            SECRET_KEY="a" * 64,
            FERNET_KEYS="",
            DATABASE_URL="postgresql+asyncpg://u:p@localhost:5432/db",
        ).validate_production_security()


def test_p0_multifernet_decoupled_from_secret_key(monkeypatch):
    dedicated_fernet = Fernet.generate_key().decode()
    monkeypatch.setenv("FERNET_KEYS", dedicated_fernet)

    from core import config as cfg_mod
    old_jwt_secret = cfg_mod.settings.SECRET_KEY
    try:
        cfg_mod.settings.SECRET_KEY = "jwt-secret-key-version-1-" + ("x" * 32)
        ciphertext = encrypt_secret("totp-seed-JBSWY3DPEHPK3PXP")
        assert ciphertext != "totp-seed-JBSWY3DPEHPK3PXP"

        # Girar SECRET_KEY de JWT NÃO pode afetar a descriptografia do cofre Fernet
        cfg_mod.settings.SECRET_KEY = "jwt-secret-key-version-2-rotated-" + ("y" * 32)
        assert decrypt_secret(ciphertext) == "totp-seed-JBSWY3DPEHPK3PXP"
    finally:
        cfg_mod.settings.SECRET_KEY = old_jwt_secret


def test_p0_2_platform_owner_by_super_admin_role_only():
    # Mesmo com o e-mail do fundador, papel 'admin' comum NÃO é dono global
    spoof_or_tenant_admin = User(
        id=str(uuid.uuid4()),
        email="rafael@orbesystems.com.br",
        password_hash="x",
        role="admin",
    )
    assert _is_platform_owner(spoof_or_tenant_admin) is False

    real_owner = User(
        id=str(uuid.uuid4()),
        email="rafael@orbesystems.com.br",
        password_hash="x",
        role="SUPER_ADMIN",
    )
    assert _is_platform_owner(real_owner) is True


def test_p1_5_whatsapp_webhook_fail_closed(monkeypatch):
    body = b'{"phone":"5551999999999","incoming_message":"oi"}'
    monkeypatch.delenv("WHATSAPP_WEBHOOK_SECRET", raising=False)
    assert verify_whatsapp_webhook_signature(body, None) is False
    assert verify_whatsapp_webhook_signature(body, "sha256=deadbeef") is False

    secret = "wh-secret-256-bit-key"
    monkeypatch.setenv("WHATSAPP_WEBHOOK_SECRET", secret)
    valid_sig = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    assert verify_whatsapp_webhook_signature(body, None) is False
    assert verify_whatsapp_webhook_signature(body, "sha256=0000") is False
    assert verify_whatsapp_webhook_signature(body, f"sha256={valid_sig}") is True


@pytest.mark.asyncio
async def test_p1_7_rbac_viewer_readonly_and_strict_admin_guards(db_session: AsyncSession):
    admin_id = str(uuid.uuid4())
    viewer_id = str(uuid.uuid4())
    user_basic_id = str(uuid.uuid4())
    super_id = str(uuid.uuid4())

    admin_user = User(
        id=admin_id,
        email="coohrreios_like@orbesystems.com.br",
        password_hash=hash_password("Senha123!"),
        role="admin",  # lowercase como coohrreiosbr no banco
        subscription_status="active",
        is_email_verified=True,
    )
    viewer_user = User(
        id=viewer_id,
        email="viewer@orbesystems.com.br",
        password_hash=hash_password("Senha123!"),
        role="VIEWER",  # uppercase enum Postgres
        subscription_status="active",
        is_email_verified=True,
    )
    basic_user = User(
        id=user_basic_id,
        email="basic@orbesystems.com.br",
        password_hash=hash_password("Senha123!"),
        role="user",
        subscription_status="active",
        is_email_verified=True,
    )
    super_user = User(
        id=super_id,
        email="root@orbesystems.com.br",
        password_hash=hash_password("Senha123!"),
        role="SUPER_ADMIN",
        subscription_status="active",
        is_email_verified=True,
    )
    biz = Business(
        id=str(uuid.uuid4()),
        user_id=admin_id,
        name="Coop RBAC Test",
        category=BusinessCategory.COOPERATIVA,
        cooperativa_module_enabled=True,
    )
    db_session.add_all([admin_user, viewer_user, basic_user, super_user])
    await db_session.flush()
    db_session.add(biz)
    await db_session.commit()

    viewer_tok = create_access_token(viewer_id, "VIEWER")
    basic_tok = create_access_token(user_basic_id, "user")
    admin_tok = create_access_token(admin_id, "admin")
    super_tok = create_access_token(super_id, "SUPER_ADMIN")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. VIEWER bloqueado de criar/apagar cooperado (403)
        r_viewer_post = await client.post(
            "/api/v1/crm/cooperados/",
            headers={"Authorization": f"Bearer {viewer_tok}"},
            json={"name": "Tentativa Viewer", "document": "12345678901"},
        )
        assert r_viewer_post.status_code == 403

        r_viewer_del = await client.delete(
            f"/api/v1/crm/cooperados/{uuid.uuid4()}",
            headers={"Authorization": f"Bearer {viewer_tok}"},
        )
        assert r_viewer_del.status_code == 403

        # 2. role='user' bloqueado em rota require_admin (/api/v1/admin/stats -> 403)
        r_basic_admin = await client.get(
            "/api/v1/admin/stats",
            headers={"Authorization": f"Bearer {basic_tok}"},
        )
        assert r_basic_admin.status_code == 403

        # 3. role='admin' (minúsculo, igual COOHRREIOS BR) acessa stats do próprio tenant (200), mas NÃO troca role global (403)
        r_tenant_admin = await client.get(
            "/api/v1/admin/stats",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        assert r_tenant_admin.status_code == 200
        assert r_tenant_admin.json()["total_users"] == 1  # isolado no tenant

        r_tenant_escalate = await client.patch(
            f"/api/v1/admin/users/{viewer_id}/role",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"role": "admin"},
        )
        assert r_tenant_escalate.status_code == 403

        # 4. SUPER_ADMIN enxerga todos os 4 usuários globalmente
        r_super_stats = await client.get(
            "/api/v1/admin/stats",
            headers={"Authorization": f"Bearer {super_tok}"},
        )
        assert r_super_stats.status_code == 200
        assert r_super_stats.json()["total_users"] == 4


@pytest.mark.asyncio
async def test_p1_8_persistent_logout_revocation_and_cookie_path_isolation(db_session: AsyncSession, monkeypatch):
    monkeypatch.setenv("ENFORCE_MANDATORY_MFA", "false")
    monkeypatch.setenv("ENFORCE_ADMIN_MFA", "false")
    uid = str(uuid.uuid4())
    email = "sessao@orbesystems.com.br"
    user = User(
        id=uid,
        email=email,
        password_hash=hash_password("SenhaForte123!"),
        role="ADMIN",
        subscription_status="active",
        is_email_verified=True,
    )
    db_session.add(user)
    await db_session.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_login = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "SenhaForte123!"},
        )
        assert r_login.status_code == 200
        access_tok = r_login.json()["access_token"]
        set_cookie_hdr = r_login.headers.get("set-cookie", "")
        assert "Path=/api/v1/auth" in set_cookie_hdr
        assert "HttpOnly" in set_cookie_hdr or "httponly" in set_cookie_hdr.lower()

        refresh_cookie = r_login.cookies.get("inho_refresh_token")
        assert refresh_cookie

        # Cookie de refresh NÃO pode autenticar rotas gerais sem Bearer JWT
        r_cookie_only = await client.get(
            "/api/v1/admin/stats",
            cookies={"inho_refresh_token": refresh_cookie},
        )
        assert r_cookie_only.status_code == 401

        # Logout revoga access + refresh no banco
        r_logout = await client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {access_tok}"},
            cookies={"inho_refresh_token": refresh_cookie},
        )
        assert r_logout.status_code == 204

        # Simula restart do container limpando 100% da memória local
        token_blacklist._revoked_hashes.clear()

        # Mesmo após restart, o banco bloqueia tanto o access_token quanto o refresh_token!
        r_after_restart = await client.get(
            "/api/v1/admin/stats",
            headers={"Authorization": f"Bearer {access_tok}"},
        )
        assert r_after_restart.status_code == 401

        r_refresh_after_restart = await client.post(
            "/api/v1/auth/refresh",
            cookies={"inho_refresh_token": refresh_cookie},
        )
        assert r_refresh_after_restart.status_code == 401


@pytest.mark.asyncio
async def test_p1_9_hybrid_mfa_super_admin_mandatory_and_clients_optional(db_session: AsyncSession, monkeypatch):
    import pyotp

    monkeypatch.setenv("ENFORCE_MANDATORY_MFA", "false")
    monkeypatch.setenv("ENFORCE_ADMIN_MFA", "true")

    op_user = User(
        id=str(uuid.uuid4()),
        email="op_livre@orbesystems.com.br",
        password_hash=hash_password("SenhaOp123!"),
        role="operator",
        subscription_status="active",
        is_email_verified=True,
        is_mfa_enabled=False,
    )
    viewer_user = User(
        id=str(uuid.uuid4()),
        email="viewer_livre@orbesystems.com.br",
        password_hash=hash_password("SenhaView123!"),
        role="VIEWER",
        subscription_status="active",
        is_email_verified=True,
        is_mfa_enabled=False,
    )
    tenant_adm_user = User(
        id=str(uuid.uuid4()),
        email="adm_tenant@orbesystems.com.br",
        password_hash=hash_password("SenhaAdm123!"),
        role="ADMIN",
        subscription_status="active",
        is_email_verified=True,
        is_mfa_enabled=False,
    )
    super_adm_user = User(
        id=str(uuid.uuid4()),
        email="root_super@orbesystems.com.br",
        password_hash=hash_password("SenhaRoot123!"),
        role="SUPER_ADMIN",
        subscription_status="active",
        is_email_verified=True,
        is_mfa_enabled=False,
    )
    db_session.add_all([op_user, viewer_user, tenant_adm_user, super_adm_user])
    await db_session.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Clientes do tenant (admin, operator, viewer) entram direto sem fricção de TOTP quando opcional desativado
        for em, pw in [
            ("op_livre@orbesystems.com.br", "SenhaOp123!"),
            ("viewer_livre@orbesystems.com.br", "SenhaView123!"),
            ("adm_tenant@orbesystems.com.br", "SenhaAdm123!"),
        ]:
            r_cli = await client.post("/api/v1/auth/login", json={"email": em, "password": pw})
            assert r_cli.status_code == 200, f"Falha para {em}: {r_cli.text}"
            assert r_cli.json().get("access_token")

        # 2. SUPER_ADMIN da plataforma sem 2FA recebe 403 MFA_ENROLLMENT_REQUIRED com QR Code
        r_root = await client.post(
            "/api/v1/auth/login",
            json={"email": "root_super@orbesystems.com.br", "password": "SenhaRoot123!"},
        )
        assert r_root.status_code == 403
        root_det = r_root.json()["detail"]
        assert root_det["code"] == "MFA_ENROLLMENT_REQUIRED"
        root_code = pyotp.TOTP(root_det["secret"]).now()
        r_root_confirm = await client.post(
            "/api/v1/auth/mfa/enroll-confirm",
            json={"mfa_enrollment_token": root_det["mfa_enrollment_token"], "code": root_code},
        )
        assert r_root_confirm.status_code == 200
        assert r_root_confirm.json()["requires_password_change"] is False
        root_tok = r_root_confirm.json()["access_token"]

        # SUPER_ADMIN NÃO pode desativar o 2FA obrigatório (403 Forbidden)
        r_root_disable = await client.post(
            "/api/v1/auth/mfa/disable",
            headers={"Authorization": f"Bearer {root_tok}"},
            json={"password": "SenhaRoot123!"},
        )
        assert r_root_disable.status_code == 403

        # 3. Ciclo completo 100% opcional no painel do cliente (inclusive VIEWER e ADMIN de tenant)
        r_adm_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "adm_tenant@orbesystems.com.br", "password": "SenhaAdm123!"},
        )
        adm_tok = r_adm_login.json()["access_token"]

        r_st0 = await client.get("/api/v1/auth/mfa/status", headers={"Authorization": f"Bearer {adm_tok}"})
        assert r_st0.status_code == 200
        assert r_st0.json()["is_mfa_enabled"] is False
        assert r_st0.json()["is_mandatory"] is False

        # Gera QR Code em Configurações de Segurança (ainda não ativa antes do verify!)
        r_setup = await client.post("/api/v1/auth/mfa/setup", headers={"Authorization": f"Bearer {adm_tok}"})
        assert r_setup.status_code == 200
        setup_data = r_setup.json()
        assert setup_data["provisioning_uri"].startswith("otpauth://totp/")
        assert len(setup_data["backup_codes"]) == 8

        # Se cancelar antes de verificar o código, o login segue normal sem 2FA (zero lockout)
        r_still_free = await client.post(
            "/api/v1/auth/login",
            json={"email": "adm_tenant@orbesystems.com.br", "password": "SenhaAdm123!"},
        )
        assert r_still_free.status_code == 200

        # Confirma código de 6 dígitos -> ativa 2FA voluntário e invalida cache
        opt_code = pyotp.TOTP(setup_data["secret"]).now()
        r_verify = await client.post(
            "/api/v1/auth/mfa/verify",
            headers={"Authorization": f"Bearer {adm_tok}"},
            json={"code": opt_code},
        )
        assert r_verify.status_code == 200
        assert r_verify.json()["is_mfa_enabled"] is True

        # Agora o login cobra o 2FA (403 MFA_REQUIRED sem código, 200 OK com TOTP)
        r_mfa_req = await client.post(
            "/api/v1/auth/login",
            json={"email": "adm_tenant@orbesystems.com.br", "password": "SenhaAdm123!"},
        )
        assert r_mfa_req.status_code == 403
        assert r_mfa_req.json()["detail"] == "MFA_REQUIRED"

        r_mfa_ok = await client.post(
            "/api/v1/auth/login",
            json={"email": "adm_tenant@orbesystems.com.br", "password": "SenhaAdm123!", "mfa_code": opt_code},
        )
        assert r_mfa_ok.status_code == 200

        # Desativar exige senha atual ou código válido (senha errada -> 401)
        r_dis_bad = await client.post(
            "/api/v1/auth/mfa/disable",
            headers={"Authorization": f"Bearer {adm_tok}"},
            json={"password": "SenhaErrada999"},
        )
        assert r_dis_bad.status_code == 401

        r_dis_ok = await client.post(
            "/api/v1/auth/mfa/disable",
            headers={"Authorization": f"Bearer {adm_tok}"},
            json={"password": "SenhaAdm123!"},
        )
        assert r_dis_ok.status_code == 200
        assert r_dis_ok.json()["is_mfa_enabled"] is False

        # Volta a logar sem 2FA imediatamente
        r_free_again = await client.post(
            "/api/v1/auth/login",
            json={"email": "adm_tenant@orbesystems.com.br", "password": "SenhaAdm123!"},
        )
        assert r_free_again.status_code == 200


@pytest.mark.asyncio
async def test_p1_10_cors_blocks_wildcard_vercel_subdomains():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_evil = await client.options(
            "/health",
            headers={
                "Origin": "https://inho-frontend-evil-attacker.vercel.app",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert r_evil.headers.get("access-control-allow-origin") is None

        r_good = await client.options(
            "/health",
            headers={
                "Origin": "https://inho.orbesystems.com.br",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert r_good.headers.get("access-control-allow-origin") == "https://inho.orbesystems.com.br"
