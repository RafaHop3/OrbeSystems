"""onda2_asaas_nfse_ofx_vault (Onda 2: Cofre MultiFernet, NFS-e Nacional, Asaas Webhook Events, OFX & Idempotência)

Revision ID: 01a9c3d4e5f6
Revises: 10a1b2c3d4e5
Create Date: 2026-12-11 07:05:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "01a9c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "10a1b2c3d4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_PG_UPGRADE_STATEMENTS = [
    # 1. Novas colunas Onda 2 em inho.businesses & inho.billing_invoices
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS ibge_municipality_code VARCHAR(10)",
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS nfse_dps_serie VARCHAR(10) NOT NULL DEFAULT '900'",
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS nfse_next_dps_number INTEGER NOT NULL DEFAULT 1",
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS nfse_service_code VARCHAR(20) NOT NULL DEFAULT '010501'",
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS nfse_auto_issue BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS default_bank_code VARCHAR(20)",
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS fiscal_onboarding_completed BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE inho.billing_invoices ADD COLUMN IF NOT EXISTS external_payment_id VARCHAR(120)",
    "ALTER TABLE inho.billing_invoices ADD COLUMN IF NOT EXISTS external_invoice_url TEXT",

    # 2. Cofre MultiFernet por cliente (.pfx + senha + credenciais Asaas)
    """
    CREATE TABLE IF NOT EXISTS inho.fiscal_vault (
        id UUID PRIMARY KEY,
        business_id UUID NOT NULL UNIQUE REFERENCES inho.businesses(id) ON DELETE CASCADE,
        pfx_encrypted TEXT,
        pfx_password_encrypted TEXT,
        cert_subject VARCHAR(255),
        cert_serial VARCHAR(120),
        cert_expires_at TIMESTAMPTZ,
        asaas_api_key_encrypted TEXT,
        asaas_webhook_secret_encrypted TEXT,
        nfse_environment VARCHAR(20) NOT NULL DEFAULT 'producao',
        tax_regime VARCHAR(40) NOT NULL DEFAULT 'simples_nacional',
        op_simp_nac INTEGER,
        c_tributacao_municipio VARCHAR(30),
        aliquota_simples NUMERIC(6, 4),
        address_json TEXT,
        is_active BOOLEAN NOT NULL DEFAULT TRUE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_fiscal_vault_business_id ON inho.fiscal_vault (business_id)",

    # 3. Registro idempotente de emissões NFS-e Nacional (DPS único por business_id + billing_invoice_id UNIQUE)
    """
    CREATE TABLE IF NOT EXISTS inho.nfse_emissions (
        id UUID PRIMARY KEY,
        business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE,
        billing_invoice_id UUID NOT NULL UNIQUE REFERENCES inho.billing_invoices(id) ON DELETE CASCADE,
        dps_serie VARCHAR(10) NOT NULL DEFAULT '900',
        dps_number INTEGER NOT NULL,
        dps_id VARCHAR(100),
        nfse_number VARCHAR(60),
        chave_acesso VARCHAR(80),
        ambiente VARCHAR(20) NOT NULL DEFAULT 'producao',
        status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
        xml_nfse TEXT,
        danfse_pdf_b64 TEXT,
        orbrick_dispatched BOOLEAN NOT NULL DEFAULT FALSE,
        error_code VARCHAR(50),
        error_message TEXT,
        issued_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_nfse_emissions_biz_dps UNIQUE (business_id, dps_serie, dps_number)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_nfse_emissions_business_id ON inho.nfse_emissions (business_id)",
    "CREATE INDEX IF NOT EXISTS ix_nfse_emissions_chave_acesso ON inho.nfse_emissions (chave_acesso)",

    # 4. Extratos bancários OFX/CSV com UniqueConstraint(business_id, fitid_hash)
    """
    CREATE TABLE IF NOT EXISTS inho.bank_statements_ofx (
        id UUID PRIMARY KEY,
        business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE,
        bank_code VARCHAR(30) NOT NULL DEFAULT 'GENERIC',
        account_ref VARCHAR(80),
        source_format VARCHAR(10) NOT NULL DEFAULT 'OFX',
        fitid VARCHAR(160) NOT NULL,
        fitid_hash VARCHAR(64) NOT NULL,
        posted_at TIMESTAMPTZ NOT NULL,
        amount NUMERIC(20, 8) NOT NULL,
        tx_type VARCHAR(20) NOT NULL DEFAULT 'CREDIT',
        memo TEXT,
        matched_invoice_id UUID REFERENCES inho.billing_invoices(id) ON DELETE SET NULL,
        reconciled BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_bank_statements_ofx_biz_fitid UNIQUE (business_id, fitid_hash)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_bank_statements_ofx_business_id ON inho.bank_statements_ofx (business_id)",
    "CREATE INDEX IF NOT EXISTS ix_bank_statements_ofx_matched_invoice ON inho.bank_statements_ofx (matched_invoice_id)",

    # 5. Eventos de Webhook idempotentes (provider_event_id UNIQUE)
    """
    CREATE TABLE IF NOT EXISTS inho.webhook_events (
        id UUID PRIMARY KEY,
        business_id UUID REFERENCES inho.businesses(id) ON DELETE SET NULL,
        provider VARCHAR(50) NOT NULL DEFAULT 'ASAAS',
        provider_event_id VARCHAR(255) NOT NULL UNIQUE,
        event_type VARCHAR(100) NOT NULL,
        external_payment_id VARCHAR(120),
        billing_invoice_id UUID REFERENCES inho.billing_invoices(id) ON DELETE SET NULL,
        payload_json TEXT NOT NULL,
        status VARCHAR(30) NOT NULL DEFAULT 'RECEIVED',
        error_message TEXT,
        processed_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_webhook_events_business_id ON inho.webhook_events (business_id)",
    "CREATE INDEX IF NOT EXISTS ix_webhook_events_external_payment_id ON inho.webhook_events (external_payment_id)",

    # 6. Fallback Postgres para optional_idempotency() e deduplicação OrBrick
    """
    CREATE TABLE IF NOT EXISTS inho.http_idempotency_keys (
        id UUID PRIMARY KEY,
        business_id UUID REFERENCES inho.businesses(id) ON DELETE CASCADE,
        scope_key VARCHAR(255) NOT NULL UNIQUE,
        idempotency_key VARCHAR(160) NOT NULL,
        method VARCHAR(16) NOT NULL DEFAULT 'POST',
        path VARCHAR(255) NOT NULL DEFAULT '',
        request_hash VARCHAR(64) NOT NULL DEFAULT '',
        status_code INTEGER NOT NULL DEFAULT 200,
        response_json TEXT,
        expires_at TIMESTAMPTZ NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_http_idempotency_keys_expires_at ON inho.http_idempotency_keys (expires_at)",
    "CREATE INDEX IF NOT EXISTS ix_http_idempotency_keys_business_id ON inho.http_idempotency_keys (business_id)",

    # 7. Hardening RLS AS RESTRICTIVE (Cofres 100% bloqueados p/ PostgREST; operacionais isoladas por tenant)
    """
    DO $$
    DECLARE
        t text;
    BEGIN
        FOREACH t IN ARRAY ARRAY['fiscal_vault', 'webhook_events', 'http_idempotency_keys']
        LOOP
            EXECUTE format('ALTER TABLE inho.%I ENABLE ROW LEVEL SECURITY;', t);
            EXECUTE format('REVOKE ALL ON TABLE inho.%I FROM anon, authenticated;', t);
            IF NOT EXISTS (
                SELECT 1 FROM pg_policies
                WHERE schemaname = 'inho' AND tablename = t AND policyname = 'deny_postgrest_sensitive_access'
            ) THEN
                EXECUTE format(
                    'CREATE POLICY deny_postgrest_sensitive_access ON inho.%I AS RESTRICTIVE FOR ALL TO anon, authenticated USING (false) WITH CHECK (false);',
                    t
                );
            END IF;
        END LOOP;

        FOREACH t IN ARRAY ARRAY['nfse_emissions', 'bank_statements_ofx']
        LOOP
            EXECUTE format('ALTER TABLE inho.%I ENABLE ROW LEVEL SECURITY;', t);
            EXECUTE format('REVOKE ALL ON TABLE inho.%I FROM anon;', t);
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE inho.%I TO authenticated;', t);
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = 'inho' AND p.proname = 'can_access_business'
            ) THEN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_policies
                    WHERE schemaname = 'inho' AND tablename = t AND policyname = 'tenant_restrictive_isolation'
                ) THEN
                    EXECUTE format(
                        'CREATE POLICY tenant_restrictive_isolation ON inho.%I AS RESTRICTIVE FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id));',
                        t
                    );
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM pg_policies
                    WHERE schemaname = 'inho' AND tablename = t AND policyname = 'tenant_isolation_policy'
                ) THEN
                    EXECUTE format(
                        'CREATE POLICY tenant_isolation_policy ON inho.%I FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id));',
                        t
                    );
                END IF;
            END IF;
        END LOOP;
    END $$;
    """,
]


def upgrade() -> None:
    bind = op.get_bind()
    is_sqlite = str(bind.dialect.name).lower() == "sqlite"
    if is_sqlite:
        op.execute(
            "CREATE TABLE IF NOT EXISTS fiscal_vault ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36) NOT NULL UNIQUE, "
            "pfx_encrypted TEXT, pfx_password_encrypted TEXT, cert_subject VARCHAR(255), "
            "cert_serial VARCHAR(120), cert_expires_at TIMESTAMP, asaas_api_key_encrypted TEXT, "
            "asaas_webhook_secret_encrypted TEXT, nfse_environment VARCHAR(20) NOT NULL DEFAULT 'producao', "
            "tax_regime VARCHAR(40) NOT NULL DEFAULT 'simples_nacional', op_simp_nac INTEGER, "
            "c_tributacao_municipio VARCHAR(30), aliquota_simples NUMERIC(6, 4), address_json TEXT, "
            "is_active BOOLEAN NOT NULL DEFAULT 1, created_at TIMESTAMP NOT NULL, updated_at TIMESTAMP NOT NULL)"
        )
        op.execute(
            "CREATE TABLE IF NOT EXISTS nfse_emissions ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36) NOT NULL, "
            "billing_invoice_id VARCHAR(36) NOT NULL UNIQUE, dps_serie VARCHAR(10) NOT NULL, "
            "dps_number INTEGER NOT NULL, dps_id VARCHAR(100), nfse_number VARCHAR(60), "
            "chave_acesso VARCHAR(80), ambiente VARCHAR(20) NOT NULL, status VARCHAR(20) NOT NULL, "
            "xml_nfse TEXT, danfse_pdf_b64 TEXT, orbrick_dispatched BOOLEAN NOT NULL DEFAULT 0, "
            "error_code VARCHAR(50), error_message TEXT, issued_at TIMESTAMP, "
            "created_at TIMESTAMP NOT NULL, updated_at TIMESTAMP NOT NULL, "
            "UNIQUE (business_id, dps_serie, dps_number))"
        )
        op.execute(
            "CREATE TABLE IF NOT EXISTS bank_statements_ofx ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36) NOT NULL, "
            "bank_code VARCHAR(30) NOT NULL, account_ref VARCHAR(80), source_format VARCHAR(10) NOT NULL, "
            "fitid VARCHAR(160) NOT NULL, fitid_hash VARCHAR(64) NOT NULL, posted_at TIMESTAMP NOT NULL, "
            "amount NUMERIC(20, 8) NOT NULL, tx_type VARCHAR(20) NOT NULL, memo TEXT, "
            "matched_invoice_id VARCHAR(36), reconciled BOOLEAN NOT NULL DEFAULT 0, "
            "created_at TIMESTAMP NOT NULL, UNIQUE (business_id, fitid_hash))"
        )
        op.execute(
            "CREATE TABLE IF NOT EXISTS webhook_events ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36), provider VARCHAR(50) NOT NULL, "
            "provider_event_id VARCHAR(255) NOT NULL UNIQUE, event_type VARCHAR(100) NOT NULL, "
            "external_payment_id VARCHAR(120), billing_invoice_id VARCHAR(36), payload_json TEXT NOT NULL, "
            "status VARCHAR(30) NOT NULL, error_message TEXT, processed_at TIMESTAMP, created_at TIMESTAMP NOT NULL)"
        )
        op.execute(
            "CREATE TABLE IF NOT EXISTS http_idempotency_keys ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36), scope_key VARCHAR(255) NOT NULL UNIQUE, "
            "idempotency_key VARCHAR(160) NOT NULL, method VARCHAR(16) NOT NULL, path VARCHAR(255) NOT NULL, "
            "request_hash VARCHAR(64) NOT NULL, status_code INTEGER NOT NULL, response_json TEXT, "
            "expires_at TIMESTAMP NOT NULL, created_at TIMESTAMP NOT NULL)"
        )
        return

    for stmt in _PG_UPGRADE_STATEMENTS:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    is_sqlite = str(bind.dialect.name).lower() == "sqlite"
    prefix = "" if is_sqlite else "inho."
    for tbl in ("http_idempotency_keys", "webhook_events", "bank_statements_ofx", "nfse_emissions", "fiscal_vault"):
        op.execute(f"DROP TABLE IF EXISTS {prefix}{tbl}")
