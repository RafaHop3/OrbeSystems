"""orbrick_predict_fases0_1 (Manual 57: OrBrick Predict CPU-Only, 4 tabelas RLS v2 + view SQL de sinais 30/60/90d)

Revision ID: 03c2d5e6f7a8
Revises: 02b1c4d5e6f7
Create Date: 2026-12-17 19:00:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "03c2d5e6f7a8"
down_revision: Union[str, Sequence[str], None] = "02b1c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_PG_STMTS = [
    "ALTER TABLE inho.cbm_customer_profiles ADD COLUMN IF NOT EXISTS entity_type VARCHAR(30) NOT NULL DEFAULT 'CONTACT'",
    "ALTER TABLE inho.cbm_customer_profiles ADD COLUMN IF NOT EXISTS top_reasons_json TEXT DEFAULT '[]'",
    """
    CREATE TABLE IF NOT EXISTS inho.predict_events (
        id UUID PRIMARY KEY,
        business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE,
        entity_type VARCHAR(30) NOT NULL DEFAULT 'COOPERADO',
        entity_id VARCHAR(64) NOT NULL,
        event_kind VARCHAR(50) NOT NULL,
        reason_code VARCHAR(60) NOT NULL,
        weight NUMERIC(6, 2) NOT NULL DEFAULT 1.0,
        detail_json TEXT,
        occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_predict_events_biz_occurred ON inho.predict_events (business_id, occurred_at)",
    """
    CREATE TABLE IF NOT EXISTS inho.predict_tenant_config (
        id UUID PRIMARY KEY,
        business_id UUID NOT NULL UNIQUE REFERENCES inho.businesses(id) ON DELETE CASCADE,
        focus_area VARCHAR(40) NOT NULL DEFAULT 'RETENCAO_E_CAIXA',
        inactivity_warn_days INTEGER NOT NULL DEFAULT 45,
        high_risk_threshold INTEGER NOT NULL DEFAULT 55,
        critical_risk_threshold INTEGER NOT NULL DEFAULT 75,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_predict_tenant_config_business_id ON inho.predict_tenant_config (business_id)",
    """
    CREATE TABLE IF NOT EXISTS inho.predict_forecasts (
        id UUID PRIMARY KEY,
        business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE,
        horizon_days INTEGER NOT NULL,
        traffic_light VARCHAR(16) NOT NULL DEFAULT 'GREEN',
        expected_inflow_cents INTEGER NOT NULL DEFAULT 0,
        risk_adjusted_inflow_cents INTEGER NOT NULL DEFAULT 0,
        expected_outflow_cents INTEGER NOT NULL DEFAULT 0,
        net_projected_cents INTEGER NOT NULL DEFAULT 0,
        at_risk_entities_count INTEGER NOT NULL DEFAULT 0,
        top_reasons_json TEXT NOT NULL DEFAULT '[]',
        computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_predict_forecasts_biz_horizon UNIQUE (business_id, horizon_days)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_predict_forecasts_business_id ON inho.predict_forecasts (business_id)",
    """
    CREATE TABLE IF NOT EXISTS inho.predict_runs (
        id UUID PRIMARY KEY,
        business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE,
        status VARCHAR(20) NOT NULL DEFAULT 'COMPLETED',
        entities_scored INTEGER NOT NULL DEFAULT 0,
        events_recorded INTEGER NOT NULL DEFAULT 0,
        duration_ms INTEGER NOT NULL DEFAULT 0,
        summary_json TEXT,
        started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        finished_at TIMESTAMPTZ
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_predict_runs_business_id ON inho.predict_runs (business_id)",
    # RLS v2 nas 4 tabelas do OrBrick Predict
    """
    DO $$
    DECLARE t TEXT;
    BEGIN
        FOREACH t IN ARRAY ARRAY['predict_events', 'predict_tenant_config', 'predict_forecasts', 'predict_runs']
        LOOP
            EXECUTE format('ALTER TABLE inho.%I ENABLE ROW LEVEL SECURITY;', t);
            EXECUTE format('REVOKE ALL ON TABLE inho.%I FROM anon;', t);
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE inho.%I TO authenticated;', t);
                IF NOT EXISTS (
                    SELECT 1 FROM pg_policies WHERE schemaname = 'inho' AND tablename = t AND policyname = 'predict_restrictive_rls'
                ) THEN
                    EXECUTE format(
                        'CREATE POLICY predict_restrictive_rls ON inho.%I AS RESTRICTIVE FOR ALL TO authenticated USING (business_id = NULLIF(current_setting(''app.current_business_id'', true), '''')::uuid) WITH CHECK (business_id = NULLIF(current_setting(''app.current_business_id'', true), '''')::uuid);',
                        t
                    );
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM pg_policies WHERE schemaname = 'inho' AND tablename = t AND policyname = 'predict_permissive_rls'
                ) THEN
                    EXECUTE format(
                        'CREATE POLICY predict_permissive_rls ON inho.%I AS PERMISSIVE FOR ALL TO authenticated USING (business_id = NULLIF(current_setting(''app.current_business_id'', true), '''')::uuid) WITH CHECK (business_id = NULLIF(current_setting(''app.current_business_id'', true), '''')::uuid);',
                        t
                    );
                END IF;
            END IF;
        END LOOP;
    END $$;
    """,
    # View determinística de sinais de fluxo de caixa e atrasos 30/60/90d
    """
    CREATE OR REPLACE VIEW inho.vw_predict_cashflow_signals AS
    SELECT
        bi.business_id,
        COUNT(*) FILTER (WHERE bi.status = 'OVERDUE' OR (bi.status = 'PENDING' AND bi.due_date < NOW())) AS overdue_invoices_count,
        COALESCE(SUM(ROUND(bi.amount * 100)) FILTER (WHERE bi.status = 'PENDING' AND bi.due_date <= NOW() + INTERVAL '30 days'), 0)::bigint AS inflow_30d_cents,
        COALESCE(SUM(ROUND(bi.amount * 100)) FILTER (WHERE bi.status = 'PENDING' AND bi.due_date <= NOW() + INTERVAL '60 days'), 0)::bigint AS inflow_60d_cents,
        COALESCE(SUM(ROUND(bi.amount * 100)) FILTER (WHERE bi.status = 'PENDING' AND bi.due_date <= NOW() + INTERVAL '90 days'), 0)::bigint AS inflow_90d_cents
    FROM inho.billing_invoices bi
    GROUP BY bi.business_id;
    """,
]


def upgrade() -> None:
    bind = op.get_bind()
    if str(bind.dialect.name).lower() == "sqlite":
        op.execute("ALTER TABLE cbm_customer_profiles ADD COLUMN entity_type VARCHAR(30) NOT NULL DEFAULT 'CONTACT'")
        op.execute("ALTER TABLE cbm_customer_profiles ADD COLUMN top_reasons_json TEXT DEFAULT '[]'")
        op.execute(
            "CREATE TABLE IF NOT EXISTS predict_events ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36) NOT NULL, entity_type VARCHAR(30) NOT NULL, "
            "entity_id VARCHAR(64) NOT NULL, event_kind VARCHAR(50) NOT NULL, reason_code VARCHAR(60) NOT NULL, "
            "weight NUMERIC(6,2) NOT NULL DEFAULT 1.0, detail_json TEXT, occurred_at TIMESTAMP NOT NULL)"
        )
        op.execute(
            "CREATE TABLE IF NOT EXISTS predict_tenant_config ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36) NOT NULL UNIQUE, focus_area VARCHAR(40) NOT NULL, "
            "inactivity_warn_days INTEGER NOT NULL DEFAULT 45, high_risk_threshold INTEGER NOT NULL DEFAULT 55, "
            "critical_risk_threshold INTEGER NOT NULL DEFAULT 75, updated_at TIMESTAMP NOT NULL)"
        )
        op.execute(
            "CREATE TABLE IF NOT EXISTS predict_forecasts ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36) NOT NULL, horizon_days INTEGER NOT NULL, "
            "traffic_light VARCHAR(16) NOT NULL, expected_inflow_cents INTEGER NOT NULL DEFAULT 0, "
            "risk_adjusted_inflow_cents INTEGER NOT NULL DEFAULT 0, expected_outflow_cents INTEGER NOT NULL DEFAULT 0, "
            "net_projected_cents INTEGER NOT NULL DEFAULT 0, at_risk_entities_count INTEGER NOT NULL DEFAULT 0, "
            "top_reasons_json TEXT NOT NULL DEFAULT '[]', computed_at TIMESTAMP NOT NULL, "
            "UNIQUE (business_id, horizon_days))"
        )
        op.execute(
            "CREATE TABLE IF NOT EXISTS predict_runs ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36) NOT NULL, status VARCHAR(20) NOT NULL, "
            "entities_scored INTEGER NOT NULL DEFAULT 0, events_recorded INTEGER NOT NULL DEFAULT 0, "
            "duration_ms INTEGER NOT NULL DEFAULT 0, summary_json TEXT, started_at TIMESTAMP NOT NULL, finished_at TIMESTAMP)"
        )
        return
    for stmt in _PG_STMTS:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    is_sqlite = str(bind.dialect.name).lower() == "sqlite"
    prefix = "" if is_sqlite else "inho."
    if not is_sqlite:
        bind.exec_driver_sql("DROP VIEW IF EXISTS inho.vw_predict_cashflow_signals")
    for tbl in ("predict_runs", "predict_forecasts", "predict_tenant_config", "predict_events"):
        op.execute(f"DROP TABLE IF EXISTS {prefix}{tbl}")
