"""
INHO – Router: EntityNotes & EntityFiles + Canal de Anotações / Reporte de Problemas da Tela
Widget de Anotações e Repositório de Arquivos transversal (spec §2.4 + Plano UX Fase 1)
"""
import json
import uuid
from datetime import datetime
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.deps import get_current_user
from db.session import get_db
from models.models import EntityFile, EntityNote, User
from routers.billing import _get_user_business
from routers.crm import get_uuid
from schemas.crm_schemas import (
    EntityFileCreate, EntityFileOut,
    EntityNoteCreate, EntityNoteOut,
)

router = APIRouter(prefix="/api/v1/notes", tags=["Notas & Arquivos"])


def _safe_author_uuid(raw_id: object):
    val = str(raw_id or "")
    try:
        uuid.UUID(val)
        return get_uuid(val)
    except ValueError:
        return get_uuid(str(uuid.uuid5(uuid.NAMESPACE_DNS, val or "anonymous")))


class UIFeedbackCreate(BaseModel):
    category: str = "DUVIDA"  # DUVIDA | FALHA | SUGESTAO | ANOTACAO
    context_screen: str = "/dashboard"
    screen_label: Optional[str] = None
    message: str


class UIFeedbackOut(BaseModel):
    id: UUID
    business_id: UUID
    category: str
    context_screen: str
    screen_label: str
    message: str
    author_id: str
    author_name: str
    created_at: datetime


@router.post("/feedback", response_model=UIFeedbackOut, status_code=status.HTTP_201_CREATED)
async def create_ui_feedback(
    payload: UIFeedbackCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Registra dúvida, falha ou anotação capturando automaticamente a tela atual e o operador."""
    clean_msg = (payload.message or "").strip()
    if not clean_msg:
        raise HTTPException(status_code=400, detail="Escreva sua dúvida, anotação ou o problema observado antes de enviar.")

    business = await _get_user_business(db, current_user)
    b_id = get_uuid(business.id)
    screen = (payload.context_screen or "/dashboard").strip()[:160]
    cat = (payload.category or "DUVIDA").strip().upper()[:30]
    label = (payload.screen_label or screen).strip()[:160]
    screen_entity_uuid = get_uuid(str(uuid.uuid5(uuid.NAMESPACE_URL, f"inho-ui:{screen}")))

    envelope = json.dumps(
        {
            "category": cat,
            "context_screen": screen,
            "screen_label": label,
            "message": clean_msg,
        },
        ensure_ascii=False,
    )

    note = EntityNote(
        business_id=b_id,
        entity_type="ui_feedback",
        entity_id=screen_entity_uuid,
        content=envelope,
        author_id=_safe_author_uuid(current_user.id),
        author_name=current_user.full_name or current_user.email or "Operador",
    )
    db.add(note)
    await db.commit()
    await db.refresh(note)

    return UIFeedbackOut(
        id=note.id,
        business_id=note.business_id,
        category=cat,
        context_screen=screen,
        screen_label=label,
        message=clean_msg,
        author_id=str(note.author_id),
        author_name=note.author_name,
        created_at=note.created_at,
    )


@router.get("/feedback", response_model=List[UIFeedbackOut])
async def list_ui_feedback(
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lista anotações e problemas reportados (Gestor vê toda a equipe; Operador vê os próprios)."""
    business = await _get_user_business(db, current_user)
    b_id = get_uuid(business.id)
    is_admin = (getattr(current_user, "role", "") or "").lower() in ("admin", "super_admin")

    stmt = select(EntityNote).where(
        EntityNote.business_id == b_id,
        EntityNote.entity_type == "ui_feedback",
    )
    if not is_admin:
        stmt = stmt.where(EntityNote.author_id == _safe_author_uuid(current_user.id))

    stmt = stmt.order_by(EntityNote.created_at.desc()).limit(max(1, min(limit, 200)))
    rows = (await db.execute(stmt)).scalars().all()

    items: List[UIFeedbackOut] = []
    for n in rows:
        cat = "ANOTACAO"
        screen = "/dashboard"
        label = "Painel"
        msg = n.content or ""
        try:
            parsed = json.loads(n.content or "{}")
            if isinstance(parsed, dict) and "message" in parsed:
                cat = str(parsed.get("category") or "ANOTACAO")
                screen = str(parsed.get("context_screen") or "/dashboard")
                label = str(parsed.get("screen_label") or screen)
                msg = str(parsed.get("message") or "")
        except Exception:
            pass
        items.append(
            UIFeedbackOut(
                id=n.id,
                business_id=n.business_id,
                category=cat,
                context_screen=screen,
                screen_label=label,
                message=msg,
                author_id=str(n.author_id),
                author_name=n.author_name,
                created_at=n.created_at,
            )
        )
    return items


# ── ENTITY NOTES ─────────────────────────────────────────────────

@router.post("/", response_model=EntityNoteOut, status_code=status.HTTP_201_CREATED)
async def create_note(
    payload: EntityNoteCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Cria uma anotação auditada vinculada a qualquer entidade."""
    business = await _get_user_business(db, current_user)
    note = EntityNote(
        business_id=get_uuid(business.id),
        entity_type=payload.entity_type,
        entity_id=get_uuid(payload.entity_id),
        content=payload.content,
        author_id=_safe_author_uuid(current_user.id),
        author_name=current_user.full_name,
    )
    db.add(note)
    await db.commit()
    await db.refresh(note)
    return note


@router.get("/", response_model=List[EntityNoteOut])
async def list_notes(
    entity_type: str,
    entity_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Lista todas as anotações de uma entidade específica."""
    business = await _get_user_business(db, current_user)
    result = await db.execute(
        select(EntityNote)
        .where(
            EntityNote.business_id == get_uuid(business.id),
            EntityNote.entity_type == entity_type,
            EntityNote.entity_id == get_uuid(entity_id),
        )
        .order_by(EntityNote.created_at.desc())
    )
    return result.scalars().all()


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(
    note_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Remove uma anotação (somente o autor ou ADMIN pode excluir)."""
    business = await _get_user_business(db, current_user)
    result = await db.execute(
        select(EntityNote).where(
            EntityNote.id == get_uuid(note_id),
            EntityNote.business_id == get_uuid(business.id),
        )
    )
    note = result.scalar_one_or_none()
    if not note:
        raise HTTPException(404, "Anotação não encontrada")

    # Somente o autor ou admin pode excluir (RBAC lowercase — Manual 06 §3)
    if (
        str(note.author_id) != str(_safe_author_uuid(current_user.id))
        and str(note.author_id) != str(current_user.id)
        and (current_user.role or "").lower() not in ["admin", "super_admin"]
    ):
        raise HTTPException(403, "Sem permissão para excluir esta anotação")

    await db.delete(note)
    await db.commit()


# ── ENTITY FILES ─────────────────────────────────────────────────

@router.post("/files/", response_model=EntityFileOut, status_code=status.HTTP_201_CREATED)
async def register_file(
    payload: EntityFileCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Registra metadados de arquivo após upload para S3/cloud.
    O cliente deve fazer upload diretamente para o storage e
    passar a URL resultante neste endpoint.
    """
    business = await _get_user_business(db, current_user)
    entity_file = EntityFile(
        business_id=get_uuid(business.id),
        entity_type=payload.entity_type,
        entity_id=get_uuid(payload.entity_id),
        filename=payload.filename,
        file_url=payload.file_url,
        file_category=payload.file_category,
        file_size=payload.file_size,
        uploaded_by=current_user.full_name,
    )
    db.add(entity_file)
    await db.commit()
    await db.refresh(entity_file)
    return entity_file


@router.get("/files/", response_model=List[EntityFileOut])
async def list_files(
    entity_type: str,
    entity_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Lista todos os arquivos vinculados a uma entidade."""
    business = await _get_user_business(db, current_user)
    result = await db.execute(
        select(EntityFile)
        .where(
            EntityFile.business_id == get_uuid(business.id),
            EntityFile.entity_type == entity_type,
            EntityFile.entity_id == get_uuid(entity_id),
        )
        .order_by(EntityFile.created_at.desc())
    )
    return result.scalars().all()


@router.delete("/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_file(
    file_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    business = await _get_user_business(db, current_user)
    result = await db.execute(
        select(EntityFile).where(
            EntityFile.id == get_uuid(file_id),
            EntityFile.business_id == get_uuid(business.id),
        )
    )
    entity_file = result.scalar_one_or_none()
    if not entity_file:
        raise HTTPException(404, "Arquivo não encontrado")
    await db.delete(entity_file)
    await db.commit()
