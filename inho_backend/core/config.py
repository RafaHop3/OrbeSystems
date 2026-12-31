"""
INHO – Core Configuration
Carrega variáveis de ambiente com Pydantic-Settings.
"""
from pydantic_settings import BaseSettings
from pydantic import AnyUrl, field_validator
from functools import lru_cache
import os


class Settings(BaseSettings):
    # ── App ─────────────────────────────────────────────────────
    APP_NAME: str = "INHO – Gestão Financeira e Impacto Social"
    APP_VERSION: str = "1.0.0"
    APP_ENV: str = "development"           # development | production | test
    DEBUG: bool = False

    # ── Security ────────────────────────────────────────────────
    SECRET_KEY: str = "CHANGE_ME_IN_PRODUCTION_USE_OPENSSL_RAND"
    FERNET_KEYS: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    ENFORCE_MANDATORY_MFA: bool = False
    ENFORCE_ADMIN_MFA: bool = False
    INHO_SYSTEM_SECRET: str = ""
    WHATSAPP_WEBHOOK_SECRET: str = ""
    ORBE_DEFAULT_WHATSAPP: str = ""
    RUN_LEGACY_STARTUP_DDL: bool = False

    # ── Database (PostgreSQL) ────────────────────────────────────
    DATABASE_URL: str = "postgresql+asyncpg://inho_user:REDACTED_PASSWORD@localhost:5432/inho_db"
    SCHEMA: str = "inho"

    # ── CORS ────────────────────────────────────────────────────
    ALLOWED_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://localhost:3001",
        "https://inho.orbesystems.com.br",
        "https://www.orbesystems.com.br",
        "https://orbesystems.com.br",
    ]

    # ── Rate Limiting ────────────────────────────────────────────
    RATE_LIMIT_PER_MINUTE: int = 60
    RATE_LIMIT_AUTH_PER_MINUTE: int = 10   # stricter for auth routes

    # ── Admin Superuser Bypass ──────────────────────────────────
    ADMIN_USERNAME: str = ""
    ADMIN_PASSWORD_HASH: str = ""

    # ── Stripe & Novos Planos (05/11/2026) ──────────────────────
    STRIPE_SECRET_KEY: str = ""
    STRIPE_WEBHOOK_SECRET: str = ""
    STRIPE_PRICE_ID_ESSENCIAL: str = ""
    STRIPE_PRICE_ID_PRO_IA: str = ""
    STRIPE_PRICE_ID_COOPERATIVA_OURO: str = ""

    # ── Onda 2: Asaas PIX/Boleto, NFS-e Nacional & Idempotência ─
    ASAAS_API_KEY: str = ""
    ASAAS_WEBHOOK_TOKEN: str = ""
    ASAAS_BASE_URL: str = "https://api.asaas.com/v3"
    NFSE_AMBIENTE: str = "producao"
    REDIS_URL: str = ""

    @field_validator("ASAAS_API_KEY", "ASAAS_WEBHOOK_TOKEN", mode="before")
    @classmethod
    def _clean_asaas_secret(cls, v: object) -> str:
        if v is None:
            return ""
        s = str(v).strip()
        if len(s) >= 2 and ((s[0] == "'" and s[-1] == "'") or (s[0] == '"' and s[-1] == '"')):
            s = s[1:-1].strip()
        if "$$aact" in s or "$$aach" in s:
            s = s.replace("$$", "$")
        return s

    # ── Keep-Alive (Render) ──────────────────────────────────────
    SELF_URL: str = "http://localhost:8000/health"
    KEEP_ALIVE_ENABLED: bool = False       # enable only in production

    # ── SMTP Transacional (orbesystems.com.br — sem credenciais hardcoded) ─
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "faturamento@orbesystems.com.br"
    SMTP_FROM_NAME: str = "Orbe Systems"
    SMTP_USE_TLS: bool = True
    SMTP_USE_SSL: bool = False
    SMTP_TIMEOUT: float = 10.0

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = True
        extra = "ignore"

    def validate_production_security(self) -> None:
        """Fail-closed boot guard: impede inicialização insegura em produção."""
        is_prod = str(self.APP_ENV or "").strip().lower() == "production"
        is_sqlite = str(os.environ.get("DATABASE_URL", self.DATABASE_URL or "")).startswith("sqlite")
        if not is_prod or is_sqlite:
            return
        if self.DEBUG:
            raise RuntimeError("FATAL [Security Guard]: DEBUG=True é estritamente proibido em produção.")
        raw_secret = (self.SECRET_KEY or "").strip()
        if not raw_secret or raw_secret.startswith("CHANGE_ME") or len(raw_secret) < 32:
            raise RuntimeError(
                "FATAL [Security Guard]: SECRET_KEY ausente, padrão ou fraca (< 32 caracteres) em produção."
            )
        raw_fernet = (os.environ.get("FERNET_KEYS") or self.FERNET_KEYS or "").strip()
        if not raw_fernet:
            raise RuntimeError(
                "FATAL [Security Guard]: FERNET_KEYS dedicada é obrigatória em produção (desacoplada de SECRET_KEY)."
            )


@lru_cache()
def get_settings() -> Settings:
    cfg = Settings()
    cfg.validate_production_security()
    return cfg


settings = get_settings()


# ── Catálogo de Planos e Franquias (Novos Planos 05/11/2026) ───────────
PLAN_CATALOG = {
    "INHO_ESSENCIAL": {
        "tier": "INHO_ESSENCIAL",
        "name": "INHO Essencial (PME & Serviços)",
        "badge": "PME & SERVIÇOS",
        "monthly_price_cents": 29000,
        "annual_price_cents": 290000,
        "max_operators": 3,
        "ai_rag_enabled": False,
        "cbm_predictive_enabled": False,
        "cooperativa_module_enabled": False,
        "monthly_ai_quota": 500,
        "description": "Licenciamento 100% SaaS: Até 3 operadores, Core ERP (PDV Balcão, DRE), Boletos/PIX e NFS-e (modo simulado/beta — integração bancária/municipal sob demanda), integração software Stripe Terminal (hardware não incluso) e Régua WhatsApp D-3/D0/D+3 (beta).",
    },
    "INHO_PRO_IA": {
        "tier": "INHO_PRO_IA",
        "name": "INHO Pro + OrBrick-IA (CBM & RAG)",
        "badge": "MAIS POPULAR",
        "monthly_price_cents": 59000,
        "annual_price_cents": 590000,
        "max_operators": 8,
        "ai_rag_enabled": True,
        "cbm_predictive_enabled": True,
        "cooperativa_module_enabled": False,
        "monthly_ai_quota": 2500,
        "description": "Licenciamento 100% SaaS: Até 8 ops (RBAC), PDV Avançado c/ compatibilidade Stripe Terminal (software), Orbe Assistant AI (Alt+A), Alçada Dual-Control, OrBrick-IA + Base de Conhecimento (25 docs), 2.500 inferências IA/mês e Análise CBM RFM (beta).",
    },
    "INHO_COOPERATIVA_OURO": {
        "tier": "INHO_COOPERATIVA_OURO",
        "name": "INHO Enterprise & Corporativo (Padrão Ouro)",
        "badge": "PADRÃO EXECUTIVO OURO",
        "monthly_price_cents": 99000,
        "annual_price_cents": 990000,
        "max_operators": 25,
        "ai_rag_enabled": True,
        "ai_rag_max_chunks": 999999,
        "cbm_predictive_enabled": True,
        "cooperativa_module_enabled": True,
        "turismo_module_enabled": True,
        "pdv_terminal_enabled": True,
        "ai_tier_profile": "HUB_ENTERPRISE",
        "monthly_ai_quota": 5000,
        "description": "Licenciamento 100% SaaS: 10 a 25 operadores, Governança Multi-Empresas, Quadro Societário, Dual-Control, Retenções Fiscais, Hub Open Finance (modo simulado/beta — integração via conectores parceiros sob demanda), Base de Conhecimento Corporativa e 5.000 inferências IA/mês.",
    },
    "INHO_PILOTO_CUSTOM": {
        "tier": "INHO_PILOTO_CUSTOM",
        "name": "INHO Piloto / Contrato Customizado",
        "badge": "PILOTO CUSTOM",
        "monthly_price_cents": 20000,
        "annual_price_cents": 240000,
        "max_operators": 5,
        "ai_rag_enabled": True,
        "ai_rag_max_chunks": 50,
        "cbm_predictive_enabled": False,
        "cooperativa_module_enabled": True,
        "turismo_module_enabled": False,
        "pdv_terminal_enabled": False,
        "ai_tier_profile": "PILOTO_CUSTOM",
        "monthly_ai_quota": 1000,
        "description": "Contrato customizado gerenciado via INHO Native Admin com ativação granular de módulos por nó corporativo e auditoria integral.",
    },
}
