"""
INHO – Local/Dev Seed Script (Sem credenciais hardcoded)
Uso:
    APP_ENV=development \
    INHO_BOOTSTRAP_ADMIN_EMAIL="admin@inho.local" \
    INHO_BOOTSTRAP_ADMIN_PASSWORD="<senha_forte>" \
    python scripts/seed.py
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from core.config import settings
from core.security import hash_password
from db.session import AsyncSessionLocal, Base, engine
from models.models import User, UserRole


async def seed() -> None:
    if str(settings.APP_ENV).lower() == "production":
        raise RuntimeError("scripts/seed.py é exclusivo para ambiente local/desenvolvimento.")

    target_email = os.environ.get("INHO_BOOTSTRAP_ADMIN_EMAIL", "admin@inho.local").strip().lower()
    raw_password = os.environ.get("INHO_BOOTSTRAP_ADMIN_PASSWORD", "").strip()
    if len(raw_password) < 12:
        raise RuntimeError("Defina INHO_BOOTSTRAP_ADMIN_PASSWORD (>= 12 caracteres) no ambiente antes de rodar seed.py.")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as db:
        existing = (await db.execute(select(User).where(User.email == target_email))).scalar_one_or_none()
        if existing:
            print(f"[INHO Seed] SUPER_ADMIN já existe: {target_email}")
            return

        user = User(
            email=target_email,
            full_name_db="INHO Super Admin",
            password_hash=hash_password(raw_password),
            role=UserRole.SUPER_ADMIN.value,
            subscription_status="active",
            is_email_verified=True,
        )
        db.add(user)
        await db.commit()
        print(f"[INHO Seed] SUPER_ADMIN provisionado com sucesso: {target_email} (ID={user.id})")


if __name__ == "__main__":
    asyncio.run(seed())
