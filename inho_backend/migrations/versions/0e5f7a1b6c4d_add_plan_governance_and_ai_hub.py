"""add_plan_governance_and_ai_hub (Manual 49: Governança de Planos, Nós de Clientes e Cache Semântico IA)

Revision ID: 0e5f7a1b6c4d
Revises: 0d4e6f0a5b3c
Create Date: 2026-12-03 16:35:00.000000
"""
from typing import Sequence, Union
from alembic import op


revision: str = "0e5f7a1b6c4d"
down_revision: Union[str, Sequence[str], None] = "0d4e6f0a5b3c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DDL_UPGRADE = [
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
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS monthly_ai_quota INTEGER NOT NULL DEFAULT 500",
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS monthly_ai_used INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS ai_tier_profile VARCHAR(30) NOT NULL DEFAULT 'TUTORA_FREE'",
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS subscription_status VARCHAR(20) NOT NULL DEFAULT 'active'",
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS entitlements_customized BOOLEAN NOT NULL DEFAULT FALSE",
    "CREATE TABLE IF NOT EXISTS inho.ai_semantic_cache (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, query_hash VARCHAR(64) NOT NULL, normalized_query TEXT NOT NULL, response_text TEXT NOT NULL, provider_used VARCHAR(60) NOT NULL, pii_scrubbed BOOLEAN NOT NULL DEFAULT TRUE, hit_count INTEGER NOT NULL DEFAULT 0, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), expires_at TIMESTAMPTZ NOT NULL, CONSTRAINT uq_ai_semantic_cache_biz_hash UNIQUE (business_id, query_hash))",
    "CREATE INDEX IF NOT EXISTS ix_ai_semantic_cache_biz_exp ON inho.ai_semantic_cache (business_id, expires_at)",
    "ALTER TABLE inho.ai_semantic_cache ENABLE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS tenant_isolation_ai_semantic_cache ON inho.ai_semantic_cache",
    "CREATE POLICY tenant_isolation_ai_semantic_cache ON inho.ai_semantic_cache FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id))",
]


def upgrade() -> None:
    for stmt in _DDL_UPGRADE:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS inho.ai_semantic_cache")
