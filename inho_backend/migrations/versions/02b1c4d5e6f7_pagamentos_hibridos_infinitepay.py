"""pagamentos_hibridos_infinitepay (Manual 53 v2 / 55: BYOA Asaas + InfinitePay, RLS v2 NULLIF & SECURITY DEFINER lookup)

Revision ID: 02b1c4d5e6f7
Revises: 01a9c3d4e5f6
Create Date: 2026-12-17 18:44:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "02b1c4d5e6f7"
down_revision: Union[str, Sequence[str], None] = "01a9c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_PG_UPGRADE_STATEMENTS = [
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS infinitepay_module_enabled BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE inho.billing_invoices ADD COLUMN IF NOT EXISTS gateway_provider VARCHAR(30)",
    "ALTER TABLE inho.billing_invoices ADD COLUMN IF NOT EXISTS transaction_nsu VARCHAR(120)",
    "CREATE INDEX IF NOT EXISTS ix_billing_invoices_transaction_nsu ON inho.billing_invoices (transaction_nsu)",
    """
    CREATE TABLE IF NOT EXISTS inho.tenant_payment_providers (
        id UUID PRIMARY KEY,
        business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE,
        provider VARCHAR(30) NOT NULL,
        handle VARCHAR(120),
        api_key_encrypted TEXT,
        webhook_secret_encrypted TEXT,
        environment VARCHAR(20) NOT NULL DEFAULT 'production',
        is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
        is_default_pix BOOLEAN NOT NULL DEFAULT FALSE,
        is_default_card BOOLEAN NOT NULL DEFAULT FALSE,
        account_status VARCHAR(60),
        metadata_json TEXT,
        last_verified_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_tenant_payment_providers_biz_provider UNIQUE (business_id, provider)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_tenant_payment_providers_business_id ON inho.tenant_payment_providers (business_id)",
    # RLS v2: AS PERMISSIVE + AS RESTRICTIVE usando NULLIF(current_setting('app.current_business_id', true), '')::uuid
    """
    DO $$
    BEGIN
        ALTER TABLE inho.tenant_payment_providers ENABLE ROW LEVEL SECURITY;
        REVOKE ALL ON TABLE inho.tenant_payment_providers FROM anon;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            REVOKE ALL ON TABLE inho.tenant_payment_providers FROM authenticated;
            IF NOT EXISTS (
                SELECT 1 FROM pg_policies
                WHERE schemaname = 'inho' AND tablename = 'tenant_payment_providers'
                  AND policyname = 'tpp_restrictive_business_isolation'
            ) THEN
                CREATE POLICY tpp_restrictive_business_isolation
                    ON inho.tenant_payment_providers
                    AS RESTRICTIVE FOR ALL TO authenticated
                    USING (business_id = NULLIF(current_setting('app.current_business_id', true), '')::uuid)
                    WITH CHECK (business_id = NULLIF(current_setting('app.current_business_id', true), '')::uuid);
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_policies
                WHERE schemaname = 'inho' AND tablename = 'tenant_payment_providers'
                  AND policyname = 'tpp_permissive_business_isolation'
            ) THEN
                CREATE POLICY tpp_permissive_business_isolation
                    ON inho.tenant_payment_providers
                    AS PERMISSIVE FOR ALL TO authenticated
                    USING (business_id = NULLIF(current_setting('app.current_business_id', true), '')::uuid)
                    WITH CHECK (business_id = NULLIF(current_setting('app.current_business_id', true), '')::uuid);
            END IF;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            IF NOT EXISTS (
                SELECT 1 FROM pg_policies
                WHERE schemaname = 'inho' AND tablename = 'tenant_payment_providers'
                  AND policyname = 'deny_postgrest_sensitive_access'
            ) THEN
                CREATE POLICY deny_postgrest_sensitive_access
                    ON inho.tenant_payment_providers
                    AS RESTRICTIVE FOR ALL TO anon
                    USING (false) WITH CHECK (false);
            END IF;
        END IF;
    END $$;
    """,
    # Lookup SECURITY DEFINER: resolve handle InfinitePay por order_nsu (invoice_id) sem expor api_key_encrypted
    """
    CREATE OR REPLACE FUNCTION inho.lookup_infinitepay_order_context(p_order_nsu UUID)
    RETURNS TABLE(invoice_id UUID, business_id UUID, amount NUMERIC, handle VARCHAR, is_enabled BOOLEAN)
    LANGUAGE sql
    SECURITY DEFINER
    SET search_path = inho, pg_temp
    AS $$
        SELECT bi.id, bi.business_id, bi.amount, tpp.handle, COALESCE(tpp.is_enabled, FALSE)
        FROM inho.billing_invoices bi
        LEFT JOIN inho.tenant_payment_providers tpp
               ON tpp.business_id = bi.business_id AND tpp.provider = 'INFINITEPAY'
        WHERE bi.id = p_order_nsu
        LIMIT 1;
    $$;
    """,
    "REVOKE ALL ON FUNCTION inho.lookup_infinitepay_order_context(UUID) FROM PUBLIC",
]


def upgrade() -> None:
    bind = op.get_bind()
    if str(bind.dialect.name).lower() == "sqlite":
        op.execute("ALTER TABLE businesses ADD COLUMN infinitepay_module_enabled BOOLEAN NOT NULL DEFAULT 0")
        op.execute("ALTER TABLE billing_invoices ADD COLUMN gateway_provider VARCHAR(30)")
        op.execute("ALTER TABLE billing_invoices ADD COLUMN transaction_nsu VARCHAR(120)")
        op.execute(
            "CREATE TABLE IF NOT EXISTS tenant_payment_providers ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36) NOT NULL, provider VARCHAR(30) NOT NULL, "
            "handle VARCHAR(120), api_key_encrypted TEXT, webhook_secret_encrypted TEXT, "
            "environment VARCHAR(20) NOT NULL DEFAULT 'production', is_enabled BOOLEAN NOT NULL DEFAULT 1, "
            "is_default_pix BOOLEAN NOT NULL DEFAULT 0, is_default_card BOOLEAN NOT NULL DEFAULT 0, "
            "account_status VARCHAR(60), metadata_json TEXT, last_verified_at TIMESTAMP, "
            "created_at TIMESTAMP NOT NULL, updated_at TIMESTAMP NOT NULL, "
            "UNIQUE (business_id, provider))"
        )
        return
    for stmt in _PG_UPGRADE_STATEMENTS:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    is_sqlite = str(bind.dialect.name).lower() == "sqlite"
    if not is_sqlite:
        bind.exec_driver_sql("DROP FUNCTION IF EXISTS inho.lookup_infinitepay_order_context(UUID)")
        op.execute("DROP TABLE IF EXISTS inho.tenant_payment_providers")
    else:
        op.execute("DROP TABLE IF EXISTS tenant_payment_providers")
