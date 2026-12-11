"""
INHO – Idempotência Zero-Break (Onda 2)
Dependency FastAPI opt-in `optional_idempotency()` via header `Idempotency-Key`:
- Primário: Redis (`REDIS_URL`) com timeout curto para nunca travar o event loop;
- Fallback automático: Postgres/SQLite (`inho.http_idempotency_keys`) + cache em memória;
- Zero-Break: requisições sem `Idempotency-Key` seguem fluxo normal sem quebrar rotas/testes legados;
- Deduplicação atômica de notificações OrBrick (`claim_orbrick_dispatch_once`).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from db.session import get_db
from models.models import HttpIdempotencyRecord

logger = logging.getLogger("inho.idempotency")

_DEFAULT_TTL_SECONDS = 86400  # 24h
_MEM_CACHE: "OrderedDict[str, tuple[float, dict]]" = OrderedDict()
_MEM_MAX = 2048
_REDIS_CLIENT: Any = None
_REDIS_UNAVAILABLE_UNTIL: float = 0.0


async def _get_redis_client():
    """Retorna cliente Redis assíncrono se REDIS_URL estiver configurada e acessível."""
    global _REDIS_CLIENT, _REDIS_UNAVAILABLE_UNTIL
    import time

    redis_url = (os.environ.get("REDIS_URL") or getattr(settings, "REDIS_URL", "") or "").strip()
    if not redis_url:
        return None
    now = time.time()
    if now < _REDIS_UNAVAILABLE_UNTIL:
        return None
    try:
        import redis.asyncio as aioredis  # type: ignore

        if _REDIS_CLIENT is None:
            _REDIS_CLIENT = aioredis.from_url(
                redis_url,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=0.35,
                socket_timeout=0.35,
            )
        await _REDIS_CLIENT.ping()
        return _REDIS_CLIENT
    except Exception as exc:
        logger.debug(f"[Idempotency] Redis indisponível, usando fallback Postgres/SQLite: {exc}")
        _REDIS_CLIENT = None
        _REDIS_UNAVAILABLE_UNTIL = now + 15.0
        return None


def _mem_get(scope_key: str) -> Optional[dict]:
    import time

    item = _MEM_CACHE.get(scope_key)
    if not item:
        return None
    exp_ts, data = item
    if time.time() > exp_ts:
        _MEM_CACHE.pop(scope_key, None)
        return None
    _MEM_CACHE.move_to_end(scope_key)
    return data


def _mem_set(scope_key: str, data: dict, ttl_seconds: int = _DEFAULT_TTL_SECONDS) -> None:
    import time

    _MEM_CACHE[scope_key] = (time.time() + ttl_seconds, data)
    _MEM_CACHE.move_to_end(scope_key)
    while len(_MEM_CACHE) > _MEM_MAX:
        _MEM_CACHE.popitem(last=False)


class IdempotencyContext:
    """
    Contexto injetado em rotas POST financeiras críticas via `Depends(optional_idempotency)`.
    Uso na rota:
        if idem.is_replay:
            return idem.replay_response()
        ...
        await idem.store(result_obj, status_code=201, business_id=business.id)
    """

    def __init__(
        self,
        *,
        enabled: bool,
        raw_key: str = "",
        scope_key: str = "",
        method: str = "POST",
        path: str = "",
        request_hash: str = "",
        db: Optional[AsyncSession] = None,
        cached_record: Optional[dict] = None,
    ):
        self.enabled = enabled
        self.raw_key = raw_key
        self.scope_key = scope_key
        self.method = method
        self.path = path
        self.request_hash = request_hash
        self._db = db
        self._cached_record = cached_record

    @property
    def is_replay(self) -> bool:
        return bool(self.enabled and self._cached_record is not None)

    def replay_response(self) -> JSONResponse:
        rec = self._cached_record or {}
        status_code = int(rec.get("status_code") or 200)
        body = rec.get("body")
        if isinstance(body, dict) and "cached_replay" not in body:
            # Mantém schema intacto para modelos Pydantic estritos, sinalizando via header HTTP
            pass
        return JSONResponse(
            status_code=status_code,
            content=body,
            headers={
                "X-Idempotent-Replay": "true",
                "Idempotency-Key": self.raw_key,
            },
        )

    async def store(
        self,
        response_payload: Any,
        *,
        status_code: int = 200,
        business_id: Optional[str] = None,
        ttl_seconds: int = _DEFAULT_TTL_SECONDS,
    ) -> None:
        if not self.enabled or not self.scope_key:
            return

        encoded_body = jsonable_encoder(response_payload)
        envelope = {
            "status_code": int(status_code),
            "request_hash": self.request_hash,
            "body": encoded_body,
        }
        serialized = json.dumps(envelope, ensure_ascii=False)
        _mem_set(self.scope_key, envelope, ttl_seconds=ttl_seconds)

        # 1. Primário: Redis
        r_client = await _get_redis_client()
        if r_client is not None:
            try:
                await r_client.set(f"inho:idem:{self.scope_key}", serialized, ex=ttl_seconds)
            except Exception as exc:
                logger.debug(f"[Idempotency] Falha ao gravar no Redis, seguindo no Postgres: {exc}")

        # 2. Fallback / Persistência durável no Postgres/SQLite
        if self._db is not None:
            try:
                existing = (
                    await self._db.execute(
                        select(HttpIdempotencyRecord).where(HttpIdempotencyRecord.scope_key == self.scope_key)
                    )
                ).scalar_one_or_none()
                if not existing:
                    async with self._db.begin_nested():
                        rec = HttpIdempotencyRecord(
                            business_id=str(business_id) if business_id else None,
                            scope_key=self.scope_key,
                            idempotency_key=self.raw_key[:160],
                            method=self.method[:16],
                            path=self.path[:255],
                            request_hash=self.request_hash,
                            status_code=int(status_code),
                            response_json=serialized,
                            expires_at=datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds),
                        )
                        self._db.add(rec)
                        await self._db.flush()
                    await self._db.commit()
            except IntegrityError:
                pass
            except Exception as exc:
                logger.debug(f"[Idempotency] Fallback DB store ignorado sem quebrar fluxo: {exc}")


async def optional_idempotency(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> IdempotencyContext:
    """
    Dependency FastAPI opt-in:
    - Sem header `Idempotency-Key` -> no-op (Zero-Break para 100% das rotas e testes existentes).
    - Com header `Idempotency-Key` -> garante execução única no Redis com fallback Postgres.
    """
    raw_key = (
        request.headers.get("Idempotency-Key")
        or request.headers.get("X-Idempotency-Key")
        or ""
    ).strip()
    if not raw_key:
        return IdempotencyContext(enabled=False)

    if len(raw_key) > 160:
        raise HTTPException(status_code=400, detail="Header Idempotency-Key excede 160 caracteres.")

    raw_body = await request.body()
    request_hash = hashlib.sha256(raw_body or b"").hexdigest()

    # Isola o escopo pelo token/usuário autenticado (ou IP quando público) + método + rota + chave
    auth_hdr = (request.headers.get("Authorization") or "").strip()
    actor_fingerprint = hashlib.sha256(
        (auth_hdr or (request.client.host if request.client else "anonymous")).encode("utf-8")
    ).hexdigest()[:24]
    norm_path = request.url.path.rstrip("/") or "/"
    scope_seed = f"{actor_fingerprint}:{request.method.upper()}:{norm_path}:{raw_key}"
    scope_key = hashlib.sha256(scope_seed.encode("utf-8")).hexdigest()

    cached_envelope: Optional[dict] = None

    # 1. Tenta Redis primeiro
    r_client = await _get_redis_client()
    if r_client is not None:
        try:
            raw_cached = await r_client.get(f"inho:idem:{scope_key}")
            if raw_cached:
                cached_envelope = json.loads(raw_cached)
        except Exception:
            cached_envelope = None

    # 2. Fallback Postgres/SQLite
    if cached_envelope is None:
        now = datetime.now(timezone.utc)
        row = (
            await db.execute(
                select(HttpIdempotencyRecord).where(HttpIdempotencyRecord.scope_key == scope_key)
            )
        ).scalar_one_or_none()
        if row is not None:
            exp = row.expires_at
            if exp and exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if not exp or exp >= now:
                try:
                    cached_envelope = json.loads(row.response_json or "{}")
                except Exception:
                    cached_envelope = None

    # 3. Fallback memória local
    if cached_envelope is None:
        cached_envelope = _mem_get(scope_key)

    if cached_envelope is not None:
        prev_hash = cached_envelope.get("request_hash")
        if prev_hash and prev_hash != request_hash:
            raise HTTPException(
                status_code=422,
                detail="Idempotency-Key já foi utilizada com um corpo de requisição diferente.",
            )
        return IdempotencyContext(
            enabled=True,
            raw_key=raw_key,
            scope_key=scope_key,
            method=request.method.upper(),
            path=norm_path,
            request_hash=request_hash,
            db=db,
            cached_record=cached_envelope,
        )

    return IdempotencyContext(
        enabled=True,
        raw_key=raw_key,
        scope_key=scope_key,
        method=request.method.upper(),
        path=norm_path,
        request_hash=request_hash,
        db=db,
        cached_record=None,
    )


async def claim_orbrick_dispatch_once(
    db: Optional[AsyncSession],
    dedup_token: str,
    *,
    business_id: Optional[str] = None,
    ttl_seconds: int = _DEFAULT_TTL_SECONDS,
) -> bool:
    """
    Garante deduplicação estrita de mensagens OrBrick (WhatsApp/E-mail):
    Retorna True apenas na 1ª vez que `dedup_token` é reivindicado dentro da janela de TTL.
    """
    clean = (dedup_token or "").strip()
    if not clean:
        return True

    scope_key = hashlib.sha256(f"orbrick:dedup:{clean}".encode("utf-8")).hexdigest()
    if _mem_get(scope_key) is not None:
        return False

    r_client = await _get_redis_client()
    if r_client is not None:
        try:
            claimed = await r_client.set(f"inho:orbrick:{scope_key}", "1", ex=ttl_seconds, nx=True)
            if not claimed:
                _mem_set(scope_key, {"dispatched": True}, ttl_seconds=ttl_seconds)
                return False
        except Exception:
            pass

    if db is not None:
        try:
            existing = (
                await db.execute(
                    select(HttpIdempotencyRecord).where(HttpIdempotencyRecord.scope_key == scope_key)
                )
            ).scalar_one_or_none()
            if existing is not None:
                _mem_set(scope_key, {"dispatched": True}, ttl_seconds=ttl_seconds)
                return False
            async with db.begin_nested():
                db.add(
                    HttpIdempotencyRecord(
                        business_id=str(business_id) if business_id else None,
                        scope_key=scope_key,
                        idempotency_key=f"orbrick:{clean}"[:160],
                        method="DISPATCH",
                        path="/orbrick/whatsapp",
                        request_hash=scope_key,
                        status_code=200,
                        response_json='{"dispatched": true}',
                        expires_at=datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds),
                    )
                )
                await db.flush()
        except IntegrityError:
            _mem_set(scope_key, {"dispatched": True}, ttl_seconds=ttl_seconds)
            return False
        except Exception as exc:
            logger.debug(f"[OrBrick-Dedup] Fallback DB warning: {exc}")

    _mem_set(scope_key, {"dispatched": True}, ttl_seconds=ttl_seconds)
    return True
