"""Rotas do Rotacionador Multi-Tenant v1 (Uso Interno Orbe Systems — Manual 59 / Bloco 5.4)."""
from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.deps import get_current_user
from db.session import get_db
from models.models import Business, ManagedApiCredential, User
from routers.billing import _get_user_business
import os
import httpx

from services.key_rotator_service import (
    enforce_v1_internal_scope,
    execute_rotation_pipeline,
    issue_email_rotation_otp,
)

router = APIRouter(prefix="/api/v1/key-rotator", tags=["Rotacionador Multi-Tenant v1 (Interno)"])


class RotateCredentialRequest(BaseModel):
    provider: str
    slot_label: str = "primary"
    new_secret: str = Field(..., min_length=8)
    terms_accepted: bool
    terms_version: str = "v1.0-internal-2026-12"
    totp_code: str = Field(..., min_length=6, max_length=10)
    email_otp_code: str = Field(..., min_length=6, max_length=10)


class KillSwitchPayload(BaseModel):
    paused: bool


@router.get("/credentials")
async def list_managed_credentials(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[Dict[str, Any]]:
    biz: Business = await _get_user_business(db, user)
    enforce_v1_internal_scope(user, biz)
    rows = (
        await db.execute(select(ManagedApiCredential).where(ManagedApiCredential.business_id == str(biz.id)))
    ).scalars().all()
    return [
        {
            "id": str(r.id),
            "provider": r.provider,
            "slot_label": r.slot_label,
            "key_fingerprint": r.key_fingerprint,
            "pipeline_stage": r.pipeline_stage,
            "rotation_generation": r.rotation_generation,
            "kill_switch_paused": bool(r.kill_switch_paused),
            "terms_accepted_version": r.terms_accepted_version,
            "last_rotated_at": r.last_rotated_at.isoformat() if r.last_rotated_at else None,
        }
        for r in rows
    ]


@router.post("/otp/request")
async def request_rotation_email_otp(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    biz = await _get_user_business(db, user)
    code, exp = await issue_email_rotation_otp(db, user=user, biz=biz)
    resend_key = os.environ.get("RESEND_API_KEY", "").strip()
    from_addr = os.environ.get("ORBE_TRANSACTIONAL_FROM", "seguranca@orbesystems.com.br").strip()
    if resend_key:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                await client.post(
                    "https://api.resend.com/emails",
                    headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"},
                    json={
                        "from": from_addr,
                        "to": [user.email],
                        "subject": "[Orbe Systems] Código OTP para Rotação Crítica de Chave",
                        "html": f"<p>Código OTP de uso único (expira em 10 min): <b>{code}</b></p>",
                    },
                )
        except Exception:
            pass
    return {"otp_sent": True, "recipient": user.email, "expires_at": exp.isoformat()}


@router.post("/rotate")
async def rotate_credential_endpoint(
    payload: RotateCredentialRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    biz = await _get_user_business(db, user)
    return await execute_rotation_pipeline(
        db,
        user=user,
        biz=biz,
        provider=payload.provider,
        slot_label=payload.slot_label,
        new_secret=payload.new_secret,
        terms_accepted=payload.terms_accepted,
        terms_version=payload.terms_version,
        totp_code=payload.totp_code,
        email_otp_code=payload.email_otp_code,
    )


@router.patch("/credentials/{cred_id}/kill-switch")
async def toggle_credential_kill_switch(
    cred_id: str,
    payload: KillSwitchPayload,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    biz = await _get_user_business(db, user)
    enforce_v1_internal_scope(user, biz)
    row = (
        await db.execute(
            select(ManagedApiCredential).where(
                ManagedApiCredential.id == str(cred_id),
                ManagedApiCredential.business_id == str(biz.id),
            )
        )
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Credencial não encontrada neste tenant.")
    row.kill_switch_paused = payload.paused
    await db.commit()
    return {"id": str(row.id), "kill_switch_paused": bool(row.kill_switch_paused)}
