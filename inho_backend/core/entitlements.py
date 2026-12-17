"""
INHO – Plan Governance & Feature Entitlements Engine (Manual 49)
═══════════════════════════════════════════════════════════════════════════════
Centraliza a resolução e fiscalização (HTTP 402 Payment Required) de:
- Módulos por nó corporativo (`inho.businesses`):
  • `ai_rag_enabled` (+ teto `ai_rag_max_chunks`)
  • `cbm_predictive_enabled`
  • `cooperativa_module_enabled`
  • `turismo_module_enabled`
  • `pdv_terminal_enabled`
- Limites operacionais:
  • `max_operators`
  • `monthly_ai_quota` / `monthly_ai_used`
  • `subscription_status`
Preserva 100% de retrocompatibilidade Zero-Break para suítes legadas e permite
customização em tempo real pelo painel INHO NATIVE ADMIN (`entitlements_customized`).
"""
from __future__ import annotations

from typing import Any, Callable, Dict

from fastapi import Depends, HTTPException, status
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from core.deps import get_current_user
from db.session import get_db
from models.models import Business, BusinessCategory, User

FEATURE_LABELS_PT: Dict[str, str] = {
    "ai_rag_enabled": "Base de Conhecimento e Treinamento RAG Corporativo",
    "cbm_predictive_enabled": "Inteligência Preditiva CBM, RFM e Campanhas de Retenção",
    "cooperativa_module_enabled": "Módulo Cooperativismo (Quadro Social, Cotas-Partes e Sobras)",
    "turismo_module_enabled": "Módulo INHO Turismo, Milhas e Omnichannel",
    "pdv_terminal_enabled": "Integração PDV Avançado com Stripe Terminal (Smart POS)",
    "tech_services_module_enabled": "Módulo INHO Tech & Serviços B2B (Contratos MRR, Projetos, SLA e Teto MEI)",
    "infinitepay_module_enabled": "Checkout Híbrido InfinitePay BYOA (PIX Taxa Zero e Link Parcelado)",
}

FEATURE_RECOMMENDED_PLAN: Dict[str, str] = {
    "ai_rag_enabled": "INHO Pro + OrBrick-IA (R$ 590/mês)",
    "cbm_predictive_enabled": "INHO Pro + OrBrick-IA (R$ 590/mês)",
    "cooperativa_module_enabled": "Enterprise & Corporativo (R$ 990/mês)",
    "turismo_module_enabled": "Enterprise & Corporativo ou Vertical Turismo",
    "pdv_terminal_enabled": "INHO Essencial / Pro + OrBrick-IA",
    "tech_services_module_enabled": "Vertical INHO Tech & Serviços B2B / Enterprise",
    "infinitepay_module_enabled": "INHO Pro + OrBrick-IA / Enterprise (BYOA InfinitePay)",
}


def resolve_business_entitlements(biz: Business) -> Dict[str, Any]:
    """
    Calcula os entitlements efetivos do nó corporativo (`inho.businesses`).
    - Quando `entitlements_customized=True` ou `plan_tier == 'INHO_PILOTO_CUSTOM'`,
      obedece estritamente às flags individuais gravadas no nó pelo INHO NATIVE ADMIN.
    - Caso contrário, deriva os padrões canônicos da classe `plan_tier`, preservando
      compatibilidade com categorias nativas (`COOPERATIVA`, `TURISMO`).
    """
    tier = (getattr(biz, "plan_tier", None) or "INHO_ESSENCIAL").strip().upper()
    customized = bool(getattr(biz, "entitlements_customized", False))
    cat_raw = getattr(biz, "category", None)
    cat = (cat_raw.value if hasattr(cat_raw, "value") else str(cat_raw or "OUTROS")).strip().upper()
    sub_status = (getattr(biz, "subscription_status", None) or "active").strip().lower()

    vert = str(getattr(biz, "vertical_type", "SERVICOS_B2B") or "SERVICOS_B2B").strip().upper()
    tech_flag = bool(getattr(biz, "tech_services_module_enabled", False))

    if customized or tier == "INHO_PILOTO_CUSTOM":
        rag_max = int(getattr(biz, "ai_rag_max_chunks", 0) or 0)
        if bool(getattr(biz, "ai_rag_enabled", False)) and rag_max <= 0:
            rag_max = 999999 if tier in ("INHO_COOPERATIVA_OURO", "INHO_ENTERPRISE") else 50
        return {
            "plan_tier": tier,
            "subscription_status": sub_status,
            "entitlements_customized": True,
            "max_operators": int(getattr(biz, "max_operators", 3) or 3),
            "monthly_ai_quota": int(getattr(biz, "monthly_ai_quota", 0) or 0),
            "monthly_ai_used": int(getattr(biz, "monthly_ai_used", 0) or 0),
            "ai_tier_profile": str(getattr(biz, "ai_tier_profile", "PILOTO_CUSTOM") or "PILOTO_CUSTOM"),
            "ai_rag_enabled": bool(getattr(biz, "ai_rag_enabled", False)),
            "ai_rag_max_chunks": rag_max,
            "cbm_predictive_enabled": bool(getattr(biz, "cbm_predictive_enabled", False)),
            "cooperativa_module_enabled": bool(getattr(biz, "cooperativa_module_enabled", False)),
            "turismo_module_enabled": bool(getattr(biz, "turismo_module_enabled", False)),
            "pdv_terminal_enabled": bool(getattr(biz, "pdv_terminal_enabled", True)),
            "tech_services_module_enabled": tech_flag,
            "infinitepay_module_enabled": bool(getattr(biz, "infinitepay_module_enabled", False)),
        }

    if tier in ("INHO_COOPERATIVA_OURO", "INHO_ENTERPRISE"):
        return {
            "plan_tier": tier,
            "subscription_status": sub_status,
            "entitlements_customized": False,
            "max_operators": max(int(getattr(biz, "max_operators", 25) or 25), 10),
            "monthly_ai_quota": max(int(getattr(biz, "monthly_ai_quota", 5000) or 5000), 5000),
            "monthly_ai_used": int(getattr(biz, "monthly_ai_used", 0) or 0),
            "ai_tier_profile": "HUB_ENTERPRISE",
            "ai_rag_enabled": True,
            "ai_rag_max_chunks": 999999,
            "cbm_predictive_enabled": True,
            "cooperativa_module_enabled": True,
            "turismo_module_enabled": True,
            "pdv_terminal_enabled": True,
            "tech_services_module_enabled": tech_flag or vert == "TECH_SAAS_B2B",
            "infinitepay_module_enabled": bool(getattr(biz, "infinitepay_module_enabled", False)),
        }

    if tier == "INHO_PRO_IA":
        raw_rag_max = int(getattr(biz, "ai_rag_max_chunks", 0) or 0)
        return {
            "plan_tier": tier,
            "subscription_status": sub_status,
            "entitlements_customized": False,
            "max_operators": max(int(getattr(biz, "max_operators", 8) or 8), 8),
            "monthly_ai_quota": max(int(getattr(biz, "monthly_ai_quota", 2500) or 2500), 2000),
            "monthly_ai_used": int(getattr(biz, "monthly_ai_used", 0) or 0),
            "ai_tier_profile": "HUB_PRO",
            "ai_rag_enabled": True,
            "ai_rag_max_chunks": raw_rag_max if raw_rag_max > 0 else 25,
            "cbm_predictive_enabled": True,
            "cooperativa_module_enabled": bool(getattr(biz, "cooperativa_module_enabled", False)) or cat == "COOPERATIVA",
            "turismo_module_enabled": bool(getattr(biz, "turismo_module_enabled", False)) or cat == "TURISMO",
            "pdv_terminal_enabled": True,
            "tech_services_module_enabled": tech_flag or vert == "TECH_SAAS_B2B",
            "infinitepay_module_enabled": bool(getattr(biz, "infinitepay_module_enabled", False)),
        }

    # Default: INHO_ESSENCIAL
    is_legacy_coop = cat == BusinessCategory.COOPERATIVA.value
    is_legacy_turismo = cat == BusinessCategory.TURISMO.value
    rag_ok = bool(getattr(biz, "ai_rag_enabled", False)) or is_legacy_coop
    cbm_ok = bool(getattr(biz, "cbm_predictive_enabled", False)) or is_legacy_coop
    coop_ok = bool(getattr(biz, "cooperativa_module_enabled", False)) or is_legacy_coop
    tur_ok = bool(getattr(biz, "turismo_module_enabled", False)) or is_legacy_turismo
    return {
        "plan_tier": "INHO_ESSENCIAL",
        "subscription_status": sub_status,
        "entitlements_customized": False,
        "max_operators": int(getattr(biz, "max_operators", 3) or 3),
        "monthly_ai_quota": int(getattr(biz, "monthly_ai_quota", 500) or 500),
        "monthly_ai_used": int(getattr(biz, "monthly_ai_used", 0) or 0),
        "ai_tier_profile": "TUTORA_FREE",
        "ai_rag_enabled": rag_ok,
        "ai_rag_max_chunks": 25 if rag_ok else 0,
        "cbm_predictive_enabled": cbm_ok,
        "cooperativa_module_enabled": coop_ok,
        "turismo_module_enabled": tur_ok,
        "pdv_terminal_enabled": True,
        "tech_services_module_enabled": tech_flag or vert == "TECH_SAAS_B2B",
            "infinitepay_module_enabled": bool(getattr(biz, "infinitepay_module_enabled", False)),
    }


def ensure_plan_feature(biz: Business, feature_flag: str) -> Dict[str, Any]:
    """
    Valida se o nó corporativo (`biz`) possui permissão comercial ativa para `feature_flag`.
    Caso bloqueado ou com assinatura suspensa, interrompe com `HTTP 402 Payment Required`.
    """
    ent = resolve_business_entitlements(biz)
    if ent["subscription_status"] in ("suspended", "paused", "past_due", "canceled", "inactive"):
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"PLAN_UPGRADE_REQUIRED: A assinatura do nó '{biz.name}' encontra-se "
                f"com status '{ent['subscription_status']}'. Regularize o faturamento ou fale com o suporte Orbe Systems."
            ),
        )

    if not ent.get(feature_flag, False):
        label = FEATURE_LABELS_PT.get(feature_flag, feature_flag)
        recommended = FEATURE_RECOMMENDED_PLAN.get(feature_flag, "INHO Pro + OrBrick-IA")
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"PLAN_UPGRADE_REQUIRED: O recurso '{label}' não está habilitado no plano atual "
                f"({ent['plan_tier']}) da empresa '{biz.name}'. Faça upgrade para {recommended} "
                f"em https://orbesystems.com.br/assinar ou solicite liberação ao administrador."
            ),
        )
    return ent


def require_plan_feature(feature_flag: str) -> Callable[..., Any]:
    """
    Interceptor/Dependency FastAPI para bloqueio declarativo de rotas pagas (HTTP 402).
    Extrai o `business_id` da sessão autenticada e valida a flag no nó `inho.businesses`.
    """
    async def _dependency(
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> Business:
        from routers.billing import _get_user_business
        role_str = (current_user.role.value if hasattr(current_user.role, "value") else str(current_user.role or "")).strip().lower()
        biz = await _get_user_business(db, current_user)
        if role_str in ("super_admin", "superadmin"):
            return biz
        ensure_plan_feature(biz, feature_flag)
        return biz

    return _dependency


async def check_and_consume_ai_quota(
    db: AsyncSession,
    biz: Business,
    units: int = 1,
    enforce_strict: bool = True,
) -> Dict[str, Any]:
    """
    Contabiliza o consumo mensal de IA por `business_id` e aplica o teto contratado.
    """
    ent = resolve_business_entitlements(biz)
    quota = int(ent["monthly_ai_quota"] or 0)
    used = int(ent["monthly_ai_used"] or 0)

    if enforce_strict and quota > 0 and (used + units) > quota:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"QUOTA_EXCEEDED: A franquia mensal de Inteligência Artificial ({used}/{quota} interações) "
                f"do plano {ent['plan_tier']} foi atingida. Amplie seu pacote para continuar."
            ),
        )

    new_used = used + max(0, units)
    try:
        biz.monthly_ai_used = new_used
        await db.execute(
            update(Business)
            .where(Business.id == biz.id)
            .values(monthly_ai_used=new_used)
        )
    except Exception:
        pass
    ent["monthly_ai_used"] = new_used
    return ent
