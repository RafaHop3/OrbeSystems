"""
INHO – Persistent + In-Memory Token Revocation Blacklist
Armazena SHA-256 dos tokens revogados em memória e persiste em `inho.revoked_tokens`
(PostgreSQL / SQLite) para sobreviver a restarts e valer entre múltiplas instâncias.
"""
import hashlib
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger("inho.blacklist")


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


def _revoked_table_name(db: Optional[AsyncSession] = None) -> str:
    if db is not None:
        try:
            bind = db.get_bind()
            if bind and str(bind.dialect.name).lower() == "sqlite":
                return "revoked_tokens"
        except Exception:
            pass
    if os.environ.get("DATABASE_URL", "").startswith("sqlite"):
        return "revoked_tokens"
    return "inho.revoked_tokens"


class TokenBlacklist:
    def __init__(self):
        # Maps token_sha256 -> expiration_unix_ts
        self._revoked_hashes: Dict[str, float] = {}

    def revoke(self, token: str, expire_seconds: int = 7 * 86400) -> str:
        """Revoga imediatamente em memória (retorna o hash SHA-256 para persistência)."""
        if not token or not token.strip():
            return ""
        tok_hash = _hash_token(token)
        expiry = time.time() + expire_seconds
        self._revoked_hashes[tok_hash] = expiry
        self._cleanup()
        return tok_hash

    async def revoke_async(self, db: Optional[AsyncSession], token: str, expire_seconds: int = 7 * 86400) -> None:
        """Revoga em memória e persiste na tabela `inho.revoked_tokens`."""
        tok_hash = self.revoke(token, expire_seconds=expire_seconds)
        if not tok_hash or db is None:
            return
        tbl = _revoked_table_name(db)
        is_sqlite = tbl == "revoked_tokens"
        exp_dt = datetime.now(timezone.utc) + timedelta(seconds=expire_seconds)
        now_dt = datetime.now(timezone.utc)
        try:
            if is_sqlite:
                await db.execute(
                    text(
                        "CREATE TABLE IF NOT EXISTS revoked_tokens ("
                        "token_hash VARCHAR(64) PRIMARY KEY, "
                        "expires_at TIMESTAMP NOT NULL, "
                        "revoked_at TIMESTAMP NOT NULL)"
                    )
                )
                await db.execute(
                    text(
                        "INSERT OR REPLACE INTO revoked_tokens (token_hash, expires_at, revoked_at) "
                        "VALUES (:th, :exp, :rev)"
                    ),
                    {"th": tok_hash, "exp": exp_dt.isoformat(), "rev": now_dt.isoformat()},
                )
            else:
                await db.execute(
                    text(
                        f"INSERT INTO {tbl} (token_hash, expires_at, revoked_at) "
                        "VALUES (:th, :exp, :rev) "
                        "ON CONFLICT (token_hash) DO UPDATE SET expires_at = EXCLUDED.expires_at"
                    ),
                    {"th": tok_hash, "exp": exp_dt, "rev": now_dt},
                )
            await db.commit()
        except Exception as exc:
            logger.warning(f"Falha não-bloqueante ao persistir revogação no banco: {exc}")
            try:
                await db.rollback()
            except Exception:
                pass

    def is_revoked(self, token: str) -> bool:
        """Checagem síncrona rápida em memória."""
        if not token or not token.strip():
            return False
        tok_hash = _hash_token(token)
        exp = self._revoked_hashes.get(tok_hash)
        if exp is not None:
            if time.time() > exp:
                self._revoked_hashes.pop(tok_hash, None)
                return False
            return True
        return False

    async def is_revoked_async(self, db: Optional[AsyncSession], token: str) -> bool:
        """Checagem completa: memória + banco persistente (`inho.revoked_tokens`)."""
        if not token or not token.strip():
            return False
        if self.is_revoked(token):
            return True
        if db is None:
            return False
        tok_hash = _hash_token(token)
        tbl = _revoked_table_name(db)
        try:
            res = await db.execute(
                text(f"SELECT expires_at FROM {tbl} WHERE token_hash = :th LIMIT 1"),
                {"th": tok_hash},
            )
            row = res.first()
            if not row:
                return False
            exp_val = row[0]
            now_utc = datetime.now(timezone.utc)
            if isinstance(exp_val, str):
                exp_dt = datetime.fromisoformat(exp_val.replace("Z", "+00:00"))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            elif isinstance(exp_val, datetime):
                exp_dt = exp_val if exp_val.tzinfo else exp_val.replace(tzinfo=timezone.utc)
            else:
                exp_dt = now_utc + timedelta(hours=1)

            if now_utc > exp_dt:
                return False
            self._revoked_hashes[tok_hash] = exp_dt.timestamp()
            return True
        except Exception:
            return False

    async def preload_from_db(self, db: AsyncSession) -> int:
        """Carrega tokens revogados ainda válidos do banco no startup."""
        tbl = _revoked_table_name(db)
        now_utc = datetime.now(timezone.utc)
        loaded = 0
        try:
            res = await db.execute(text(f"SELECT token_hash, expires_at FROM {tbl}"))
            for tok_hash, exp_val in res.fetchall():
                if isinstance(exp_val, str):
                    exp_dt = datetime.fromisoformat(exp_val.replace("Z", "+00:00"))
                    if exp_dt.tzinfo is None:
                        exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                elif isinstance(exp_val, datetime):
                    exp_dt = exp_val if exp_val.tzinfo else exp_val.replace(tzinfo=timezone.utc)
                else:
                    continue
                if exp_dt > now_utc:
                    self._revoked_hashes[tok_hash] = exp_dt.timestamp()
                    loaded += 1
        except Exception:
            pass
        return loaded

    def _cleanup(self) -> None:
        now = time.time()
        expired = [th for th, exp in self._revoked_hashes.items() if now > exp]
        for th in expired:
            self._revoked_hashes.pop(th, None)


token_blacklist = TokenBlacklist()
