"""
INHO – Security Core
JWT creation/validation + password hashing (bcrypt direto, sem passlib)
+ MultiFernet AES-256 desacoplado de SECRET_KEY.
"""
import base64
import hashlib
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
from cryptography.fernet import Fernet, MultiFernet
from jose import JWTError, jwt

from core.config import settings
from core.token_blacklist import token_blacklist


# ── Password ─────────────────────────────────────────────────────
def hash_password(plain: str) -> str:
    """Gera hash bcrypt da senha (rounds=10 para equilíbrio ótimo de segurança e latência ~70ms)."""
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt(rounds=10)).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


# ── AES-256 Encryption at Rest (MultiFernet Key Rotation) ────────
def _derive_fernet_key(raw: str) -> bytes:
    raw = raw.strip()
    if len(raw) == 44:
        try:
            decoded = base64.urlsafe_b64decode(raw.encode("utf-8"))
            if len(decoded) == 32:
                return raw.encode("utf-8")
        except Exception:
            pass
    key_bytes = raw.ljust(32, "0")[:32].encode("utf-8")
    return base64.urlsafe_b64encode(key_bytes)


def _get_fernet() -> MultiFernet:
    """
    Suporta rotação de chaves via variável de ambiente FERNET_KEYS (separadas por vírgula,
    chave mais recente primeiro), 100% desacoplada de SECRET_KEY (sem derivação cruzada JWT/Fernet).
    """
    raw_env = os.environ.get("FERNET_KEYS") or getattr(settings, "FERNET_KEYS", "") or ""
    env_keys = [k.strip() for k in raw_env.split(",") if k.strip()]
    if not env_keys:
        is_prod = str(os.environ.get("APP_ENV", getattr(settings, "APP_ENV", ""))).strip().lower() == "production"
        is_sqlite = str(os.environ.get("DATABASE_URL", getattr(settings, "DATABASE_URL", ""))).startswith("sqlite")
        if is_prod and not is_sqlite:
            raise RuntimeError(
                "FATAL: FERNET_KEYS dedicada ausente em produção (derivação a partir de SECRET_KEY bloqueada)."
            )
        # Domínio criptográfico isolado apenas para suíte local/SQLite quando FERNET_KEYS não está definida
        dev_key = base64.urlsafe_b64encode(
            hashlib.sha256(b"inho-local-test-only-fernet-domain-v1").digest()
        ).decode("utf-8")
        env_keys = [dev_key]

    fernet_instances = [Fernet(_derive_fernet_key(k)) for k in env_keys]
    return MultiFernet(fernet_instances)


def encrypt_secret(plain: str) -> str:
    """Criptografa segredos (TOTP, chaves bancárias) usando a chave primária ativa do MultiFernet."""
    if not plain:
        return ""
    return _get_fernet().encrypt(plain.encode("utf-8")).decode("utf-8")


def decrypt_secret(cipher: str) -> str:
    """Descriptografa segredos testando todas as chaves registradas no MultiFernet."""
    if not cipher:
        return ""
    try:
        return _get_fernet().decrypt(cipher.encode("utf-8")).decode("utf-8")
    except Exception:
        return cipher


def rotate_secret(cipher: str) -> str:
    """Re-criptografa um token existente com a chave primária mais recente sem expor o texto puro."""
    if not cipher:
        return ""
    try:
        return _get_fernet().rotate(cipher.encode("utf-8")).decode("utf-8")
    except Exception:
        return encrypt_secret(decrypt_secret(cipher))


# ── JWT ──────────────────────────────────────────────────────────
def _create_token(data: dict, expires_delta: timedelta) -> str:
    payload = data.copy()
    payload["exp"] = datetime.now(timezone.utc) + expires_delta
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_access_token(subject: str, role: str) -> str:
    return _create_token(
        {"sub": subject, "role": role, "type": "access"},
        timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    )


def create_refresh_token(subject: str) -> str:
    return _create_token(
        {"sub": subject, "type": "refresh"},
        timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )


def decode_token(token: str) -> Optional[dict]:
    if token_blacklist.is_revoked(token):
        return None
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None
