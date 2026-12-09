"""
INHO – Reset Admin Password + Promover para SUPER_ADMIN (Somente Ambiente Controlado via ENV)
Uso:
    INHO_BOOTSTRAP_ADMIN_EMAIL="admin@inho.io" \
    INHO_BOOTSTRAP_ADMIN_PASSWORD="<senha_forte>" \
    python scripts/reset_admin.py
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from core.config import settings
from core.security import hash_password
from db.session import AsyncSessionLocal
from models.models import User, UserRole


async def reset() -> None:
    if str(settings.APP_ENV).lower() == "production" and os.environ.get("ALLOW_PROD_BOOTSTRAP") != "true":
        raise RuntimeError("Bloqueado em produção sem ALLOW_PROD_BOOTSTRAP=true.")

    target_email = os.environ.get("INHO_BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
    new_password = os.environ.get("INHO_BOOTSTRAP_ADMIN_PASSWORD", "").strip()
    if not target_email or len(new_password) < 12:
        raise RuntimeError("Defina INHO_BOOTSTRAP_ADMIN_EMAIL e INHO_BOOTSTRAP_ADMIN_PASSWORD (>= 12 chars).")

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.email == target_email))
        user = result.scalar_one_or_none()
        if not user:
            print(f"[Reset Admin] Usuário não encontrado: {target_email}")
            return
        user.password_hash = hash_password(new_password)
        user.role = UserRole.SUPER_ADMIN.value
        user.subscription_status = "active"
        user.is_email_verified = True
        await db.commit()
        print(f"[Reset Admin] Senha rotacionada e role SUPER_ADMIN aplicada para {target_email} (ID={user.id}).")


if __name__ == "__main__":
    asyncio.run(reset())
