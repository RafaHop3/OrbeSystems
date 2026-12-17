"""
Rotacionador de Chaves Multi-Tenant v1 — Uso Interno Orbe Systems (Manual 59 / Bloco 5.4).
  - Envelope Encryption real AES-256-GCM: DEK exclusiva de 256 bits por credencial + AAD (`business_id:provider:slot`),
    DEK envolvida pela KEK `MultiFernet` (`FERNET_KEYS`);
  - Kill-switch externo: bloqueado para clientes externos até revisão jurídica dos Termos (`ORBE_KEY_ROTATOR_EXTERNAL_ENABLED=false` padrão);
  - MFA duplo obrigatório na rotação: TOTP RFC 6238 (`pyotp`) + OTP por e-mail de uso único;
  - Pipeline atômico `CREATE -> SYNC -> VERIFY -> REVOKE` sem jamais gravar plaintext em logs ou retornos.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Dict, Tuple

import pyotp
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.security import decrypt_secret, encrypt_secret
from models.models import AuditAction, Business, KeyRotationOtp, ManagedApiCredential, User
from services.audit import write_audit

ALLOWED_PILOT_PROVIDERS = ("GEMINI", "GROQ", "OPENROUTER", "ASAAS")


def _aad(business_id: str, provider: str, slot_label: str) -> bytes:
    return f"{business_id}:{provider.upper()}:{slot_label}".encode("utf-8")


def envelope_encrypt_aes256gcm(plaintext: str, *, business_id: str, provider: str, slot_label: str) -> Tuple[str, str, str, str]:
    if not plaintext or len(plaintext.strip()) < 8:
        raise HTTPException(status_code=422, detail="Chave secreta inválida ou muito curta.")
    clean = plaintext.strip()
    dek = os.urandom(32)  # 256-bit Data Encryption Key
    nonce = os.urandom(12)  # 96-bit GCM nonce
    ct = AESGCM(dek).encrypt(nonce, clean.encode("utf-8"), _aad(business_id, provider, slot_label))
    wrapped_dek = encrypt_secret(base64.urlsafe_b64encode(dek).decode("ascii"))
    fp = f"sha256:{hashlib.sha256(clean.encode('utf-8')).hexdigest()[:16]}"
    return (
        wrapped_dek,
        base64.urlsafe_b64encode(nonce).decode("ascii"),
        base64.urlsafe_b64encode(ct).decode("ascii"),
        fp,
    )


def envelope_decrypt_aes256gcm(row: ManagedApiCredential) -> str:
    try:
        dek_b64 = decrypt_secret(row.wrapped_dek)
        dek = base64.urlsafe_b64decode(dek_b64.encode("ascii"))
        nonce = base64.urlsafe_b64decode(row.nonce_b64.encode("ascii"))
        ct = base64.urlsafe_b64decode(row.ciphertext_b64.encode("ascii"))
        pt = AESGCM(dek).decrypt(nonce, ct, _aad(str(row.business_id), row.provider, row.slot_label))
        return pt.decode("utf-8")
    except Exception:
        raise HTTPException(status_code=403, detail="Falha de integridade AAD/AES-256-GCM ao abrir credencial.")


def enforce_v1_internal_scope(user: User, biz: Business) -> None:
    ext_open = os.environ.get("ORBE_KEY_ROTATOR_EXTERNAL_ENABLED", "false").strip().lower() == "true"
    role_norm = (user.role.value if hasattr(user.role, "value") else str(user.role or "")).strip().lower()
    is_internal = role_norm in ("super_admin", "superadmin") or (biz.name or "").strip().lower() == "orbe systems"
    if not is_internal and not ext_open:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Rotacionador v1 restrito ao uso interno Orbe Systems até validação jurídica dos Termos de Uso.",
        )
    if role_norm not in ("admin", "super_admin", "superadmin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Apenas administradores podem rotacionar chaves.")


async def issue_email_rotation_otp(db: AsyncSession, *, user: User, biz: Business) -> Tuple[str, datetime]:
    enforce_v1_internal_scope(user, biz)
    code = f"{secrets.randbelow(1_000_000):06d}"
    otp_hash = hashlib.sha256(f"{biz.id}:{user.id}:{code}".encode("utf-8")).hexdigest()
    exp = datetime.now(timezone.utc) + timedelta(minutes=10)
    db.add(KeyRotationOtp(business_id=str(biz.id), user_id=str(user.id), otp_hash=otp_hash, expires_at=exp))
    await db.commit()
    return code, exp


async def verify_dual_mfa_for_rotation(
    db: AsyncSession, *, user: User, biz: Business, totp_code: str, email_otp_code: str
) -> None:
    if not user.otp_secret:
        raise HTTPException(status_code=403, detail="TOTP (Authenticator) obrigatório para rotacionar chaves.")
    raw_totp_secret = decrypt_secret(user.otp_secret) or user.otp_secret
    if not pyotp.TOTP(raw_totp_secret).verify((totp_code or "").strip(), valid_window=1):
        raise HTTPException(status_code=401, detail="Código TOTP inválido.")

    expected_hash = hashlib.sha256(f"{biz.id}:{user.id}:{(email_otp_code or '').strip()}".encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    otps = (
        await db.execute(
            select(KeyRotationOtp).where(
                KeyRotationOtp.business_id == str(biz.id),
                KeyRotationOtp.user_id == str(user.id),
                KeyRotationOtp.consumed_at.is_(None),
            )
        )
    ).scalars().all()
    matched = None
    for row in otps:
        exp = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
        if exp >= now and hmac.compare_digest(row.otp_hash, expected_hash):
            matched = row
            break
    if matched is None:
        raise HTTPException(status_code=401, detail="Código OTP de e-mail inválido ou expirado.")
    matched.consumed_at = now


async def execute_rotation_pipeline(
    db: AsyncSession,
    *,
    user: User,
    biz: Business,
    provider: str,
    slot_label: str,
    new_secret: str,
    terms_accepted: bool,
    terms_version: str,
    totp_code: str,
    email_otp_code: str,
) -> Dict[str, object]:
    """Pipeline `CREATE -> SYNC -> VERIFY -> REVOKE` sem plaintext em logs nem no payload de retorno."""
    enforce_v1_internal_scope(user, biz)
    prov = (provider or "").strip().upper()
    if prov not in ALLOWED_PILOT_PROVIDERS:
        raise HTTPException(status_code=422, detail=f"Provedor piloto inválido. Permitidos: {', '.join(ALLOWED_PILOT_PROVIDERS)}.")
    if not terms_accepted or not (terms_version or "").strip():
        raise HTTPException(status_code=422, detail="Opt-in explícito dos Termos de Uso é obrigatório.")

    await verify_dual_mfa_for_rotation(db, user=user, biz=biz, totp_code=totp_code, email_otp_code=email_otp_code)

    slot = (slot_label or "primary").strip()[:80]
    row = (
        await db.execute(
            select(ManagedApiCredential).where(
                ManagedApiCredential.business_id == str(biz.id),
                ManagedApiCredential.provider == prov,
                ManagedApiCredential.slot_label == slot,
            )
        )
    ).scalar_one_or_none()
    if row and row.kill_switch_paused:
        raise HTTPException(status_code=423, detail="Kill-switch ativo para este slot; reative antes de rotacionar.")

    old_fp = row.key_fingerprint if row else None
    # Etapa 1 & 2: CREATE + SYNC (Envelope AES-256-GCM)
    w_dek, nonce_b64, ct_b64, new_fp = envelope_encrypt_aes256gcm(
        new_secret, business_id=str(biz.id), provider=prov, slot_label=slot
    )
    now = datetime.now(timezone.utc)
    if row is None:
        row = ManagedApiCredential(
            business_id=str(biz.id),
            provider=prov,
            slot_label=slot,
            wrapped_dek=w_dek,
            nonce_b64=nonce_b64,
            ciphertext_b64=ct_b64,
            key_fingerprint=new_fp,
            terms_accepted_version=terms_version.strip(),
            terms_accepted_at=now,
            pipeline_stage="SYNCED",
            rotation_generation=1,
            last_rotated_at=now,
        )
        db.add(row)
        await db.flush()
    else:
        row.wrapped_dek = w_dek
        row.nonce_b64 = nonce_b64
        row.ciphertext_b64 = ct_b64
        row.key_fingerprint = new_fp
        row.terms_accepted_version = terms_version.strip()
        row.terms_accepted_at = now
        row.rotation_generation = int(row.rotation_generation or 1) + 1
        row.last_rotated_at = now

    # Etapa 3: VERIFY (round-trip criptográfico AAD/AES-256-GCM sem expor o valor)
    opened = envelope_decrypt_aes256gcm(row)
    if not hmac.compare_digest(opened, new_secret.strip()):
        raise HTTPException(status_code=500, detail="Falha na etapa VERIFY do envelope AES-256-GCM.")
    # Etapa 4: REVOKE do material anterior (substituído atomicamente) + marca VERIFIED
    row.pipeline_stage = "VERIFIED"

    await write_audit(
        db,
        AuditAction.UPDATE,
        "managed_api_credentials",
        user_id=user.id,
        user_name=user.full_name,
        business_id=biz.id,
        entity_id=str(row.id),
        detail={
            "pipeline": ["CREATE", "SYNC", "VERIFY", "REVOKE_PREVIOUS"],
            "provider": prov,
            "slot_label": slot,
            "previous_fingerprint": old_fp,
            "new_fingerprint": new_fp,
            "generation": row.rotation_generation,
            "terms_version": row.terms_accepted_version,
        },
    )
    await db.commit()
    return {
        "id": str(row.id),
        "provider": prov,
        "slot_label": slot,
        "key_fingerprint": new_fp,
        "pipeline_stage": row.pipeline_stage,
        "pipeline_steps": ["CREATE", "SYNC", "VERIFY", "REVOKE_PREVIOUS"],
        "rotation_generation": row.rotation_generation,
        "kill_switch_paused": bool(row.kill_switch_paused),
    }
