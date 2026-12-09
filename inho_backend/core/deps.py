"""
INHO – Auth Dependencies & RBAC Guards
FastAPI Depends para proteger rotas com JWT, revogação persistente e RBAC estrito com .lower().
"""
from collections import OrderedDict
import time
import uuid

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import String, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.security import decode_token
from core.token_blacklist import token_blacklist
from db.session import get_db
from models.models import AuditAction, AuditLog, User, UserRole

_bearer = HTTPBearer(auto_error=False)

_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def normalize_user_role(user: User) -> str:
    """Normaliza sempre em minúsculas (.lower()) para compatibilidade com enum/varchar Postgres (Manual 06 §3)."""
    raw = user.role.value if hasattr(user.role, "value") else str(user.role or "")
    return raw.strip().lower()


def record_active_user(request: Request | None, user_id: str) -> None:
    """Mantido por compatibilidade (auth.py importa). Identidade vem exclusivamente do Bearer JWT."""
    return None


_USER_CACHE: "OrderedDict[str, tuple[float, User]]" = OrderedDict()
_USER_CACHE_TTL = 60.0
_USER_CACHE_MAX = 500


async def _load_user(db: AsyncSession, sub) -> User | None:
    sub = str(sub)
    now_ts = time.time()
    cached = _USER_CACHE.get(sub)
    if cached and (now_ts - cached[0]) < _USER_CACHE_TTL:
        _USER_CACHE.move_to_end(sub)
        return cached[1]

    try:
        uuid.UUID(sub)
        query = select(User).where(cast(User.id, String) == sub)
    except ValueError:
        query = select(User).where(User.email == sub)
    user = (await db.execute(query)).scalar_one_or_none()
    if user:
        detached_user = User(
            id=user.id,
            email=user.email,
            full_name_db=getattr(user, "full_name_db", None),
            password_hash=user.password_hash,
            role=user.role,
            is_email_verified=user.is_email_verified,
            subscription_status=user.subscription_status,
            otp_secret=getattr(user, "otp_secret", None),
            is_mfa_enabled=getattr(user, "is_mfa_enabled", False),
            backup_codes=getattr(user, "backup_codes", None),
            created_at=user.created_at,
        )
        _USER_CACHE[sub] = (now_ts, detached_user)
        _USER_CACHE.move_to_end(sub)
        while len(_USER_CACHE) > _USER_CACHE_MAX:
            _USER_CACHE.popitem(last=False)
        return detached_user
    return None


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    token = (credentials.credentials if credentials else "").strip()
    if token in ("null", "undefined", "dev-bypass"):
        token = ""

    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token invalido ou expirado")

    # Checa revogação em memória + banco persistente (`inho.revoked_tokens`)
    if await token_blacklist.is_revoked_async(db, token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sessao encerrada ou token revogado")

    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token invalido ou expirado")

    jwt_type = payload.get("type")
    if jwt_type and jwt_type != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Acesso invalido")

    sub = payload.get("sub")
    user = await _load_user(db, sub) if sub else None
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token invalido ou expirado")

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Conta suspensa ou desativada")

    # RBAC Global Read-Only Guard: perfil VIEWER nunca pode criar, editar ou apagar recursos
    role_val = normalize_user_role(user)
    if (
        role_val == "viewer"
        and request is not None
        and request.method.upper() in _MUTATING_METHODS
        and not request.url.path.startswith("/api/v1/auth/")
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso negado: perfil Visualizador (VIEWER) possui permissão somente leitura.",
        )

    return user


async def require_write_access(user: User = Depends(get_current_user)) -> User:
    """Bloqueia explicitamente perfis somente-leitura (VIEWER) em rotas de escrita/exclusão."""
    role_val = normalize_user_role(user)
    if role_val == "viewer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso negado: perfil Visualizador (VIEWER) não pode criar, editar ou excluir registros.",
        )
    return user


async def require_admin(user: User = Depends(get_current_user)) -> User:
    """Exige administrador do tenant ou super_admin da plataforma (nunca aceita user/operator/viewer/client)."""
    role_val = normalize_user_role(user)
    if role_val not in ("super_admin", "superadmin", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Acesso negado: requer ADMIN")
    return user


async def require_super_admin(user: User = Depends(get_current_user)) -> User:
    """Exige exclusivamente SUPER_ADMIN da plataforma (nunca aceita admin de tenant ou premium)."""
    role_val = normalize_user_role(user)
    if role_val not in ("super_admin", "superadmin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Acesso negado: requer SUPER_ADMIN")
    return user
