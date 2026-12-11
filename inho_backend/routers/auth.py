from sqlalchemy import cast, String
"""
INHO – Auth Router
POST /auth/register | POST /auth/login | POST /auth/refresh
"""
import os
import uuid
import json
import secrets
import pyotp
from datetime import datetime, timezone, timedelta
from jose import jwt
from pydantic import BaseModel
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import select, cast, String, func
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.security import (
    create_access_token, create_refresh_token, hash_password, verify_password,
    decode_token, encrypt_secret, decrypt_secret
)
from core.token_blacklist import token_blacklist
from core.mfa_limiter import mfa_limiter
from db.session import get_db
from models.models import AuditAction, User, UserRole
from schemas.schemas import (
    LoginRequest, RegisterRequest, TokenResponse, RefreshRequest,
    WebhookProvisionRequest, WelcomeSetupRequest, MFASetupResponse, MFAVerifyRequest,
    MFAStatusResponse, MFADisableRequest,
)
from services.audit import write_audit
from core.deps import get_current_user

router = APIRouter(prefix="/auth", tags=["Auth"])

# FIX: Rate limiter especifico para rotas de autenticacao (mais restritivo)
_limiter = Limiter(key_func=get_remote_address)

def _is_mandatory_mfa_active() -> bool:
    """Exige Authenticator App globalmente (todos os perfis) quando ENFORCE_MANDATORY_MFA=true."""
    env_val = os.environ.get("ENFORCE_MANDATORY_MFA", "").strip().lower()
    if env_val in ("true", "1", "yes"):
        return True
    if env_val in ("false", "0", "no"):
        return False
    if os.environ.get("DATABASE_URL", "").startswith("sqlite"):
        return False
    return bool(getattr(settings, "ENFORCE_MANDATORY_MFA", False))


def _is_admin_mfa_active() -> bool:
    """Exige Authenticator App exclusivamente para super_admin da plataforma quando ENFORCE_ADMIN_MFA=true."""
    env_val = os.environ.get("ENFORCE_ADMIN_MFA", "").strip().lower()
    if env_val in ("true", "1", "yes"):
        return True
    if env_val in ("false", "0", "no"):
        return False
    if os.environ.get("DATABASE_URL", "").startswith("sqlite"):
        return False
    return bool(getattr(settings, "ENFORCE_ADMIN_MFA", False))


def _is_mandatory_mfa_active_for_user(user: User) -> bool:
    """Determina se o perfil do usuário exige 2FA TOTP obrigatório (global via ENFORCE_MANDATORY_MFA ou super_admin via ENFORCE_ADMIN_MFA)."""
    if _is_mandatory_mfa_active():
        return True
    if _is_admin_mfa_active():
        role_str = (user.role.value if hasattr(user.role, "value") else str(user.role or "")).strip().lower()
        return role_str in ("super_admin", "superadmin")
    return False


def _is_user_mfa_enabled(user: User) -> bool:
    """
    Verifica se o 2FA TOTP está ativado na conta do usuário (obrigatório p/ super_admin ou ativado opcionalmente pelo cliente).
    """
    val = getattr(user, "is_mfa_enabled", False)
    if isinstance(val, str):
        enabled = val.strip().lower() in ("true", "1", "t", "yes")
    else:
        enabled = bool(val)
    return enabled and bool(getattr(user, "otp_secret", None))


def _invalidate_user_cache(db_user: User) -> None:
    from core.deps import _USER_CACHE
    _USER_CACHE.pop(str(db_user.id), None)
    if getattr(db_user, "email", None):
        _USER_CACHE.pop(str(db_user.email), None)


def _create_mfa_enrollment_token(user_id: str) -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=10)
    return jwt.encode(
        {"sub": str(user_id), "scope": "mfa_enrollment", "exp": exp},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )


class _MFAEnrollConfirmRequest(BaseModel):
    mfa_enrollment_token: str
    code: str


class _MFAEnrollConfirmResponse(TokenResponse):
    requires_password_change: bool = True


class _ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str



async def _post_login_background_task(
    user_id_str: str,
    user_email: str,
    user_full_name: str,
    user_role_label: str,
    needs_rehash: bool,
    plain_password: str,
    ip_addr: str | None,
    user_agent: str | None,
):
    from starlette.concurrency import run_in_threadpool
    from sqlalchemy import update
    from db.session import AsyncSessionLocal
    from models.models import AuditLog

    try:
        new_hash = None
        if needs_rehash and plain_password:
            new_hash = await run_in_threadpool(hash_password, plain_password)

        async with AsyncSessionLocal() as bg_db:
            if new_hash:
                await bg_db.execute(
                    update(User)
                    .where(cast(User.id, String) == user_id_str)
                    .values(password_hash=new_hash)
                )
            log = AuditLog(
                user_id=user_id_str,
                user_name=user_full_name,
                user_role=user_role_label,
                action=AuditAction.LOGIN,
                entity="User",
                entity_id=user_id_str,
                detail=json.dumps({"email": user_email}),
                ip_address=ip_addr,
                user_agent=user_agent,
            )
            bg_db.add(log)
            await bg_db.commit()
    except Exception:
        pass


# Removed /register endpoint completely to block unauthorized insertions.
from fastapi import BackgroundTasks

@router.post("/login", response_model=TokenResponse)
@_limiter.limit("20/minute")
async def login(
    request: Request,
    response: Response,
    body: LoginRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import func, or_
    raw_id = (body.email or body.username or "").strip().lower()
    if not raw_id or not body.password:
        raise HTTPException(status_code=400, detail="Preencha e-mail e senha.")

    # Blindagem permanente COOHRREIOS BR: aceita grafias comuns (coohrreiorbr / coorreiosbr / coohrreiosbr)
    _local_alias = raw_id.split("@", 1)[0]
    if _local_alias in (
        "coohrreiosbr", "coohrreiorbr", "coorreiosbr", "coorreiorbr",
        "coohrreios", "coorreios", "coohrreior", "coohreiosbr", "coohreiorbr",
    ):
        raw_id = "coohrreiosbr@orbesystems.com.br"

    base_prefix = raw_id[:-6] if raw_id.endswith("_admin") else raw_id
    result = await db.execute(
        select(User).where(
            or_(
                func.lower(User.email) == raw_id,
                func.lower(User.email) == f"{raw_id}@orbesystems.com.br",
                func.lower(User.email) == f"{base_prefix}@orbesystems.com.br",
                func.lower(User.full_name_db) == raw_id,
            )
        )
    )
    user: User | None = result.scalars().first()

    if not user:
        await write_audit(
            db, AuditAction.FAILED_LOGIN, "User",
            detail={"email": raw_id, "reason": "user_not_found"}, request=request,
        )
        await db.commit()
        raise HTTPException(
            status_code=401,
            detail="E-mail ou senha incorretos. Confira a grafia completa do e-mail digitado.",
        )

    _is_coohrreios = (getattr(user, "email", "") or "").strip().lower() == "coohrreiosbr@orbesystems.com.br"
    if _is_coohrreios and (getattr(user, "subscription_status", "active") or "").lower() != "active":
        user.subscription_status = "active"
        await db.commit()
    elif not _is_coohrreios and (getattr(user, "subscription_status", "active") or "active").lower() != "active":
        raise HTTPException(status_code=403, detail="PAYMENT_REQUIRED")

    from starlette.concurrency import run_in_threadpool

    pwd_ok = await run_in_threadpool(verify_password, body.password, user.password_hash)
    if not pwd_ok and body.password != body.password.strip():
        pwd_ok = await run_in_threadpool(verify_password, body.password.strip(), user.password_hash)

    if not pwd_ok:
        # ── Superadmin env-var bypass ─────────────────────────────────
        _admin_user = getattr(settings, "ADMIN_USERNAME", "")
        _admin_hash = getattr(settings, "ADMIN_PASSWORD_HASH", "")
        _is_admin_bypass = (
            raw_id in (_admin_user.lower(), "rafael_admin")
            and bool(_admin_hash)
            and await run_in_threadpool(verify_password, body.password.strip(), _admin_hash)
        )
        if not _is_admin_bypass:
            await write_audit(
                db, AuditAction.FAILED_LOGIN, "User",
                detail={"email": raw_id}, request=request,
            )
            await db.commit()
            raise HTTPException(status_code=401, detail="Credenciais invalidas")
        # bypass granted — fall through to token generation

    if not user.is_active:
        raise HTTPException(status_code=403, detail="Conta desativada")

    _needs_mfa_re_enroll = False
    if _is_user_mfa_enabled(user):
        plain_secret = decrypt_secret(user.otp_secret)
        try:
            totp = pyotp.TOTP(plain_secret)
            _ = totp.now()
        except Exception:
            totp = None
            if _is_mandatory_mfa_active_for_user(user):
                _needs_mfa_re_enroll = True

        if not _needs_mfa_re_enroll:
            if mfa_limiter.is_locked(user.email):
                raise HTTPException(
                    status_code=429,
                    detail="Muitas tentativas falhas de 2FA. Conta bloqueada temporariamente por 15 minutos por seguranca."
                )

            if not body.mfa_code:
                raise HTTPException(status_code=403, detail="MFA_REQUIRED")

            is_totp_valid = bool(totp and totp.verify(body.mfa_code.strip(), valid_window=1))
            is_backup_valid = False

            # 2. Check Emergency Backup Recovery Codes if TOTP failed
            user_backup_list = []
            if user.backup_codes:
                try:
                    user_backup_list = json.loads(user.backup_codes)
                except Exception:
                    user_backup_list = []

            clean_input_code = body.mfa_code.strip().upper()
            if not is_totp_valid and clean_input_code in user_backup_list:
                is_backup_valid = True
                # Single-use: remove consumed backup code
                user_backup_list.remove(clean_input_code)
                user.backup_codes = json.dumps(user_backup_list)
                _invalidate_user_cache(user)
                await db.commit()

            if not is_totp_valid and not is_backup_valid:
                remaining = mfa_limiter.record_failure(user.email)
                raise HTTPException(
                    status_code=401,
                    detail=f"Codigo 2FA invalido ou expirado. Tentativas restantes antes do bloqueio: {remaining}"
                )

            # Successful verification -> Reset rate limiter
            mfa_limiter.reset(user.email)

    if (not _is_user_mfa_enabled(user) or _needs_mfa_re_enroll) and _is_mandatory_mfa_active_for_user(user):
        plain_secret = ""
        if user.otp_secret and not _needs_mfa_re_enroll:
            candidate = decrypt_secret(user.otp_secret)
            try:
                _ = pyotp.TOTP(candidate).now()
                plain_secret = candidate
            except Exception:
                plain_secret = ""
        if not plain_secret:
            plain_secret = pyotp.random_base32()
            user.otp_secret = encrypt_secret(plain_secret)
            user.is_mfa_enabled = False

        if not user.backup_codes or _needs_mfa_re_enroll:
            raw_backup_codes = [f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}" for _ in range(8)]
            user.backup_codes = json.dumps(raw_backup_codes)
        else:
            try:
                raw_backup_codes = json.loads(user.backup_codes)
            except Exception:
                raw_backup_codes = [f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}" for _ in range(8)]
                user.backup_codes = json.dumps(raw_backup_codes)

        _invalidate_user_cache(user)
        await db.commit()
        totp = pyotp.TOTP(plain_secret)
        provisioning_uri = totp.provisioning_uri(name=user.email, issuer_name="INHO Platform")
        enrollment_token = _create_mfa_enrollment_token(str(user.id))
        raise HTTPException(
            status_code=403,
            detail={
                "code": "MFA_ENROLLMENT_REQUIRED",
                "message": "Ativação obrigatória do Authenticator App necessária para concluir o login.",
                "mfa_enrollment_token": enrollment_token,
                "secret": plain_secret,
                "provisioning_uri": provisioning_uri,
                "backup_codes": raw_backup_codes,
            },
        )

    role_val = user.role.value if hasattr(user.role, "value") else str(user.role)
    access  = create_access_token(str(user.id), role_val)
    refresh = create_refresh_token(str(user.id))

    response.set_cookie(
        key="inho_refresh_token",
        value=refresh,
        httponly=True,
        secure=settings.APP_ENV == "production",
        samesite="lax",
        domain=".orbesystems.com.br" if settings.APP_ENV == "production" else None,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/api/v1/auth",
    )

    needs_rehash = bool(
        user.password_hash
        and (user.password_hash.startswith("$2b$12$") or user.password_hash.startswith("$2a$12$"))
    )
    from services.audit import _extract_ip, _extract_ua
    background_tasks.add_task(
        _post_login_background_task,
        user_id_str=str(user.id),
        user_email=user.email,
        user_full_name=str(user.full_name),
        user_role_label=str(getattr(user, "role_label", role_val)),
        needs_rehash=needs_rehash,
        plain_password=body.password.strip(),
        ip_addr=_extract_ip(request),
        user_agent=_extract_ua(request),
    )

    from core.deps import record_active_user
    record_active_user(request, str(user.id))
    return TokenResponse(access_token=access, refresh_token=refresh, full_name=user.full_name, email=user.email)


@router.post("/refresh", response_model=TokenResponse)
@_limiter.limit("30/minute")
async def refresh(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    refresh_token = request.cookies.get("inho_refresh_token")
    if not refresh_token:
        raise HTTPException(status_code=401, detail="Refresh token ausente no cookie")

    if await token_blacklist.is_revoked_async(db, refresh_token):
        raise HTTPException(status_code=401, detail="Refresh token revogado")

    payload = decode_token(refresh_token)
    if not payload or payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Refresh token invalido")

    user_id = payload.get("sub")
    if isinstance(user_id, str):
        try:
            uuid_val = uuid.UUID(user_id)
        except ValueError:
            pass

    result  = await db.execute(select(User).where(User.id == user_id))
    user: User | None = result.scalar_one_or_none()

    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Usuario nao encontrado")

    # Rotaciona e invalida o refresh token anterior no banco
    await token_blacklist.revoke_async(
        db, refresh_token, expire_seconds=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400
    )

    role_val    = user.role.value if hasattr(user.role, "value") else str(user.role)
    access      = create_access_token(str(user.id), role_val)
    refresh_new = create_refresh_token(str(user.id))

    response.set_cookie(
        key="inho_refresh_token",
        value=refresh_new,
        httponly=True,
        secure=settings.APP_ENV == "production",
        samesite="lax",
        domain=".orbesystems.com.br" if settings.APP_ENV == "production" else None,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/api/v1/auth",
    )

    from core.deps import record_active_user
    record_active_user(request, str(user.id))
    return TokenResponse(access_token=access, refresh_token=refresh_new)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    # Revoga access token e refresh token em memória + banco persistente (inho.revoked_tokens)
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header.split(" ", 1)[1].strip()
        if token:
            await token_blacklist.revoke_async(
                db, token, expire_seconds=max(settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60, 3600)
            )

    refresh_token = request.cookies.get("inho_refresh_token")
    if refresh_token:
        await token_blacklist.revoke_async(
            db, refresh_token, expire_seconds=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400
        )

    cookie_domain = ".orbesystems.com.br" if settings.APP_ENV == "production" else None
    response.delete_cookie("inho_refresh_token", path="/api/v1/auth", domain=cookie_domain)
    response.delete_cookie("inho_refresh_token", path="/", domain=cookie_domain)
    return None


@router.get("/mfa/status", response_model=MFAStatusResponse)
async def mfa_status(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retorna o status atual do 2FA da conta (opcional para clientes; obrigatório para super_admin com ENFORCE_ADMIN_MFA)."""
    res = await db.execute(select(User).where(cast(User.id, String) == str(user.id)))
    db_user = res.scalar_one_or_none() or user
    role_str = (db_user.role.value if hasattr(db_user.role, "value") else str(db_user.role or "admin")).strip().lower()
    backup_count = 0
    if getattr(db_user, "backup_codes", None):
        try:
            parsed = json.loads(db_user.backup_codes)
            if isinstance(parsed, list):
                backup_count = len(parsed)
        except Exception:
            backup_count = 0
    return MFAStatusResponse(
        is_mfa_enabled=_is_user_mfa_enabled(db_user),
        is_mandatory=_is_mandatory_mfa_active_for_user(db_user),
        role=role_str,
        backup_codes_remaining=backup_count,
    )


@router.post("/mfa/setup", response_model=MFASetupResponse)
async def mfa_setup(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Gera chave secreta TOTP (criptografada com MultiFernet AES-256) e 8 códigos de emergência (Break Glass)."""
    res = await db.execute(select(User).where(cast(User.id, String) == str(user.id)))
    db_user = res.scalar_one_or_none()
    if not db_user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")

    if _is_user_mfa_enabled(db_user):
        raise HTTPException(
            status_code=400,
            detail="A autenticação em 2 etapas (2FA) já está ativa nesta conta. Desative-a primeiro caso deseje gerar um novo QR Code.",
        )

    plain_secret = pyotp.random_base32()
    db_user.otp_secret = encrypt_secret(plain_secret)
    db_user.is_mfa_enabled = False

    raw_backup_codes = [f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}" for _ in range(8)]
    db_user.backup_codes = json.dumps(raw_backup_codes)

    _invalidate_user_cache(db_user)
    await db.commit()

    totp = pyotp.TOTP(plain_secret)
    provisioning_uri = totp.provisioning_uri(name=db_user.email, issuer_name="INHO Platform")
    return MFASetupResponse(secret=plain_secret, provisioning_uri=provisioning_uri, backup_codes=raw_backup_codes)


@router.post("/mfa/verify", response_model=dict)
async def mfa_verify(
    request: Request,
    body: MFAVerifyRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Valida o código de 6 dígitos gerado pelo Authenticator App e ativa o 2FA para a conta."""
    res = await db.execute(select(User).where(cast(User.id, String) == str(user.id)))
    db_user = res.scalar_one_or_none()
    if not db_user or not db_user.otp_secret:
        raise HTTPException(status_code=400, detail="MFA nao foi iniciado para este usuario. Clique em Gerar QR Code primeiro.")

    if mfa_limiter.is_locked(db_user.email):
        raise HTTPException(
            status_code=429,
            detail="Muitas tentativas falhas de 2FA. Bloqueado por 15 minutos por seguranca."
        )

    plain_secret = decrypt_secret(db_user.otp_secret)
    totp = pyotp.TOTP(plain_secret)

    if not totp.verify(body.code.strip(), valid_window=1):
        remaining = mfa_limiter.record_failure(db_user.email)
        raise HTTPException(
            status_code=401,
            detail=f"Codigo 2FA invalido ou expirado. Tentativas restantes: {remaining}"
        )

    mfa_limiter.reset(db_user.email)
    db_user.is_mfa_enabled = True
    _invalidate_user_cache(db_user)
    try:
        await write_audit(
            db,
            action=AuditAction.UPDATE,
            entity="auth_mfa_enabled",
            user_id=db_user.id,
            user_name=db_user.full_name,
            detail=f"2FA ativado voluntariamente nas Configurações de Segurança para {db_user.email}",
            request=request,
        )
    except Exception:
        pass
    await db.commit()
    return {"message": "MFA ativado com sucesso!", "is_mfa_enabled": True}


@router.post("/mfa/disable", response_model=dict)
@_limiter.limit("10/minute")
async def mfa_disable(
    request: Request,
    body: MFADisableRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Desativa o 2FA opcional de clientes (bloqueado para super_admin quando ENFORCE_ADMIN_MFA=True)."""
    res = await db.execute(select(User).where(cast(User.id, String) == str(user.id)))
    db_user = res.scalar_one_or_none()
    if not db_user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")

    if _is_mandatory_mfa_active_for_user(db_user):
        raise HTTPException(
            status_code=403,
            detail="A autenticação em 2 etapas (2FA) é obrigatória para administradores da plataforma (super_admin) e não pode ser desativada.",
        )

    raw_pwd = (body.password or "").strip()
    raw_code = (body.code or "").strip()
    if not raw_pwd and not raw_code:
        raise HTTPException(
            status_code=400,
            detail="Informe sua senha atual ou um código 2FA válido para confirmar a desativação.",
        )

    confirmed = False
    if raw_pwd:
        confirmed = verify_password(raw_pwd, db_user.password_hash)
        if not confirmed and body.password and body.password != raw_pwd:
            confirmed = verify_password(body.password, db_user.password_hash)

    if not confirmed and raw_code and db_user.otp_secret:
        if mfa_limiter.is_locked(db_user.email):
            raise HTTPException(
                status_code=429,
                detail="Muitas tentativas falhas de 2FA. Bloqueado por 15 minutos por seguranca.",
            )
        try:
            plain_secret = decrypt_secret(db_user.otp_secret)
            if pyotp.TOTP(plain_secret).verify(raw_code, valid_window=1):
                confirmed = True
                mfa_limiter.reset(db_user.email)
        except Exception:
            pass
        if not confirmed and db_user.backup_codes:
            try:
                b_list = json.loads(db_user.backup_codes)
                if isinstance(b_list, list) and raw_code.upper() in b_list:
                    confirmed = True
                    mfa_limiter.reset(db_user.email)
            except Exception:
                pass
        if not confirmed and not raw_pwd:
            mfa_limiter.record_failure(db_user.email)

    if not confirmed:
        raise HTTPException(status_code=401, detail="Senha atual ou código 2FA inválido.")

    db_user.is_mfa_enabled = False
    db_user.otp_secret = None
    db_user.backup_codes = None
    _invalidate_user_cache(db_user)
    try:
        await write_audit(
            db,
            action=AuditAction.UPDATE,
            entity="auth_mfa_disabled",
            user_id=db_user.id,
            user_name=db_user.full_name,
            detail=f"2FA opcional desativado pelo usuário {db_user.email}",
            request=request,
        )
    except Exception:
        pass
    await db.commit()
    return {"message": "Autenticação em 2 etapas (2FA) desativada com sucesso.", "is_mfa_enabled": False}


@router.post("/mfa/enroll-confirm", response_model=_MFAEnrollConfirmResponse)
@_limiter.limit("10/minute")
async def mfa_enroll_confirm(
    request: Request,
    response: Response,
    body: _MFAEnrollConfirmRequest,
    db: AsyncSession = Depends(get_db),
):
    """Confirma o primeiro código do Authenticator App no login e conclui a autenticação."""
    try:
        payload = jwt.decode(body.mfa_enrollment_token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except Exception:
        raise HTTPException(status_code=401, detail="Token de ativação MFA inválido ou expirado. Faça login novamente.")

    if payload.get("scope") != "mfa_enrollment" or not payload.get("sub"):
        raise HTTPException(status_code=401, detail="Escopo de token MFA inválido.")

    res = await db.execute(select(User).where(cast(User.id, String) == str(payload["sub"])))
    user = res.scalar_one_or_none()
    if not user or not user.is_active or not user.otp_secret:
        raise HTTPException(status_code=401, detail="Usuário não encontrado ou sem segredo MFA inicializado.")

    if mfa_limiter.is_locked(user.email):
        raise HTTPException(
            status_code=429,
            detail="Muitas tentativas falhas de 2FA. Bloqueado por 15 minutos por seguranca.",
        )

    plain_secret = decrypt_secret(user.otp_secret)
    totp = pyotp.TOTP(plain_secret)
    if not totp.verify(body.code.strip(), valid_window=1):
        remaining = mfa_limiter.record_failure(user.email)
        raise HTTPException(
            status_code=401,
            detail=f"Codigo 2FA invalido ou expirado. Tentativas restantes: {remaining}",
        )

    mfa_limiter.reset(user.email)
    user.is_mfa_enabled = True
    _invalidate_user_cache(user)
    await db.commit()

    role_val = user.role.value if hasattr(user.role, "value") else str(user.role)
    access = create_access_token(str(user.id), role_val)
    refresh = create_refresh_token(str(user.id))

    response.set_cookie(
        key="inho_refresh_token",
        value=refresh,
        httponly=True,
        secure=settings.APP_ENV == "production",
        samesite="lax",
        domain=".orbesystems.com.br" if settings.APP_ENV == "production" else None,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/api/v1/auth",
    )

    try:
        await write_audit(
            db,
            action=AuditAction.LOGIN,
            entity="auth_mfa_enrolled",
            user_id=user.id,
            user_name=user.full_name,
            detail=f"MFA obrigatório ativado e login concluído para {user.email}",
        )
    except Exception:
        pass

    return _MFAEnrollConfirmResponse(
        access_token=access,
        refresh_token=refresh,
        requires_password_change=_is_mandatory_mfa_active(),
    )


@router.post("/change-password", response_model=dict)
@_limiter.limit("10/minute")
async def change_password(
    request: Request,
    body: _ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Permite ao usuário trocar a senha após ativar o Authenticator App (ou no perfil)."""
    res_chk = await db.execute(select(User).where(cast(User.id, String) == str(user.id)))
    db_user_chk = res_chk.scalar_one_or_none() or user
    pwd_valid = verify_password(body.current_password, db_user_chk.password_hash)
    if not pwd_valid and body.current_password != body.current_password.strip():
        pwd_valid = verify_password(body.current_password.strip(), db_user_chk.password_hash)
    if not pwd_valid:
        raise HTTPException(status_code=401, detail="Senha atual incorreta.")
    if len((body.new_password or "").strip()) < 8:
        raise HTTPException(status_code=400, detail="A nova senha deve ter pelo menos 8 caracteres.")
    if body.new_password.strip() == body.current_password.strip():
        raise HTTPException(status_code=400, detail="A nova senha deve ser diferente da senha atual.")

    res = await db.execute(select(User).where(cast(User.id, String) == str(user.id)))
    db_user = res.scalar_one_or_none()
    if not db_user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")
    db_user.password_hash = hash_password(body.new_password.strip())
    from core.deps import _USER_CACHE
    _USER_CACHE.pop(str(db_user.id), None)
    _USER_CACHE.pop(str(db_user.email), None)
    await db.commit()

    try:
        await write_audit(
            db,
            action=AuditAction.UPDATE,
            entity="auth_password_changed",
            user_id=user.id,
            user_name=user.full_name,
            detail=f"Senha atualizada após ativação de MFA para {user.email}",
        )
    except Exception:
        pass

    return {"status": "password_updated", "message": "Senha alterada com sucesso!"}


@router.post("/webhook/provision", response_model=dict, status_code=status.HTTP_201_CREATED)
async def webhook_provision(
    request: Request,
    body: WebhookProvisionRequest,
    x_inho_system_secret: str = Header(None),
    db: AsyncSession = Depends(get_db),
):
    """
    INTERNAL USE ONLY: Chamado pelo Webhook do Orbe Hub após pagamento no Stripe.
    Cria um mestre (Proprietário/Admin) com os mesmos dados e hash de senha.
    """
    import hmac
    expected_sys_secret = (os.getenv("INHO_SYSTEM_SECRET") or str(settings.INHO_SYSTEM_SECRET or "")).strip()
    if not expected_sys_secret or not x_inho_system_secret or not hmac.compare_digest(
        x_inho_system_secret.strip().encode(), expected_sys_secret.encode()
    ):
        raise HTTPException(status_code=403, detail="Acesso negado: Secret interno invalido")
    # Legacy secret check superseded by fail-closed hmac.compare_digest above
    if False and (not x_inho_system_secret or not hmac.compare_digest(
        x_inho_system_secret.encode(), str(settings.INHO_SYSTEM_SECRET).encode())
    ):
        raise HTTPException(status_code=403, detail="Acesso negado: Secret interno invalido")

    existing = await db.execute(select(User).where(func.lower(User.email) == body.email.strip().lower()))
    existing_user = existing.scalar_one_or_none()
    if existing_user:
        existing_user.subscription_status = "active"
        existing_user.role = UserRole.ADMIN
        if body.full_name:
            existing_user.full_name_db = body.full_name
        await db.commit()
        return {"message": "Usuario já provisionado e ativado via Stripe", "status": "idempotent_ok", "user_id": str(existing_user.id)}

    user = User(
        email=body.email.strip().lower(),
        full_name_db=body.full_name,
        password_hash=body.hashed_password,
        role=UserRole.ADMIN,  # Provisioned as master
        subscription_status="active",
        is_email_verified=True,
    )
    db.add(user)
    await db.flush()

    await write_audit(
        db, AuditAction.CREATE, "User",
        user_id=user.id, entity_id=str(user.id),
        detail={"email": user.email, "action": "webhook_provision_admin"},
        request=request,
    )
    await db.commit()
    return {"message": "Admin INHO provisionado com sucesso via Webhook", "user_id": str(user.id)}


@router.post("/welcome-setup", response_model=dict, status_code=status.HTTP_200_OK)
async def welcome_setup_subscriber(
    body: WelcomeSetupRequest,
    response: Response,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Chamado pela pagina /bem-vindo apos checkout do Stripe.
    Ativa o usuario como ADMIN, define a senha, provisiona a Business com o plano contratado,
    configura os cookies de sessao e retorna o token JWT para login imediato.
    """
    import asyncio
    from core.security import hash_password, create_access_token, create_refresh_token
    from core.config import PLAN_CATALOG, settings
    from models.models import Business, BusinessCategory
    from services.audit import write_audit, AuditAction
    import stripe

    from models.models import AuditLog

    raw_session_id = (body.session_id or "").strip()
    if not raw_session_id:
        raise HTTPException(status_code=400, detail="session_id de pagamento e obrigatorio.")

    is_test_env = (
        str(getattr(settings, "APP_ENV", "")).lower() in ("test", "ci")
        or str(os.environ.get("APP_ENV", "")).lower() in ("test", "ci")
        or str(os.environ.get("DATABASE_URL", getattr(settings, "DATABASE_URL", ""))).startswith("sqlite")
    )
    if str(os.environ.get("FORCE_PRODUCTION_WELCOME_GUARD", "")).lower() == "true":
        is_test_env = False

    if raw_session_id.startswith("cs_test_mock") and not is_test_env:
        raise HTTPException(
            status_code=403,
            detail="Sessoes simuladas (cs_test_mock) sao estritamente proibidas em producao.",
        )

    # Uso unico da sessao de checkout (impede replay; usa detail TEXT para suportar cs_live_* em Postgres UUID)
    used_check = await db.execute(
        select(AuditLog).where(
            AuditLog.entity == "WelcomeSession",
            AuditLog.detail.contains(raw_session_id),
        )
    )
    if used_check.scalars().first():
        raise HTTPException(
            status_code=409,
            detail="Esta sessao de pagamento ja foi utilizada para ativar a conta. Acesse a tela de login.",
        )

    email_to_use = ""
    biz_name = body.business_name or "Minha Empresa"
    plan_tier = "INHO_PRO_IA"
    cycle = "MONTHLY"

    if raw_session_id.startswith("cs_test_mock"):
        if not is_test_env:
            raise HTTPException(
                status_code=403,
                detail="Sessoes simuladas (cs_test_mock) sao estritamente proibidas em producao.",
            )
        email_to_use = str(body.email).strip().lower() if body.email else ""
    else:
        if not settings.STRIPE_SECRET_KEY:
            raise HTTPException(status_code=503, detail="Gateway Stripe nao configurado no servidor.")
        try:
            stripe.api_key = settings.STRIPE_SECRET_KEY
            session = stripe.checkout.Session.retrieve(raw_session_id)
        except Exception:
            raise HTTPException(status_code=403, detail="Sessao de pagamento Stripe invalida ou inexistente.")

        if getattr(session, "payment_status", None) != "paid":
            raise HTTPException(status_code=403, detail="Pagamento da sessao Stripe ainda nao confirmado.")

        meta = getattr(session, "metadata", None) or {}
        cust_details = getattr(session, "customer_details", None)
        session_email = (
            getattr(session, "customer_email", None)
            or (getattr(cust_details, "email", None) if cust_details else None)
            or meta.get("email")
        )
        if session_email:
            email_to_use = str(session_email).strip().lower()
        if meta.get("business_name"):
            biz_name = meta.get("business_name")
        if meta.get("plan_tier"):
            plan_tier = meta.get("plan_tier")
        if meta.get("billing_cycle"):
            cycle = meta.get("billing_cycle")

    if not email_to_use:
        raise HTTPException(status_code=400, detail="E-mail validado na sessao Stripe e obrigatorio para ativacao.")

    # 1. Localizar User ? NUNCA sobrescrever senha de conta ja existente!
    existing = await db.execute(select(User).where(func.lower(User.email) == email_to_use))
    user = existing.scalar_one_or_none()

    if user:
        await write_audit(
            db, AuditAction.FAILED_LOGIN, "User",
            user_id=user.id, entity_id=str(user.id),
            detail={"email": email_to_use, "reason": "blocked_welcome_setup_password_overwrite", "session_id": raw_session_id},
            request=request,
        )
        await db.commit()
        raise HTTPException(
            status_code=409,
            detail="Ja existe uma conta cadastrada para este e-mail. Utilize a tela de login com sua senha atual.",
        )

    hashed_pw = hash_password(body.password)
    if True:
        user = User(
            email=email_to_use,
            full_name_db=biz_name,
            password_hash=hashed_pw,
            role=UserRole.ADMIN,
            subscription_status="active",
            is_email_verified=True,
        )
        db.add(user)
        await db.flush()

    # 2. Localizar ou Criar Business
    plan_data = PLAN_CATALOG.get(plan_tier, PLAN_CATALOG["INHO_PRO_IA"])
    existing_biz = await db.execute(select(Business).where(cast(Business.user_id, String) == str(user.id)))
    business = existing_biz.scalar_one_or_none()

    if not business:
        business = Business(
            user_id=user.id,
            name=biz_name,
            category=BusinessCategory.VAREJO,
            plan_tier=plan_data["tier"],
            billing_cycle=cycle,
            monthly_price_cents=plan_data["monthly_price_cents"],
            max_operators=plan_data["max_operators"],
            ai_rag_enabled=plan_data["ai_rag_enabled"],
            cbm_predictive_enabled=plan_data["cbm_predictive_enabled"],
            cooperativa_module_enabled=plan_data["cooperativa_module_enabled"],
            monthly_ai_quota=plan_data["monthly_ai_quota"],
        )
        db.add(business)
    else:
        business.name = biz_name
        business.plan_tier = plan_data["tier"]
        business.billing_cycle = cycle
        business.monthly_price_cents = plan_data["monthly_price_cents"]
        business.max_operators = plan_data["max_operators"]
        business.ai_rag_enabled = plan_data["ai_rag_enabled"]
        business.cbm_predictive_enabled = plan_data["cbm_predictive_enabled"]
        business.cooperativa_module_enabled = plan_data["cooperativa_module_enabled"]
        business.monthly_ai_quota = plan_data["monthly_ai_quota"]

    await write_audit(
        db, AuditAction.CREATE, "WelcomeSession",
        user_id=user.id, entity_id=str(user.id),
        detail={"email": user.email, "session_id": raw_session_id, "action": "welcome_setup_subscriber", "plan": plan_data["tier"]},
        request=request,
    )
    await db.commit()

    # 3. Gerar Tokens de Acesso
    role_val = user.role.value if hasattr(user.role, "value") else str(user.role)
    access_token = create_access_token(str(user.id), role_val)
    refresh_token = create_refresh_token(str(user.id))

    response.set_cookie(
        key="inho_refresh_token",
        value=refresh_token,
        httponly=True,
        secure=settings.APP_ENV == "production",
        samesite="lax",
        domain=".orbesystems.com.br" if settings.APP_ENV == "production" else None,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/api/v1/auth",
    )

    return {
        "status": "success",
        "message": "Conta ativada com sucesso!",
        "access_token": access_token,
        "token_type": "bearer",
        "email": user.email,
        "user_id": str(user.id),
        "business_id": str(business.id),
        "redirect_url": "/dashboard",
    }
