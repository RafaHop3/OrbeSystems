from datetime import datetime, timezone
import json
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import text
from sqlalchemy.orm import Session

from inho_database import get_inho_db
from security.auth import get_current_admin_user, get_password_hash
from utils.logger import admin_logger

router = APIRouter()
limiter = Limiter(key_func=get_remote_address)

PLAN_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "INHO_ESSENCIAL": {
        "max_operators": 3,
        "monthly_ai_quota": 500,
        "ai_rag_enabled": False,
        "ai_rag_max_chunks": 0,
        "cbm_predictive_enabled": False,
        "cooperativa_module_enabled": False,
        "turismo_module_enabled": False,
        "pdv_terminal_enabled": True,
        "tech_services_module_enabled": False,
        "ai_tier_profile": "TUTORA_FREE",
    },
    "INHO_PRO_IA": {
        "max_operators": 8,
        "monthly_ai_quota": 2500,
        "ai_rag_enabled": True,
        "ai_rag_max_chunks": 25,
        "cbm_predictive_enabled": True,
        "cooperativa_module_enabled": False,
        "turismo_module_enabled": False,
        "pdv_terminal_enabled": True,
        "tech_services_module_enabled": False,
        "ai_tier_profile": "HUB_PRO",
    },
    "INHO_COOPERATIVA_OURO": {
        "max_operators": 25,
        "monthly_ai_quota": 5000,
        "ai_rag_enabled": True,
        "ai_rag_max_chunks": 999999,
        "cbm_predictive_enabled": True,
        "cooperativa_module_enabled": True,
        "turismo_module_enabled": True,
        "pdv_terminal_enabled": True,
        "tech_services_module_enabled": False,
        "ai_tier_profile": "HUB_ENTERPRISE",
    },
    "INHO_PILOTO_CUSTOM": {
        "max_operators": 5,
        "monthly_ai_quota": 1000,
        "ai_rag_enabled": True,
        "ai_rag_max_chunks": 50,
        "cbm_predictive_enabled": False,
        "cooperativa_module_enabled": True,
        "turismo_module_enabled": False,
        "pdv_terminal_enabled": False,
        "tech_services_module_enabled": False,
        "ai_tier_profile": "PILOTO_CUSTOM",
    },
}

INTERNAL_STAFF_EMAILS = {
    "rafael@orbesystems.com.br",
    "rafael_admin@orbesystems.com.br",
    "admin@orbesystems.com.br",
    "financeiro@orbesystems.com.br",
}


def _is_sqlite(db: Session) -> bool:
    bind = db.get_bind()
    return bool(bind and str(bind.dialect.name).lower() == "sqlite")


def _tbl(db: Session, name: str) -> str:
    if _is_sqlite(db):
        return name
    if name == "users":
        return "public.users"
    return f"inho.{name}"


def _ensure_inho_governance_schema(db: Session) -> None:
    if _is_sqlite(db):
        return
    ddl_list = [
        "ALTER TABLE public.users ADD COLUMN IF NOT EXISTS full_name VARCHAR(255)",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS plan_tier VARCHAR(40) NOT NULL DEFAULT 'INHO_ESSENCIAL'",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS billing_cycle VARCHAR(20) NOT NULL DEFAULT 'MONTHLY'",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS vertical_type VARCHAR(40) NOT NULL DEFAULT 'SERVICOS_B2B'",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS max_operators INTEGER NOT NULL DEFAULT 3",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS ai_rag_enabled BOOLEAN NOT NULL DEFAULT FALSE",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS ai_rag_max_chunks INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS cbm_predictive_enabled BOOLEAN NOT NULL DEFAULT FALSE",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS cooperativa_module_enabled BOOLEAN NOT NULL DEFAULT FALSE",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS turismo_module_enabled BOOLEAN NOT NULL DEFAULT FALSE",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS pdv_terminal_enabled BOOLEAN NOT NULL DEFAULT TRUE",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS tech_services_module_enabled BOOLEAN NOT NULL DEFAULT FALSE",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS infinitepay_module_enabled BOOLEAN NOT NULL DEFAULT FALSE",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS monthly_ai_quota INTEGER NOT NULL DEFAULT 500",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS monthly_ai_used INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS ai_tier_profile VARCHAR(30) NOT NULL DEFAULT 'TUTORA_FREE'",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS subscription_status VARCHAR(20) NOT NULL DEFAULT 'active'",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS entitlements_customized BOOLEAN NOT NULL DEFAULT FALSE",
        "ALTER TABLE inho.business_operators ADD COLUMN IF NOT EXISTS role VARCHAR(50) NOT NULL DEFAULT 'operator'",
    ]
    for stmt in ddl_list:
        try:
            db.execute(text(stmt))
            db.commit()
        except Exception:
            db.rollback()


def _normalize_role_str(raw_role: Optional[str]) -> str:
    r = (raw_role or "operator").strip().lower()
    if r in ("superadmin", "super_admin", "master", "master_admin", "master admin"):
        return "super_admin"
    if r in ("admin", "admin_tenant", "assinante inho", "assinante inho (admin)", "inhoadmin", "inho_admin"):
        return "admin"
    if r in ("viewer", "visualizador", "auditor"):
        return "viewer"
    return "operator"


def _resolve_pg_enum_role(db: Session, target_role: str) -> str:
    norm = _normalize_role_str(target_role)
    if _is_sqlite(db):
        return norm
    try:
        res = db.execute(
            text("SELECT enumlabel FROM pg_enum JOIN pg_type ON pg_enum.enumtypid = pg_type.oid WHERE typname = 'userrole';")
        ).fetchall()
        valid_roles = [r[0] for r in res]
        for r in valid_roles:
            if r.lower() == norm:
                return r
    except Exception:
        pass
    return norm


def _record_admin_audit(
    db: Session,
    *,
    business_id: Optional[str],
    admin_email: str,
    action: str,
    entity: str,
    entity_id: Optional[str],
    detail_dict: Dict[str, Any],
    request: Optional[Request] = None,
) -> None:
    audit_tbl = _tbl(db, "audit_logs")
    ip_addr = request.client.host if (request and request.client) else None
    ua = request.headers.get("user-agent", "")[:500] if request else None
    try:
        db.execute(
            text(
                f"INSERT INTO {audit_tbl} (id, business_id, user_id, user_name, user_role, action, entity, entity_id, detail, ip_address, user_agent, timestamp) "
                "VALUES (:id, :bid, NULL, :uname, 'super_admin', :act, :ent, :eid, :det, :ip, :ua, :ts)"
            ),
            {
                "id": str(uuid.uuid4()),
                "bid": business_id,
                "uname": admin_email,
                "act": action,
                "ent": entity,
                "eid": entity_id,
                "det": json.dumps(detail_dict, ensure_ascii=False),
                "ip": ip_addr,
                "ua": ua,
                "ts": datetime.now(timezone.utc),
            },
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        admin_logger.warning(f"Audit write warning in admin_inho: {exc}")


# ── Schemas ──────────────────────────────────────────────────────────────────

class CreateInhoUserSchema(BaseModel):
    email: EmailStr
    full_name: str
    password: str
    role: str = "operator"
    is_active: bool = True
    business_id: Optional[str] = None


class PatchInhoUserSchema(BaseModel):
    role: Optional[str] = None
    password: Optional[str] = None
    full_name: Optional[str] = None
    subscription_status: Optional[str] = None


class CreateInhoNodeSchema(BaseModel):
    business_name: str
    cnpj: Optional[str] = None
    plan_tier: str = "INHO_ESSENCIAL"
    billing_cycle: str = "MONTHLY"
    vertical_type: str = "SERVICOS_B2B"
    admin_email: EmailStr
    admin_full_name: str
    admin_password: str
    max_operators: Optional[int] = None
    monthly_ai_quota: Optional[int] = None
    ai_rag_enabled: Optional[bool] = None
    cbm_predictive_enabled: Optional[bool] = None
    cooperativa_module_enabled: Optional[bool] = None
    turismo_module_enabled: Optional[bool] = None
    pdv_terminal_enabled: Optional[bool] = None
    tech_services_module_enabled: Optional[bool] = None


class PatchNodeEntitlementsSchema(BaseModel):
    name: Optional[str] = None
    plan_tier: Optional[str] = None
    billing_cycle: Optional[str] = None
    vertical_type: Optional[str] = None
    subscription_status: Optional[str] = None
    max_operators: Optional[int] = None
    monthly_ai_quota: Optional[int] = None
    ai_rag_max_chunks: Optional[int] = None
    ai_rag_enabled: Optional[bool] = None
    cbm_predictive_enabled: Optional[bool] = None
    cooperativa_module_enabled: Optional[bool] = None
    turismo_module_enabled: Optional[bool] = None
    pdv_terminal_enabled: Optional[bool] = None
    tech_services_module_enabled: Optional[bool] = None
    infinitepay_module_enabled: Optional[bool] = None
    apply_tier_defaults: bool = False


# ── Nodes / Tenants Governance Endpoints (Manual 49 §2.2) ────────────────────

@router.get("/nodes")
async def list_inho_nodes(
    admin_email: str = Depends(get_current_admin_user),
    db: Session = Depends(get_inho_db),
):
    """
    Retorna a topologia hierárquica por Nó Corporativo (`inho.businesses`) separada
    da Equipe Interna Orbe (`super_admin`), com contadores de licenças, consumo de IA
    e badges 100% normalizadas em lowercase.
    """
    _ensure_inho_governance_schema(db)
    users_tbl = _tbl(db, "users")
    biz_tbl = _tbl(db, "businesses")
    ops_tbl = _tbl(db, "business_operators")

    all_users_rows = db.execute(
        text(
            f"SELECT id, email, role, is_email_verified, created_at, full_name, subscription_status "
            f"FROM {users_tbl} ORDER BY created_at DESC"
        )
    ).fetchall()

    users_by_id: Dict[str, Dict[str, Any]] = {}
    for u in all_users_rows:
        uid = str(u[0])
        email_str = str(u[1] or "").strip().lower()
        norm_role = _normalize_role_str(str(u[2] or "operator"))
        sub_st = str(u[6] or "active").strip().lower()
        users_by_id[uid] = {
            "id": uid,
            "email": email_str,
            "full_name": u[5] or (email_str.split("@")[0].title() if email_str else "Usuário INHO"),
            "role": norm_role,
            "subscription_status": sub_st,
            "is_active": sub_st == "active",
            "is_verified": bool(u[3]),
            "created_at": u[4].isoformat() if hasattr(u[4], "isoformat") and u[4] else str(u[4] or ""),
        }

    biz_rows = db.execute(
        text(
            f"SELECT id, user_id, name, cnpj, category, plan_tier, billing_cycle, vertical_type, "
            f"max_operators, ai_rag_enabled, ai_rag_max_chunks, cbm_predictive_enabled, "
            f"cooperativa_module_enabled, turismo_module_enabled, pdv_terminal_enabled, "
            f"monthly_ai_quota, monthly_ai_used, ai_tier_profile, subscription_status, created_at, "
            f"tech_services_module_enabled, infinitepay_module_enabled "
            f"FROM {biz_tbl} ORDER BY created_at DESC"
        )
    ).fetchall()

    op_links = db.execute(
        text(f"SELECT business_id, user_id, role FROM {ops_tbl}")
    ).fetchall()

    biz_members_map: Dict[str, List[Dict[str, Any]]] = {}
    assigned_user_ids = set()

    for link in op_links:
        bid = str(link[0])
        uid = str(link[1])
        link_role = _normalize_role_str(str(link[2] or "operator"))
        if uid in users_by_id:
            u_copy = dict(users_by_id[uid])
            if u_copy["role"] not in ("admin", "super_admin"):
                u_copy["role"] = link_role
            biz_members_map.setdefault(bid, []).append(u_copy)
            assigned_user_ids.add(uid)

    nodes = []
    for b in biz_rows:
        bid = str(b[0])
        owner_id = str(b[1])
        members = {m["id"]: m for m in biz_members_map.get(bid, [])}
        if owner_id in users_by_id:
            owner_copy = dict(users_by_id[owner_id])
            if owner_copy["role"] != "super_admin":
                owner_copy["role"] = "admin"
            members[owner_id] = owner_copy
            assigned_user_ids.add(owner_id)

        member_list = sorted(
            members.values(),
            key=lambda x: (0 if x["role"] in ("admin", "super_admin") else 1, x["full_name"].lower()),
        )

        # Separa contas internas da holding se a empresa for apenas placeholder pessoal de superadmin
        owner_user = users_by_id.get(owner_id)
        if (
            owner_user
            and (owner_user["role"] == "super_admin" or owner_user["email"] in INTERNAL_STAFF_EMAILS)
            and str(b[2] or "").startswith("Empresa de ")
            and len(member_list) <= 1
        ):
            continue

        plan_tier = str(b[5] or "INHO_ESSENCIAL").strip().upper()
        sub_status = str(b[18] or "active").strip().lower()
        nodes.append({
            "id": bid,
            "short_id": bid[:8],
            "owner_user_id": owner_id,
            "name": str(b[2] or "Empresa sem Nome"),
            "cnpj": b[3],
            "category": str(b[4] or "OUTROS").upper(),
            "plan_tier": plan_tier,
            "billing_cycle": str(b[6] or "MONTHLY").upper(),
            "vertical_type": str(b[7] or "SERVICOS_B2B").upper(),
            "max_operators": int(b[8] or 3),
            "operators_count": len(member_list),
            "ai_rag_enabled": bool(b[9]),
            "ai_rag_max_chunks": int(b[10] or 0),
            "cbm_predictive_enabled": bool(b[11]),
            "cooperativa_module_enabled": bool(b[12]),
            "turismo_module_enabled": bool(b[13]),
            "pdv_terminal_enabled": True if b[14] is None else bool(b[14]),
            "tech_services_module_enabled": bool(b[20]) if len(b) > 20 else False,
            "infinitepay_module_enabled": bool(b[21]) if len(b) > 21 else False,
            "monthly_ai_quota": int(b[15] or 0),
            "monthly_ai_used": int(b[16] or 0),
            "ai_tier_profile": str(b[17] or "NONE"),
            "subscription_status": sub_status,
            "created_at": b[19].isoformat() if hasattr(b[19], "isoformat") and b[19] else str(b[19] or ""),
            "operators": member_list,
        })

    internal_admins = []
    for uid, u in users_by_id.items():
        if u["role"] == "super_admin" or u["email"] in INTERNAL_STAFF_EMAILS or uid not in assigned_user_ids:
            if u["role"] in ("super_admin", "admin") or u["email"].endswith("@orbesystems.com.br"):
                internal_admins.append(u)

    return {
        "nodes": nodes,
        "internal_admins": internal_admins,
        "summary": {
            "total_nodes": len(nodes),
            "active_nodes": sum(1 for n in nodes if n["subscription_status"] == "active"),
            "paused_nodes": sum(1 for n in nodes if n["subscription_status"] != "active"),
            "total_internal_admins": len(internal_admins),
        },
    }


@router.post("/nodes")
@limiter.limit("10/minute")
async def create_inho_node(
    data: CreateInhoNodeSchema,
    request: Request,
    admin_email: str = Depends(get_current_admin_user),
    db: Session = Depends(get_inho_db),
):
    """
    Criação atômica do Nó Corporativo (`inho.businesses`) + primeiro usuário
    com perfil `admin` (`public.users`) + vínculo `inho.business_operators`.
    """
    _ensure_inho_governance_schema(db)
    users_tbl = _tbl(db, "users")
    biz_tbl = _tbl(db, "businesses")
    ops_tbl = _tbl(db, "business_operators")

    clean_email = data.admin_email.strip().lower()
    clean_admin_name = data.admin_full_name.strip() or clean_email.split("@")[0].title()
    clean_biz_name = data.business_name.strip()
    if not clean_biz_name:
        raise HTTPException(status_code=400, detail="Informe a Razão Social / Nome do Nó Corporativo.")
    if len(data.admin_password) < 6:
        raise HTTPException(status_code=400, detail="A senha inicial deve ter pelo menos 6 caracteres.")

    exists = db.execute(
        text(f"SELECT id FROM {users_tbl} WHERE LOWER(email) = :email"),
        {"email": clean_email},
    ).fetchone()
    if exists:
        raise HTTPException(status_code=409, detail="Este e-mail já está cadastrado na base INHO.")

    tier = (data.plan_tier or "INHO_ESSENCIAL").strip().upper()
    defaults = PLAN_DEFAULTS.get(tier, PLAN_DEFAULTS["INHO_ESSENCIAL"])
    vert = (data.vertical_type or "SERVICOS_B2B").strip().upper()
    cat_map = {
        "COOPERATIVISMO": "COOPERATIVA",
        "VAREJO_PDV": "MERCADOS_E_AFINS",
        "TURISMO": "TURISMO",
        "SERVICOS_B2B": "SERVICOS",
        "TECH_SAAS_B2B": "SERVICOS",
    }
    db_category = cat_map.get(vert, "OUTROS")

    user_id = str(uuid.uuid4())
    biz_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    hashed_pw = get_password_hash(data.admin_password)
    db_role = _resolve_pg_enum_role(db, "admin")

    max_ops = data.max_operators if data.max_operators is not None else defaults["max_operators"]
    ai_quota = data.monthly_ai_quota if data.monthly_ai_quota is not None else defaults["monthly_ai_quota"]
    rag_en = data.ai_rag_enabled if data.ai_rag_enabled is not None else defaults["ai_rag_enabled"]
    cbm_en = data.cbm_predictive_enabled if data.cbm_predictive_enabled is not None else defaults["cbm_predictive_enabled"]
    coop_en = data.cooperativa_module_enabled if data.cooperativa_module_enabled is not None else (defaults["cooperativa_module_enabled"] or vert == "COOPERATIVISMO")
    tur_en = data.turismo_module_enabled if data.turismo_module_enabled is not None else (defaults["turismo_module_enabled"] or vert == "TURISMO")
    pos_en = data.pdv_terminal_enabled if data.pdv_terminal_enabled is not None else defaults["pdv_terminal_enabled"]
    tech_en = data.tech_services_module_enabled if data.tech_services_module_enabled is not None else (defaults.get("tech_services_module_enabled", False) or vert == "TECH_SAAS_B2B")

    try:
        db.execute(
            text(
                f"INSERT INTO {users_tbl} (id, email, full_name, password_hash, role, is_email_verified, subscription_status, created_at) "
                "VALUES (:uid, :email, :fn, :pw, :role, :ver, 'active', :now)"
            ),
            {
                "uid": user_id,
                "email": clean_email,
                "fn": clean_admin_name,
                "pw": hashed_pw,
                "role": db_role,
                "ver": True,
                "now": now,
            },
        )
        db.execute(
            text(
                f"INSERT INTO {biz_tbl} (id, user_id, name, cnpj, category, cashflow_horizon_months, plan_tier, billing_cycle, "
                "vertical_type, max_operators, ai_rag_enabled, ai_rag_max_chunks, cbm_predictive_enabled, cooperativa_module_enabled, "
                "turismo_module_enabled, pdv_terminal_enabled, tech_services_module_enabled, monthly_ai_quota, monthly_ai_used, ai_tier_profile, "
                "subscription_status, entitlements_customized, created_at, updated_at) "
                "VALUES (:bid, :uid, :bname, :cnpj, :cat, 6, :tier, :cycle, :vert, :max_ops, :rag, :rag_max, :cbm, :coop, :tur, :pos, :tech, :quota, 0, :prof, 'active', :cust, :now, :now)"
            ),
            {
                "bid": biz_id,
                "uid": user_id,
                "bname": clean_biz_name,
                "cnpj": (data.cnpj or "").strip() or None,
                "cat": db_category,
                "tier": tier,
                "cycle": (data.billing_cycle or "MONTHLY").strip().upper(),
                "vert": vert,
                "max_ops": max_ops,
                "rag": rag_en,
                "rag_max": defaults["ai_rag_max_chunks"] if rag_en else 0,
                "cbm": cbm_en,
                "coop": coop_en,
                "tur": tur_en,
                "pos": pos_en,
                "tech": tech_en,
                "quota": ai_quota,
                "prof": defaults["ai_tier_profile"],
                "cust": True,
                "now": now,
            },
        )
        db.execute(
            text(
                f"INSERT INTO {ops_tbl} (id, business_id, user_id, role, created_at) "
                "VALUES (:opid, :bid, :uid, 'admin', :now)"
            ),
            {"opid": str(uuid.uuid4()), "bid": biz_id, "uid": user_id, "now": now},
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Falha ao provisionar nó corporativo: {exc}")

    _record_admin_audit(
        db,
        business_id=biz_id,
        admin_email=admin_email,
        action="CREATE",
        entity="BusinessNode",
        entity_id=biz_id,
        detail_dict={
            "event": "CREATE_INHO_NODE",
            "business_name": clean_biz_name,
            "plan_tier": tier,
            "vertical_type": vert,
            "admin_email": clean_email,
        },
        request=request,
    )
    return {"status": "success", "business_id": biz_id, "admin_user_id": user_id}


@router.patch("/nodes/{business_id}/entitlements")
async def patch_node_entitlements(
    business_id: str,
    data: PatchNodeEntitlementsSchema,
    request: Request,
    admin_email: str = Depends(get_current_admin_user),
    db: Session = Depends(get_inho_db),
):
    """
    Persiste alterações de `plan_tier`, `vertical_type`, limites de operadores,
    cotas de IA e toggles de módulos por nó corporativo, auditando em `inho.audit_logs`.
    """
    _ensure_inho_governance_schema(db)
    biz_tbl = _tbl(db, "businesses")
    users_tbl = _tbl(db, "users")

    row = db.execute(
        text(f"SELECT id, user_id, name, plan_tier FROM {biz_tbl} WHERE CAST(id AS VARCHAR) = :bid"),
        {"bid": business_id},
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Nó corporativo não encontrado.")

    owner_id = str(row[1])
    updates = ["entitlements_customized = :cust", "updated_at = :now"]
    params: Dict[str, Any] = {
        "bid": business_id,
        "cust": True,
        "now": datetime.now(timezone.utc),
    }
    audit_changes: Dict[str, Any] = {}

    if data.plan_tier is not None:
        tier = data.plan_tier.strip().upper()
        updates.append("plan_tier = :plan_tier")
        params["plan_tier"] = tier
        audit_changes["plan_tier"] = tier
        if data.apply_tier_defaults and tier in PLAN_DEFAULTS:
            d = PLAN_DEFAULTS[tier]
            for col_k, col_v in d.items():
                updates.append(f"{col_k} = :{col_k}")
                params[col_k] = col_v
                audit_changes[col_k] = col_v

    scalar_fields = [
        ("name", data.name.strip() if data.name else None),
        ("billing_cycle", data.billing_cycle.strip().upper() if data.billing_cycle else None),
        ("vertical_type", data.vertical_type.strip().upper() if data.vertical_type else None),
        ("subscription_status", data.subscription_status.strip().lower() if data.subscription_status else None),
        ("max_operators", data.max_operators),
        ("monthly_ai_quota", data.monthly_ai_quota),
        ("ai_rag_max_chunks", data.ai_rag_max_chunks),
        ("ai_rag_enabled", data.ai_rag_enabled),
        ("cbm_predictive_enabled", data.cbm_predictive_enabled),
        ("cooperativa_module_enabled", data.cooperativa_module_enabled),
        ("turismo_module_enabled", data.turismo_module_enabled),
        ("pdv_terminal_enabled", data.pdv_terminal_enabled),
        ("tech_services_module_enabled", data.tech_services_module_enabled),
        ("infinitepay_module_enabled", data.infinitepay_module_enabled),
    ]

    for col_name, val in scalar_fields:
        if val is not None and col_name not in params:
            updates.append(f"{col_name} = :{col_name}")
            params[col_name] = val
            audit_changes[col_name] = val

    if data.vertical_type:
        vert_map = {
            "COOPERATIVISMO": "COOPERATIVA",
            "VAREJO_PDV": "MERCADOS_E_AFINS",
            "TURISMO": "TURISMO",
            "SERVICOS_B2B": "SERVICOS",
            "TECH_SAAS_B2B": "SERVICOS",
        }
        mapped_cat = vert_map.get(data.vertical_type.strip().upper())
        if mapped_cat:
            updates.append("category = :cat")
            params["cat"] = mapped_cat

    try:
        db.execute(
            text(f"UPDATE {biz_tbl} SET {', '.join(updates)} WHERE CAST(id AS VARCHAR) = :bid"),
            params,
        )
        if data.subscription_status is not None:
            new_u_st = "active" if data.subscription_status.strip().lower() == "active" else "suspended"
            db.execute(
                text(f"UPDATE {users_tbl} SET subscription_status = :st WHERE CAST(id AS VARCHAR) = :uid"),
                {"st": new_u_st, "uid": owner_id},
            )
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Erro ao salvar entitlements do nó: {exc}")

    _record_admin_audit(
        db,
        business_id=business_id,
        admin_email=admin_email,
        action="UPDATE",
        entity="BusinessEntitlements",
        entity_id=business_id,
        detail_dict={"event": "PATCH_NODE_ENTITLEMENTS", "changes": audit_changes},
        request=request,
    )
    return {"status": "success", "business_id": business_id, "updated": audit_changes}


# ── Retrocompatible User Endpoints ───────────────────────────────────────────

@router.get("/users")
async def list_inho_users(
    skip: int = 0,
    limit: int = 100,
    admin_email: str = Depends(get_current_admin_user),
    db: Session = Depends(get_inho_db),
):
    _ensure_inho_governance_schema(db)
    users_tbl = _tbl(db, "users")
    query = text(
        f"SELECT id, email, role, is_email_verified, created_at, full_name, subscription_status "
        f"FROM {users_tbl} ORDER BY created_at DESC OFFSET :skip LIMIT :limit"
    )
    result = db.execute(query, {"skip": skip, "limit": limit})
    users = []
    for row in result:
        sub_st = str(row[6] or "active").strip().lower()
        users.append({
            "id": str(row[0]),
            "email": row[1],
            "full_name": row[5] or (row[1].split("@")[0] if row[1] else "Administrador INHO"),
            "role": _normalize_role_str(str(row[2] or "admin")),
            "subscription_status": sub_st,
            "is_active": sub_st == "active",
            "created_at": row[4].isoformat() if hasattr(row[4], "isoformat") and row[4] else str(row[4] or ""),
            "is_verified": bool(row[3]),
            "is_mfa_enabled": False,
        })
    return users


@router.post("/users")
@limiter.limit("10/minute")
async def create_inho_user(
    data: CreateInhoUserSchema,
    request: Request,
    admin_email: str = Depends(get_current_admin_user),
    db: Session = Depends(get_inho_db),
):
    _ensure_inho_governance_schema(db)
    users_tbl = _tbl(db, "users")
    biz_tbl = _tbl(db, "businesses")
    ops_tbl = _tbl(db, "business_operators")

    clean_email = data.email.strip().lower()
    clean_name = (data.full_name or "").strip() or clean_email.split("@")[0]
    if db.execute(text(f"SELECT id FROM {users_tbl} WHERE LOWER(email) = :email"), {"email": clean_email}).fetchone():
        raise HTTPException(status_code=400, detail="Identidade INHO já existe")

    hashed_pw = get_password_hash(data.password)
    user_id = str(uuid.uuid4())
    norm_role = _normalize_role_str(data.role)
    db_role = _resolve_pg_enum_role(db, norm_role)
    now = datetime.now(timezone.utc)

    try:
        db.execute(
            text(
                f"INSERT INTO {users_tbl} (id, email, full_name, password_hash, role, is_email_verified, subscription_status, created_at) "
                "VALUES (:uid, :email, :full_name, :pw, :role, :ver, 'active', :now)"
            ),
            {
                "uid": user_id,
                "email": clean_email,
                "full_name": clean_name,
                "pw": hashed_pw,
                "role": db_role,
                "ver": True,
                "now": now,
            },
        )

        if norm_role != "super_admin":
            biz_id = (data.business_id or "").strip() or None
            if not biz_id and norm_role == "operator":
                existing_biz = db.execute(text(f"SELECT id FROM {biz_tbl} ORDER BY created_at DESC LIMIT 1")).fetchone()
                if existing_biz:
                    biz_id = str(existing_biz[0])

            if not biz_id:
                biz_id = str(uuid.uuid4())
                db.execute(
                    text(
                        f"INSERT INTO {biz_tbl} (id, user_id, name, category, cashflow_horizon_months, created_at, updated_at) "
                        "VALUES (:bid, :uid, :bname, 'SERVICOS', 6, :now, :now)"
                    ),
                    {"bid": biz_id, "uid": user_id, "bname": f"Empresa de {clean_name}", "now": now},
                )

            db.execute(
                text(
                    f"INSERT INTO {ops_tbl} (id, business_id, user_id, role, created_at) "
                    "VALUES (:opid, :bid, :uid, :oprole, :now)"
                ),
                {"opid": str(uuid.uuid4()), "bid": biz_id, "uid": user_id, "oprole": norm_role, "now": now},
            )
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

    admin_logger.info(f"Admin {admin_email} created INHO user {clean_email} (role={norm_role})")
    return {"status": "success", "user_id": user_id}


@router.patch("/users/{user_id}")
async def patch_inho_user(
    user_id: str,
    data: PatchInhoUserSchema,
    request: Request,
    admin_email: str = Depends(get_current_admin_user),
    db: Session = Depends(get_inho_db),
):
    _ensure_inho_governance_schema(db)
    users_tbl = _tbl(db, "users")
    updates = []
    params: Dict[str, Any] = {"uid": user_id}

    if data.role:
        db_role = _resolve_pg_enum_role(db, data.role)
        updates.append("role = :new_role")
        params["new_role"] = db_role

    if data.full_name is not None and data.full_name.strip():
        updates.append("full_name = :fn")
        params["fn"] = data.full_name.strip()

    if data.password:
        updates.append("password_hash = :pw")
        params["pw"] = get_password_hash(data.password)
        # Garantir reativação imediata ao redefinir senha pelo painel Master
        if data.subscription_status is None:
            updates.append("subscription_status = 'active'")

    if data.subscription_status is not None:
        updates.append("subscription_status = :sub_st")
        params["sub_st"] = data.subscription_status.strip().lower()

    if not updates:
        raise HTTPException(status_code=400, detail="Nenhuma alteração informada.")

    result = db.execute(
        text(f"UPDATE {users_tbl} SET {', '.join(updates)} WHERE CAST(id AS VARCHAR) = :uid"),
        params,
    )
    if result.rowcount == 0:
        db.rollback()
        raise HTTPException(status_code=404, detail="Usuário INHO não encontrado.")
    db.commit()
    admin_logger.info(f"Admin {admin_email} updated user {user_id}")
    return {"status": "success", "message": "Updated successfully"}


@router.delete("/users/{user_id}")
async def delete_inho_user(
    user_id: str,
    request: Request,
    admin_email: str = Depends(get_current_admin_user),
    db: Session = Depends(get_inho_db),
):
    from sqlalchemy.exc import IntegrityError
    users_tbl = _tbl(db, "users")
    try:
        res = db.execute(text(f"DELETE FROM {users_tbl} WHERE CAST(id AS VARCHAR) = :uid"), {"uid": user_id})
        if res.rowcount == 0:
            raise HTTPException(status_code=404, detail="Usuário INHO não encontrado")
        db.commit()
        return {"status": "success"}
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Entidade anexada a registros críticos (Auditoria/Pagamentos). Use pausar/suspender em vez de remover.",
        )


@router.get("/audit-logs")
async def list_inho_audit_logs(
    skip: int = 0,
    limit: int = 50,
    admin_email: str = Depends(get_current_admin_user),
    db: Session = Depends(get_inho_db),
):
    audit_tbl = _tbl(db, "audit_logs")
    query = text(
        f"SELECT id, user_id, user_name, user_role, action, entity, entity_id, detail, ip_address, user_agent, timestamp as created_at "
        f"FROM {audit_tbl} ORDER BY timestamp DESC OFFSET :skip LIMIT :limit"
    )
    result = db.execute(query, {"skip": skip, "limit": limit})
    return [
        {
            "id": str(row[0]),
            "user_id": str(row[1]) if row[1] else None,
            "user_name": str(row[2]) if row[2] else "Sistema",
            "user_role": _normalize_role_str(str(row[3])) if row[3] else "automacao",
            "action": str(row[4]),
            "entity": str(row[5]),
            "entity_id": str(row[6]) if row[6] else None,
            "detail": str(row[7]) if row[7] else None,
            "ip_address": str(row[8]) if row[8] else None,
            "user_agent": str(row[9]) if row[9] else None,
            "created_at": row[10].isoformat() if hasattr(row[10], "isoformat") and row[10] else str(row[10] or ""),
        }
        for row in result
    ]


@router.get("/system-metrics")
async def get_system_metrics(admin_email: str = Depends(get_current_admin_user)):
    import boto3
    from datetime import timedelta
    try:
        client = boto3.client("cloudwatch", region_name="us-east-1")
        instance_id = "i-058e26140671b3254"
        end_time = datetime.now(timezone.utc)
        start_time = end_time - timedelta(minutes=5)
        cpu_metrics = client.get_metric_statistics(
            Namespace="AWS/EC2",
            MetricName="CPUUtilization",
            Dimensions=[{"Name": "InstanceId", "Value": instance_id}],
            StartTime=start_time,
            EndTime=end_time,
            Period=300,
            Statistics=["Average"],
        )
        cpu_val = cpu_metrics["Datapoints"][0]["Average"] if cpu_metrics.get("Datapoints") else 0.0
        return {
            "status": "success",
            "metrics": {
                "cpu_percent": round(cpu_val, 2),
                "network_in_bytes": 0.0,
                "network_out_bytes": 0.0,
                "instance_id": instance_id,
                "timestamp": end_time.isoformat(),
            },
        }
    except Exception as e:
        return {
            "status": "error",
            "message": str(e),
            "metrics": {
                "cpu_percent": 0.0,
                "network_in_bytes": 0.0,
                "network_out_bytes": 0.0,
                "instance_id": "i-058e26140671b3254",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        }


@router.get("/inho/enums_debug")
def get_enums_debug(
    admin_email: str = Depends(get_current_admin_user),
    db: Session = Depends(get_inho_db),
):
    try:
        res = db.execute(
            text("SELECT enumlabel FROM pg_enum JOIN pg_type ON pg_enum.enumtypid = pg_type.oid WHERE typname = 'userrole';")
        ).fetchall()
        return {"userrole": [r[0] for r in res]}
    except Exception as e:
        return {"error": str(e)}
