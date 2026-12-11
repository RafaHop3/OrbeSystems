"""add_tech_services_vertical (Manual 53: Vertical TECH_SAAS_B2B, RLS AS RESTRICTIVE, Nó Orbe Systems & Seed COOHRREIOS BR)

Revision ID: 10a1b2c3d4e5
Revises: 0f6a8b2c7d5e
Create Date: 2026-12-10 07:45:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "10a1b2c3d4e5"
down_revision: Union[str, Sequence[str], None] = "0f6a8b2c7d5e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DDL_POSTGRES = [
    # 1. Feature flag dedicada em inho.businesses (DEFAULT FALSE — Zero-Break)
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS tech_services_module_enabled BOOLEAN NOT NULL DEFAULT FALSE",

    # 2. Tabela 1: inho.service_contracts (Contratos Recorrentes & MRR)
    """
    CREATE TABLE IF NOT EXISTS inho.service_contracts (
        id UUID PRIMARY KEY,
        business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE,
        crm_contact_id UUID REFERENCES inho.crm_contacts(id) ON DELETE SET NULL,
        client_business_id UUID REFERENCES inho.businesses(id) ON DELETE SET NULL,
        client_name VARCHAR(200) NOT NULL,
        client_document VARCHAR(30),
        contact_name VARCHAR(150),
        contact_phone VARCHAR(40),
        contact_email VARCHAR(200),
        service_plan_name VARCHAR(160) NOT NULL,
        mrr_cents INTEGER NOT NULL DEFAULT 0,
        setup_fee_cents INTEGER NOT NULL DEFAULT 0,
        billing_day INTEGER NOT NULL DEFAULT 10,
        status VARCHAR(30) NOT NULL DEFAULT 'ACTIVE',
        readjustment_index VARCHAR(30) NOT NULL DEFAULT 'IPCA',
        next_readjustment_date VARCHAR(20),
        planned_mrr_cents INTEGER,
        start_date VARCHAR(20),
        notes TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_service_contracts_business_id ON inho.service_contracts USING btree (business_id)",
    "CREATE INDEX IF NOT EXISTS ix_service_contracts_crm_contact_id ON inho.service_contracts USING btree (crm_contact_id)",
    "CREATE INDEX IF NOT EXISTS ix_service_contracts_client_business_id ON inho.service_contracts USING btree (client_business_id)",
    "CREATE INDEX IF NOT EXISTS ix_service_contracts_biz_status ON inho.service_contracts USING btree (business_id, status)",

    # 3. Tabela 2: inho.service_projects (Projetos, Implantação & Vencimentos sem senhas em texto puro)
    """
    CREATE TABLE IF NOT EXISTS inho.service_projects (
        id UUID PRIMARY KEY,
        business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE,
        contract_id UUID NOT NULL REFERENCES inho.service_contracts(id) ON DELETE CASCADE,
        project_name VARCHAR(200) NOT NULL,
        environment_type VARCHAR(30) NOT NULL DEFAULT 'PRODUCTION',
        production_url VARCHAR(500),
        repo_or_stack VARCHAR(255),
        stage VARCHAR(30) NOT NULL DEFAULT 'ONBOARDING',
        checklist_json TEXT NOT NULL DEFAULT '[]',
        domain_expires_at VARCHAR(20),
        ssl_expires_at VARCHAR(20),
        cert_a1_expires_at VARCHAR(20),
        technical_notes TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_service_projects_business_id ON inho.service_projects USING btree (business_id)",
    "CREATE INDEX IF NOT EXISTS ix_service_projects_contract_id ON inho.service_projects USING btree (contract_id)",

    # 4. Tabela 3: inho.service_tickets (Chamados & SLA)
    """
    CREATE TABLE IF NOT EXISTS inho.service_tickets (
        id UUID PRIMARY KEY,
        business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE,
        contract_id UUID NOT NULL REFERENCES inho.service_contracts(id) ON DELETE CASCADE,
        project_id UUID REFERENCES inho.service_projects(id) ON DELETE SET NULL,
        protocol VARCHAR(30) NOT NULL,
        title VARCHAR(220) NOT NULL,
        description TEXT,
        category VARCHAR(40) NOT NULL DEFAULT 'SUPORTE',
        priority VARCHAR(20) NOT NULL DEFAULT 'MEDIUM',
        status VARCHAR(30) NOT NULL DEFAULT 'OPEN',
        sla_hours INTEGER NOT NULL DEFAULT 4,
        sla_due_at TIMESTAMPTZ NOT NULL,
        resolved_at TIMESTAMPTZ,
        resolution_notes TEXT,
        assigned_to_name VARCHAR(150),
        created_by_id VARCHAR(36),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_service_tickets_business_id ON inho.service_tickets USING btree (business_id)",
    "CREATE INDEX IF NOT EXISTS ix_service_tickets_contract_id ON inho.service_tickets USING btree (contract_id)",
    "CREATE INDEX IF NOT EXISTS ix_service_tickets_project_id ON inho.service_tickets USING btree (project_id)",
    "CREATE INDEX IF NOT EXISTS ix_service_tickets_biz_status ON inho.service_tickets USING btree (business_id, status)",

    # 5. Blindagem RLS Multi-Tenant (AS RESTRICTIVE + Permissive base p/ authenticated + REVOKE anon — Manual 16)
    "ALTER TABLE inho.service_contracts ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE inho.service_projects ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE inho.service_tickets ENABLE ROW LEVEL SECURITY",
    "REVOKE ALL ON TABLE inho.service_contracts, inho.service_projects, inho.service_tickets FROM anon",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE inho.service_contracts, inho.service_projects, inho.service_tickets TO authenticated",

    "DROP POLICY IF EXISTS deny_anon_service_contracts ON inho.service_contracts",
    "CREATE POLICY deny_anon_service_contracts ON inho.service_contracts AS RESTRICTIVE FOR ALL TO anon USING (false) WITH CHECK (false)",
    "DROP POLICY IF EXISTS tenant_allow_service_contracts ON inho.service_contracts",
    "CREATE POLICY tenant_allow_service_contracts ON inho.service_contracts FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id))",
    "DROP POLICY IF EXISTS tenant_restrictive_service_contracts ON inho.service_contracts",
    "CREATE POLICY tenant_restrictive_service_contracts ON inho.service_contracts AS RESTRICTIVE FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id))",

    "DROP POLICY IF EXISTS deny_anon_service_projects ON inho.service_projects",
    "CREATE POLICY deny_anon_service_projects ON inho.service_projects AS RESTRICTIVE FOR ALL TO anon USING (false) WITH CHECK (false)",
    "DROP POLICY IF EXISTS tenant_allow_service_projects ON inho.service_projects",
    "CREATE POLICY tenant_allow_service_projects ON inho.service_projects FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id))",
    "DROP POLICY IF EXISTS tenant_restrictive_service_projects ON inho.service_projects",
    "CREATE POLICY tenant_restrictive_service_projects ON inho.service_projects AS RESTRICTIVE FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id))",

    "DROP POLICY IF EXISTS deny_anon_service_tickets ON inho.service_tickets",
    "CREATE POLICY deny_anon_service_tickets ON inho.service_tickets AS RESTRICTIVE FOR ALL TO anon USING (false) WITH CHECK (false)",
    "DROP POLICY IF EXISTS tenant_allow_service_tickets ON inho.service_tickets",
    "CREATE POLICY tenant_allow_service_tickets ON inho.service_tickets FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id))",
    "DROP POLICY IF EXISTS tenant_restrictive_service_tickets ON inho.service_tickets",
    "CREATE POLICY tenant_restrictive_service_tickets ON inho.service_tickets AS RESTRICTIVE FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id))",

    # 6. Provisionamento Idempotente do Nó Interno "Orbe Systems" (Dogfooding TECH_SAAS_B2B) + Seed Real COOHRREIOS BR
    """
    DO $$
    DECLARE
        v_rafael_id TEXT;
        v_fin_id TEXT;
        v_orbe_biz_id UUID;
        v_cooh_biz_id UUID;
        v_cooh_contact_id UUID;
        v_cooh_contract_id UUID;
    BEGIN
        SELECT CAST(id AS TEXT) INTO v_rafael_id FROM public.users WHERE LOWER(email) = 'rafael@orbesystems.com.br' LIMIT 1;
        IF v_rafael_id IS NULL THEN
            RETURN;
        END IF;

        -- Localiza o nó principal mais recente do fundador ("RafaHop3" ou "Orbe Systems")
        SELECT id INTO v_orbe_biz_id
        FROM inho.businesses
        WHERE CAST(user_id AS TEXT) = v_rafael_id
          AND (name IN ('Orbe Systems', 'RafaHop3') OR id = 'a5d9f772-c51b-499f-9169-d13a9b8ad6f9'::uuid)
        ORDER BY created_at DESC
        LIMIT 1;

        IF v_orbe_biz_id IS NULL THEN
            v_orbe_biz_id := 'a5d9f772-c51b-499f-9169-d13a9b8ad6f9'::uuid;
            INSERT INTO inho.businesses (
                id, user_id, name, cnpj, category, cashflow_horizon_months,
                plan_tier, billing_cycle, vertical_type, monthly_price_cents,
                max_operators, ai_rag_enabled, ai_rag_max_chunks, cbm_predictive_enabled,
                cooperativa_module_enabled, turismo_module_enabled, pdv_terminal_enabled,
                tech_services_module_enabled, monthly_ai_quota, monthly_ai_used,
                ai_tier_profile, subscription_status, entitlements_customized, created_at, updated_at
            ) VALUES (
                v_orbe_biz_id, v_rafael_id::uuid, 'Orbe Systems', '70.440.402/0001-92', 'SERVICOS', 12,
                'INHO_PILOTO_CUSTOM', 'MONTHLY', 'TECH_SAAS_B2B', 0,
                10, TRUE, 999999, TRUE,
                FALSE, FALSE, FALSE,
                TRUE, 5000, 0,
                'HUB_ENTERPRISE', 'active', TRUE, NOW(), NOW()
            );
        ELSE
            UPDATE inho.businesses
            SET name = 'Orbe Systems',
                cnpj = COALESCE(NULLIF(cnpj, ''), '70.440.402/0001-92'),
                category = 'SERVICOS',
                plan_tier = 'INHO_PILOTO_CUSTOM',
                vertical_type = 'TECH_SAAS_B2B',
                max_operators = GREATEST(COALESCE(max_operators, 10), 10),
                ai_rag_enabled = TRUE,
                ai_rag_max_chunks = 999999,
                cbm_predictive_enabled = TRUE,
                tech_services_module_enabled = TRUE,
                monthly_ai_quota = GREATEST(COALESCE(monthly_ai_quota, 5000), 5000),
                ai_tier_profile = 'HUB_ENTERPRISE',
                subscription_status = 'active',
                entitlements_customized = TRUE,
                updated_at = NOW()
            WHERE id = v_orbe_biz_id;
        END IF;

        -- Vincula financeiro@orbesystems.com.br ao nó interno Orbe Systems
        SELECT CAST(id AS TEXT) INTO v_fin_id FROM public.users WHERE LOWER(email) = 'financeiro@orbesystems.com.br' LIMIT 1;
        IF v_fin_id IS NOT NULL THEN
            INSERT INTO inho.business_operators (id, business_id, user_id, role, created_at)
            SELECT 'b7e91f20-41d2-4c9a-9c55-01f8a234b901'::uuid, v_orbe_biz_id, v_fin_id::uuid, 'admin', NOW()
            WHERE NOT EXISTS (
                SELECT 1 FROM inho.business_operators
                WHERE business_id = v_orbe_biz_id AND CAST(user_id AS TEXT) = v_fin_id
            );
        END IF;

        -- Localiza o nó real da cliente COOHRREIOS BR para vínculo read-only
        SELECT id INTO v_cooh_biz_id
        FROM inho.businesses
        WHERE UPPER(name) LIKE '%COOHRREIOS%'
        ORDER BY created_at DESC
        LIMIT 1;

        -- Cria/reaproveita contato CRM da COOHRREIOS BR dentro do nó Orbe Systems (para Billing / Despesas Repassáveis / OrBrick)
        SELECT id INTO v_cooh_contact_id
        FROM inho.crm_contacts
        WHERE business_id = v_orbe_biz_id AND UPPER(name) LIKE '%COOHRREIOS%'
        LIMIT 1;

        IF v_cooh_contact_id IS NULL THEN
            v_cooh_contact_id := 'c901a4b2-7d3e-4a11-8f22-65c063ef0001'::uuid;
            INSERT INTO inho.crm_contacts (
                id, business_id, name, email, category, is_active, ai_attendance_enabled, opt_in_marketing, notes, created_at, updated_at
            ) VALUES (
                v_cooh_contact_id, v_orbe_biz_id, 'COOHRREIOS BR', 'coohrreiosbr@orbesystems.com.br',
                'CUSTOMER', TRUE, TRUE, TRUE, 'Cliente piloto oficial INHO ERP (Cooperativismo).', NOW(), NOW()
            ) ON CONFLICT DO NOTHING;
        END IF;

        -- Registra o Contrato B2B real da COOHRREIOS BR no nó Orbe Systems
        SELECT id INTO v_cooh_contract_id
        FROM inho.service_contracts
        WHERE business_id = v_orbe_biz_id AND UPPER(client_name) LIKE '%COOHRREIOS%'
        LIMIT 1;

        IF v_cooh_contract_id IS NULL THEN
            v_cooh_contract_id := 'd802b5c3-8e4f-4b22-9a33-65c063ef0002'::uuid;
            INSERT INTO inho.service_contracts (
                id, business_id, crm_contact_id, client_business_id,
                client_name, contact_name, contact_email,
                service_plan_name, mrr_cents, setup_fee_cents, billing_day,
                status, readjustment_index, next_readjustment_date, planned_mrr_cents,
                start_date, notes, created_at, updated_at
            ) VALUES (
                v_cooh_contract_id, v_orbe_biz_id, v_cooh_contact_id, v_cooh_biz_id,
                'COOHRREIOS BR', 'Paulo / Luiza', 'coohrreiosbr@orbesystems.com.br',
                'Licenciamento INHO ERP Piloto Custom (Cooperativismo + RAG)',
                20000, 0, 10,
                'ACTIVE', 'FIXO_ACORDADO', '2027-01-01', 25000,
                '2026-12-01',
                'NFS-e nº 1 (Dez/2026 — R$ 200,00) emitida em 03/12/2026. Acordo 2027 alinhado com Paulo: R$ 250,00/mês a partir de Jan/2027.',
                NOW(), NOW()
            );

            INSERT INTO inho.service_projects (
                id, business_id, contract_id, project_name, environment_type,
                production_url, repo_or_stack, stage, checklist_json,
                domain_expires_at, ssl_expires_at, technical_notes,
                created_at, updated_at
            ) VALUES (
                'e703c6d4-9f50-4c33-8b44-65c063ef0003'::uuid,
                v_orbe_biz_id,
                v_cooh_contract_id,
                'Implantação & Produção INHO ERP — COOHRREIOS BR',
                'PRODUCTION',
                'https://inho.orbesystems.com.br',
                'Next.js 15 (Vercel) + FastAPI Async (AWS EC2) + Supabase RLS',
                'LIVE',
                '[{"id":"1","label":"Provisionamento do nó INHO_PILOTO_CUSTOM com RLS","done":true},{"id":"2","label":"Ajustes Cadastro de Cooperados (Status Desligado, SSP/RS, Projeto e CEP ViaCEP)","done":true},{"id":"3","label":"Blindagem de login coohrreiosbr / coohrreiorbr e 2FA opcional","done":true},{"id":"4","label":"Emissão da NFS-e nº 1 (Dez/2026) e formalização do acordo 2027","done":true}]',
                '2027-08-15',
                '2027-03-08',
                'Nó isolado #65c063ef em operação produtiva estável. Proibido armazenar credenciais em texto puro neste registro.',
                NOW(),
                NOW()
            ) ON CONFLICT DO NOTHING;
        END IF;
    END $$;
    """,
]


def upgrade() -> None:
    bind = op.get_bind()
    is_sqlite = str(bind.dialect.name).lower() == "sqlite"
    if is_sqlite:
        op.execute("ALTER TABLE businesses ADD COLUMN tech_services_module_enabled BOOLEAN NOT NULL DEFAULT 0")
        op.execute(
            "CREATE TABLE IF NOT EXISTS service_contracts ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36) NOT NULL, "
            "crm_contact_id VARCHAR(36), client_business_id VARCHAR(36), "
            "client_name VARCHAR(200) NOT NULL, client_document VARCHAR(30), "
            "contact_name VARCHAR(150), contact_phone VARCHAR(40), contact_email VARCHAR(200), "
            "service_plan_name VARCHAR(160) NOT NULL, mrr_cents INTEGER NOT NULL DEFAULT 0, "
            "setup_fee_cents INTEGER NOT NULL DEFAULT 0, billing_day INTEGER NOT NULL DEFAULT 10, "
            "status VARCHAR(30) NOT NULL DEFAULT 'ACTIVE', readjustment_index VARCHAR(30) NOT NULL DEFAULT 'IPCA', "
            "next_readjustment_date VARCHAR(20), planned_mrr_cents INTEGER, start_date VARCHAR(20), "
            "notes TEXT, created_at TIMESTAMP NOT NULL, updated_at TIMESTAMP NOT NULL)"
        )
        op.execute(
            "CREATE TABLE IF NOT EXISTS service_projects ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36) NOT NULL, contract_id VARCHAR(36) NOT NULL, "
            "project_name VARCHAR(200) NOT NULL, environment_type VARCHAR(30) NOT NULL DEFAULT 'PRODUCTION', "
            "production_url VARCHAR(500), repo_or_stack VARCHAR(255), stage VARCHAR(30) NOT NULL DEFAULT 'ONBOARDING', "
            "checklist_json TEXT NOT NULL DEFAULT '[]', domain_expires_at VARCHAR(20), ssl_expires_at VARCHAR(20), "
            "cert_a1_expires_at VARCHAR(20), technical_notes TEXT, created_at TIMESTAMP NOT NULL, updated_at TIMESTAMP NOT NULL)"
        )
        op.execute(
            "CREATE TABLE IF NOT EXISTS service_tickets ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36) NOT NULL, contract_id VARCHAR(36) NOT NULL, "
            "project_id VARCHAR(36), protocol VARCHAR(30) NOT NULL, title VARCHAR(220) NOT NULL, "
            "description TEXT, category VARCHAR(40) NOT NULL DEFAULT 'SUPORTE', priority VARCHAR(20) NOT NULL DEFAULT 'MEDIUM', "
            "status VARCHAR(30) NOT NULL DEFAULT 'OPEN', sla_hours INTEGER NOT NULL DEFAULT 4, "
            "sla_due_at TIMESTAMP NOT NULL, resolved_at TIMESTAMP, resolution_notes TEXT, "
            "assigned_to_name VARCHAR(150), created_by_id VARCHAR(36), created_at TIMESTAMP NOT NULL, updated_at TIMESTAMP NOT NULL)"
        )
        return
    for stmt in _DDL_POSTGRES:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    is_sqlite = str(bind.dialect.name).lower() == "sqlite"
    prefix = "" if is_sqlite else "inho."
    op.execute(f"DROP TABLE IF EXISTS {prefix}service_tickets")
    op.execute(f"DROP TABLE IF EXISTS {prefix}service_projects")
    op.execute(f"DROP TABLE IF EXISTS {prefix}service_contracts")
    if not is_sqlite:
        op.execute("ALTER TABLE inho.businesses DROP COLUMN IF EXISTS tech_services_module_enabled")
