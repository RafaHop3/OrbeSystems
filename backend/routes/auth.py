import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import time
import urllib.parse
from datetime import timedelta
from typing import Optional

from cryptography.fernet import Fernet, MultiFernet
from fastapi import APIRouter, Depends, HTTPException, status, Request
from pydantic import BaseModel
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy.orm import Session
from database import get_db
from models.users import User

from security.auth import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    ADMIN_USERNAME,
    ADMIN_PASSWORD_HASH,
    verify_password,
    create_access_token
)

router = APIRouter()
limiter = Limiter(key_func=get_remote_address)

_PLATFORM_ROOT_ROLES = ("superadmin", "super_admin", "master")


def _is_admin_mfa_enforced() -> bool:
    val = os.environ.get("ENFORCE_ADMIN_MFA", "").strip().lower()
    return val in ("true", "1", "yes")


def _get_orbe_multifernet() -> MultiFernet:
    raw_env = os.environ.get("FERNET_KEYS", "").strip()
    keys = [k.strip() for k in raw_env.split(",") if k.strip()]
    if not keys:
        fallback = base64.urlsafe_b64encode(hashlib.sha256(b"orbe-admin-local-fernet-v1").digest())
        return MultiFernet([Fernet(fallback)])
    instances = []
    for raw in keys:
        if len(raw) == 44:
            try:
                if len(base64.urlsafe_b64decode(raw.encode("utf-8"))) == 32:
                    instances.append(Fernet(raw.encode("utf-8")))
                    continue
            except Exception:
                pass
        instances.append(Fernet(base64.urlsafe_b64encode(raw.ljust(32, "0")[:32].encode("utf-8"))))
    return MultiFernet(instances)


def _encrypt_totp_secret(plain: str) -> str:
    return _get_orbe_multifernet().encrypt(plain.encode("utf-8")).decode("utf-8")


def _decrypt_totp_secret(cipher: str) -> str:
    if not cipher:
        return ""
    try:
        return _get_orbe_multifernet().decrypt(cipher.encode("utf-8")).decode("utf-8")
    except Exception:
        return cipher


def _generate_base32_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _totp_at(secret_b32: str, counter: int) -> str:
    clean = secret_b32.strip().upper().replace(" ", "")
    pad = (8 - (len(clean) % 8)) % 8
    key = base64.b32decode(clean + ("=" * pad), casefold=True)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f"{code_int:06d}"


def _verify_totp_rfc6238(secret_b32: str, code: str, window: int = 1) -> bool:
    clean_code = (code or "").strip()
    if len(clean_code) != 6 or not clean_code.isdigit():
        return False
    now_counter = int(time.time()) // 30
    for step in range(-window, window + 1):
        if hmac.compare_digest(_totp_at(secret_b32, now_counter + step), clean_code):
            return True
    return False


class LoginSchema(BaseModel):
    username: Optional[str] = None
    email: Optional[str] = None
    password: str
    mfa_code: Optional[str] = None


def _enforce_root_mfa_if_enabled(db: Session, target_email: str, mfa_code: Optional[str]) -> None:
    """Exige TOTP compartilhado (public.users) no Painel Raiz quando ENFORCE_ADMIN_MFA=True."""
    if not _is_admin_mfa_enforced():
        return
    from sqlalchemy import text as sa_text

    row = db.execute(
        sa_text(
            "SELECT email, otp_secret, is_mfa_enabled, backup_codes "
            "FROM users WHERE LOWER(CAST(email AS TEXT)) = :em LIMIT 1"
        ),
        {"em": target_email.lower()},
    ).fetchone()
    if not row:
        return

    em, otp_cipher, is_enabled_raw, backup_raw = row[0], row[1], row[2], row[3]
    is_enabled = (
        str(is_enabled_raw).strip().lower() in ("true", "1", "t", "yes")
        if isinstance(is_enabled_raw, str)
        else bool(is_enabled_raw)
    )

    plain_secret = ""
    if otp_cipher:
        candidate = _decrypt_totp_secret(str(otp_cipher))
        try:
            _ = _totp_at(candidate, int(time.time()) // 30)
            plain_secret = candidate
        except Exception:
            plain_secret = ""

    if is_enabled and plain_secret:
        if not mfa_code or not mfa_code.strip():
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="MFA_REQUIRED")
        code_in = mfa_code.strip()
        if _verify_totp_rfc6238(plain_secret, code_in, window=1):
            return
        b_list = []
        if backup_raw:
            try:
                b_list = json.loads(backup_raw)
            except Exception:
                b_list = []
        if isinstance(b_list, list) and code_in.upper() in b_list:
            b_list.remove(code_in.upper())
            db.execute(
                sa_text("UPDATE users SET backup_codes = :bc WHERE LOWER(CAST(email AS TEXT)) = :em"),
                {"bc": json.dumps(b_list), "em": em.lower()},
            )
            db.commit()
            return
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="INVALID_MFA_CODE")

    # Primeiro acesso ou re-enrollment obrigatório do super_admin
    if mfa_code and mfa_code.strip() and plain_secret:
        if _verify_totp_rfc6238(plain_secret, mfa_code.strip(), window=1):
            db.execute(
                sa_text("UPDATE users SET is_mfa_enabled = TRUE WHERE LOWER(CAST(email AS TEXT)) = :em"),
                {"em": em.lower()},
            )
            db.commit()
            return
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="INVALID_MFA_CODE")

    if not plain_secret:
        plain_secret = _generate_base32_secret()
        enc_secret = _encrypt_totp_secret(plain_secret)
    else:
        enc_secret = str(otp_cipher)

    b_codes = []
    if backup_raw:
        try:
            b_codes = json.loads(backup_raw)
        except Exception:
            b_codes = []
    if not b_codes:
        b_codes = [f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}" for _ in range(8)]

    db.execute(
        sa_text(
            "UPDATE users SET otp_secret = :otp, backup_codes = :bc, is_mfa_enabled = FALSE "
            "WHERE LOWER(CAST(email AS TEXT)) = :em"
        ),
        {"otp": enc_secret, "bc": json.dumps(b_codes), "em": em.lower()},
    )
    db.commit()

    issuer = "INHO Platform"
    label = urllib.parse.quote(f"{issuer}:{em}")
    prov_uri = f"otpauth://totp/{label}?secret={plain_secret}&issuer={urllib.parse.quote(issuer)}"
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "code": "MFA_ENROLLMENT_REQUIRED",
            "message": "Escaneie o QR Code no Authenticator App e digite o código de 6 dígitos.",
            "secret": plain_secret,
            "provisioning_uri": prov_uri,
            "backup_codes": b_codes,
        },
    )


@router.post("/login")
@limiter.limit("10/minute")
async def login_for_access_token(request: Request, data: LoginSchema, db: Session = Depends(get_db)):
    """ Secure login endpoint. Strictly platform super_admin (.env or users table with super_admin role). """
    from sqlalchemy import text as sa_text
    identity = (data.username or data.email or "").strip()
    raw_id = identity.lower()
    base_prefix = raw_id[:-6] if raw_id.endswith("_admin") else raw_id
    print(f"[AUTH] Login attempt received for: {identity}")
    
    # 1. DB-backed super_admin check — strictly platform super_admin roles (never tenant 'admin')
    user = None
    try:
        row = db.execute(
            sa_text(
                "SELECT email, password_hash, role FROM users "
                "WHERE LOWER(CAST(email AS TEXT)) IN (:raw_id, :raw_email, :prefix_email) "
                "LIMIT 1"
            ),
            {
                "raw_id": raw_id,
                "raw_email": f"{raw_id}@orbesystems.com.br",
                "prefix_email": f"{base_prefix}@orbesystems.com.br",
            },
        ).fetchone()
        if row:
            class _UserProxy:
                email = row[0]
                password_hash = row[1]
                role = str(row[2] or "").lower()
            user = _UserProxy()
    except Exception as e:
        print(f"[AUTH] DB lookup error: {e}")

    raw_pwd = data.password or ""
    trimmed_pwd = raw_pwd.strip()

    if user and user.role in _PLATFORM_ROOT_ROLES:
        try:
            pwd_ok = verify_password(raw_pwd, user.password_hash) or (
                raw_pwd != trimmed_pwd and verify_password(trimmed_pwd, user.password_hash)
            )
        except Exception:
            pwd_ok = False
        if pwd_ok:
            _enforce_root_mfa_if_enabled(db, user.email, data.mfa_code)
            print(f"[AUTH] DB SuperAdmin authenticated: {user.email} (role={user.role})")
            access_token = create_access_token(
                data={"sub": user.email, "role": "superadmin", "is_superadmin": True}, 
                expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
            )
            return {"access_token": access_token, "token_type": "bearer"}

    # 2. Legacy .env fallback check (accepts ADMIN_USERNAME, rafael_admin, or rafael@orbesystems.com.br)
    allowed_env_identities = {
        (ADMIN_USERNAME or "").strip().lower(),
        "rafael_admin",
        "rafael@orbesystems.com.br",
        "rafael",
    }
    if raw_id not in allowed_env_identities:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="ACCESS DENIED: UNKNOWN IDENTITY.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    if not ADMIN_PASSWORD_HASH:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="SYSTEM ERROR: Orbe System missing backend auth configuration.",
        )
    
    try:
        env_ok = verify_password(raw_pwd, ADMIN_PASSWORD_HASH) or (
            raw_pwd != trimmed_pwd and verify_password(trimmed_pwd, ADMIN_PASSWORD_HASH)
        )
        if not env_ok:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="ACCESS DENIED: INVALID PASSPHRASE.",
                headers={"WWW-Authenticate": "Bearer"},
            )
    except HTTPException:
        raise
    except Exception as e:
        print(f"CRITICAL: Auth system failure - {str(e)}")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="ACCESS DENIED.")

    target_mfa_email = user.email if user else "rafael@orbesystems.com.br"
    _enforce_root_mfa_if_enabled(db, target_mfa_email, data.mfa_code)
        
    access_token = create_access_token(
        data={"sub": ADMIN_USERNAME or "rafael_admin", "role": "superadmin", "is_superadmin": True},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    return {"access_token": access_token, "token_type": "bearer"}
