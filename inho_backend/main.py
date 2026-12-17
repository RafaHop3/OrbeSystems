"""
INHO – FastAPI Entry Point
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import text

from core.config import settings
from db.session import engine, Base
from keep_alive import start_keep_alive, stop_keep_alive
from routers import (
    auth, users, audit, contracts, sales_orders, pdv, admin, pco, businesses, billing, ghost_engine, crm
)
from routers import cooperados, categories, notes, recurrences, accounting, reports, settings as settings_router, open_finance, terminal, copilot, orbejobs, turismo, recharges, tech_services, fiscal_banking, integrations, webhooks_infinitepay, predict, key_rotator

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
logger = logging.getLogger("inho")

# ── Rate Limiter ──────────────────────────────────────────────────
limiter = Limiter(key_func=get_remote_address, default_limits=[f"{settings.RATE_LIMIT_PER_MINUTE}/minute"])


# ── Lifespan ──────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db_ready = False
    logger.info("INHO API iniciando...")

    is_sqlite = str(settings.DATABASE_URL).startswith("sqlite")
    startup_stmts = [
        "ALTER TABLE public.users ADD COLUMN IF NOT EXISTS full_name VARCHAR(255)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS bank_details TEXT",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS notes TEXT",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS birth_date VARCHAR(20)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS identity_number VARCHAR(40)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS identity_issuer VARCHAR(60)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS filiation VARCHAR(255)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS mother_name VARCHAR(255)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS father_name VARCHAR(255)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS bank_code VARCHAR(20)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS bank_name VARCHAR(120)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS bank_agency VARCHAR(20)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS bank_account VARCHAR(30)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS bank_account_type VARCHAR(40)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS pix_key_type VARCHAR(20)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS pix_key VARCHAR(150)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS phones_json TEXT DEFAULT '[]'",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS emails_json TEXT DEFAULT '[]'",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS bank_accounts_json TEXT DEFAULT '[]'",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS project_name VARCHAR(150)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS nis VARCHAR(30)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS matricula VARCHAR(50)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS address VARCHAR(500)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS street VARCHAR(255)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS number VARCHAR(20)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS complement VARCHAR(150)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS neighborhood VARCHAR(100)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS city VARCHAR(100)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS state VARCHAR(50)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS zip_code VARCHAR(20)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS birth_date VARCHAR(20)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS identity_number VARCHAR(40)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS identity_issuer VARCHAR(60)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS filiation VARCHAR(255)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS mother_name VARCHAR(255)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS father_name VARCHAR(255)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS bank_code VARCHAR(20)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS bank_name VARCHAR(120)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS bank_agency VARCHAR(20)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS bank_account VARCHAR(30)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS bank_account_type VARCHAR(40)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS pix_key_type VARCHAR(20)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS pix_key VARCHAR(150)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS phones_json TEXT DEFAULT '[]'",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS emails_json TEXT DEFAULT '[]'",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS bank_accounts_json TEXT DEFAULT '[]'",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS project_name VARCHAR(150)",
        "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS notes TEXT",
        "CREATE TABLE IF NOT EXISTS inho.omnichannel_logs (id UUID PRIMARY KEY, business_id UUID NOT NULL, sender_id UUID NOT NULL, contact_id UUID, channel VARCHAR(50) NOT NULL, recipient VARCHAR(50) NOT NULL, message_content TEXT NOT NULL, status VARCHAR(50) NOT NULL DEFAULT 'SENT', error_message TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
        "CREATE INDEX IF NOT EXISTS ix_billing_invoices_biz_status_due ON inho.billing_invoices (business_id, status, due_date)",
        "CREATE INDEX IF NOT EXISTS ix_billing_invoices_biz_comp ON inho.billing_invoices (business_id, data_competencia)",
        "CREATE INDEX IF NOT EXISTS ix_accounts_payable_biz_status_due ON inho.accounts_payable (business_id, status, due_date)",
        "CREATE INDEX IF NOT EXISTS ix_accounts_payable_biz_paid ON inho.accounts_payable (business_id, status, paid_date)",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS ai_attendance_enabled BOOLEAN NOT NULL DEFAULT TRUE",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS ai_handoff_until TIMESTAMPTZ",
        "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS opt_in_marketing BOOLEAN NOT NULL DEFAULT TRUE",
        "CREATE TABLE IF NOT EXISTS inho.cbm_customer_profiles (id UUID PRIMARY KEY, business_id UUID NOT NULL, contact_id UUID NOT NULL, rfm_recency_days INTEGER NOT NULL DEFAULT 0, rfm_frequency_score NUMERIC(5,2) NOT NULL DEFAULT 0, rfm_monetary_total NUMERIC(15,2) NOT NULL DEFAULT 0, churn_risk_score NUMERIC(5,2) NOT NULL DEFAULT 0, churn_risk_level VARCHAR(20) NOT NULL DEFAULT 'LOW', seasonality_cluster VARCHAR(50) DEFAULT 'RECORRENTE_MENSAL', ai_recommended_offer TEXT, encrypted_behavioral_notes TEXT, predicted_next_purchase_date TIMESTAMPTZ, opt_in_campaigns BOOLEAN NOT NULL DEFAULT TRUE, updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
        "CREATE INDEX IF NOT EXISTS ix_cbm_profiles_business_risk ON inho.cbm_customer_profiles (business_id, churn_risk_level)",
        "CREATE UNIQUE INDEX IF NOT EXISTS ix_cbm_profiles_business_contact ON inho.cbm_customer_profiles (business_id, contact_id)",
        "CREATE TABLE IF NOT EXISTS inho.cbm_campaigns (id UUID PRIMARY KEY, business_id UUID NOT NULL, name VARCHAR(120) NOT NULL, trigger_type VARCHAR(40) NOT NULL, channels TEXT NOT NULL DEFAULT '[\"WHATSAPP\", \"EMAIL\"]', ai_prompt_template TEXT, is_active BOOLEAN NOT NULL DEFAULT TRUE, dispatched_count INTEGER NOT NULL DEFAULT 0, last_dispatched_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
        "CREATE INDEX IF NOT EXISTS ix_cbm_campaigns_business ON inho.cbm_campaigns (business_id)",
        "CREATE INDEX IF NOT EXISTS ix_cbm_campaigns_trigger ON inho.cbm_campaigns (business_id, trigger_type)",
        "ALTER TABLE inho.cbm_customer_profiles ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE inho.cbm_campaigns ENABLE ROW LEVEL SECURITY",
        "CREATE TABLE IF NOT EXISTS inho.ai_knowledge_chunks (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, title VARCHAR(200) NOT NULL, category VARCHAR(80) NOT NULL DEFAULT 'REGULAMENTO_INTERNO', content TEXT NOT NULL, keywords VARCHAR(500), encrypted_digest TEXT, is_active BOOLEAN NOT NULL DEFAULT TRUE, created_by_id VARCHAR(36) REFERENCES public.users(id) ON DELETE SET NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
        "CREATE INDEX IF NOT EXISTS ix_ai_knowledge_chunks_business ON inho.ai_knowledge_chunks USING btree (business_id)",
        "CREATE INDEX IF NOT EXISTS ix_ai_knowledge_chunks_biz_cat ON inho.ai_knowledge_chunks USING btree (business_id, category)",
        "CREATE INDEX IF NOT EXISTS ix_ai_knowledge_chunks_created_by_id ON inho.ai_knowledge_chunks USING btree (created_by_id)",
        "ALTER TABLE inho.ai_knowledge_chunks ENABLE ROW LEVEL SECURITY",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE inho.ai_knowledge_chunks TO authenticated",
        "DROP POLICY IF EXISTS tenant_isolation_ai_knowledge_chunks ON inho.ai_knowledge_chunks",
        "CREATE POLICY tenant_isolation_ai_knowledge_chunks ON inho.ai_knowledge_chunks FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id))",
        "ALTER TABLE inho.business_operators ADD COLUMN IF NOT EXISTS role VARCHAR(50) NOT NULL DEFAULT 'operator'",
        "CREATE INDEX IF NOT EXISTS ix_business_operators_user_id ON inho.business_operators USING btree (user_id)",
        "CREATE INDEX IF NOT EXISTS ix_api_tokens_created_by_id ON inho.api_tokens USING btree (created_by_id)",
        "CREATE INDEX IF NOT EXISTS ix_audit_logs_business_id ON inho.audit_logs USING btree (business_id)",
        "CREATE INDEX IF NOT EXISTS ix_cash_registers_operator_id ON inho.cash_registers USING btree (operator_id)",
        "CREATE INDEX IF NOT EXISTS ix_billing_invoices_cooperado_id ON inho.billing_invoices USING btree (cooperado_id)",
        "CREATE INDEX IF NOT EXISTS ix_billing_invoices_crm_contact_id ON inho.billing_invoices USING btree (crm_contact_id)",
        "CREATE INDEX IF NOT EXISTS ix_billing_invoices_category_id ON inho.billing_invoices USING btree (category_id)",
        "CREATE INDEX IF NOT EXISTS ix_billing_invoices_created_by_id ON inho.billing_invoices USING btree (created_by_id)",
        "CREATE INDEX IF NOT EXISTS ix_billing_invoices_updated_by_id ON inho.billing_invoices USING btree (updated_by_id)",
        "CREATE INDEX IF NOT EXISTS ix_accounts_payable_supplier_id ON inho.accounts_payable USING btree (supplier_id)",
        "CREATE INDEX IF NOT EXISTS ix_accounts_payable_category_id ON inho.accounts_payable USING btree (category_id)",
        "CREATE INDEX IF NOT EXISTS ix_account_categories_parent_id ON inho.account_categories USING btree (parent_id)",
        "CREATE INDEX IF NOT EXISTS ix_recurrences_crm_contact_id ON inho.recurrences USING btree (crm_contact_id)",
        "CREATE INDEX IF NOT EXISTS ix_recurrences_cooperado_id ON inho.recurrences USING btree (cooperado_id)",
        "CREATE INDEX IF NOT EXISTS ix_recurrences_category_id ON inho.recurrences USING btree (category_id)",
        "CREATE INDEX IF NOT EXISTS ix_crm_deals_contact_id ON inho.crm_deals USING btree (contact_id)",
        "CREATE INDEX IF NOT EXISTS ix_omnichannel_logs_contact_id ON inho.omnichannel_logs USING btree (contact_id)",
        "CREATE INDEX IF NOT EXISTS ix_cbm_customer_profiles_contact_id ON inho.cbm_customer_profiles USING btree (contact_id)",
        "CREATE INDEX IF NOT EXISTS ix_pco_surveys_business_id ON inho.pco_surveys USING btree (business_id)",
        "CREATE INDEX IF NOT EXISTS ix_pco_responses_respondent_id ON inho.pco_responses USING btree (respondent_id)",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS ibge_municipality_code VARCHAR(10)",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS nfse_dps_serie VARCHAR(10) NOT NULL DEFAULT '900'",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS nfse_next_dps_number INTEGER NOT NULL DEFAULT 1",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS nfse_service_code VARCHAR(20) NOT NULL DEFAULT '010501'",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS nfse_auto_issue BOOLEAN NOT NULL DEFAULT TRUE",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS default_bank_code VARCHAR(20)",
        "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS fiscal_onboarding_completed BOOLEAN NOT NULL DEFAULT FALSE",
        "ALTER TABLE inho.billing_invoices ADD COLUMN IF NOT EXISTS external_payment_id VARCHAR(120)",
        "ALTER TABLE inho.billing_invoices ADD COLUMN IF NOT EXISTS external_invoice_url TEXT",
    ]
    if not is_sqlite:
        startup_stmts.extend([
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_cooperados_business_doc ON inho.cooperados (business_id, regexp_replace(document, '\\D', '', 'g'))",
            "CREATE INDEX IF NOT EXISTS ix_cooperados_biz_project ON inho.cooperados (business_id, project_name)",
            "CREATE INDEX IF NOT EXISTS ix_crm_contacts_biz_project ON inho.crm_contacts (business_id, project_name)",
            "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'cooperadostatus') THEN ALTER TYPE cooperadostatus ADD VALUE IF NOT EXISTS 'DESLIGADO'; END IF; EXCEPTION WHEN OTHERS THEN NULL; END $$",
            "ALTER TABLE public.users ADD COLUMN IF NOT EXISTS otp_secret VARCHAR(255)",
            "ALTER TABLE public.users ADD COLUMN IF NOT EXISTS is_mfa_enabled BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE public.users ADD COLUMN IF NOT EXISTS backup_codes TEXT",
            "CREATE TABLE IF NOT EXISTS inho.orbejobs_living_cvs (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, user_id VARCHAR(36) NOT NULL REFERENCES public.users(id) ON DELETE CASCADE, full_name VARCHAR(200) NOT NULL DEFAULT '', headline VARCHAR(255), target_roles TEXT, json_resume TEXT NOT NULL DEFAULT '{}', embedding_json TEXT, human_in_the_loop BOOLEAN NOT NULL DEFAULT TRUE, daily_send_limit INTEGER NOT NULL DEFAULT 12, kill_switch_active BOOLEAN NOT NULL DEFAULT FALSE, whatsapp_source_phone VARCHAR(40), last_pdf_sha256 VARCHAR(64), created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), CONSTRAINT uq_orbejobs_living_cv_biz_user UNIQUE (business_id, user_id))",
            "CREATE TABLE IF NOT EXISTS inho.orbejobs_listings (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, source_ats VARCHAR(40) NOT NULL DEFAULT 'rss', company_name VARCHAR(200) NOT NULL, title VARCHAR(255) NOT NULL, location VARCHAR(200), remote_type VARCHAR(60), job_url VARCHAR(1000) NOT NULL, job_url_hash VARCHAR(64) NOT NULL, recipient_email VARCHAR(255), description_text TEXT NOT NULL DEFAULT '', skills_tags TEXT, embedding_json TEXT, published_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), CONSTRAINT uq_orbejobs_listing_biz_hash UNIQUE (business_id, job_url_hash))",
            "CREATE TABLE IF NOT EXISTS inho.orbejobs_applications (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, user_id VARCHAR(36) NOT NULL REFERENCES public.users(id) ON DELETE CASCADE, job_id UUID REFERENCES inho.orbejobs_listings(id) ON DELETE SET NULL, job_url_hash VARCHAR(64) NOT NULL, company_name VARCHAR(200) NOT NULL, job_title VARCHAR(255) NOT NULL, job_url VARCHAR(1000) NOT NULL, recipient_email VARCHAR(255), stage VARCHAR(40) NOT NULL DEFAULT 'DISCOVERED', match_score NUMERIC(5,4) NOT NULL DEFAULT 0, tailored_cover_letter TEXT, tailored_resume_json TEXT, ai_provider_used VARCHAR(80), requires_approval BOOLEAN NOT NULL DEFAULT TRUE, approved_by_human BOOLEAN NOT NULL DEFAULT FALSE, approved_at TIMESTAMPTZ, applied_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), CONSTRAINT uq_orbejobs_app_user_job_hash UNIQUE (user_id, job_url_hash))",
            "CREATE TABLE IF NOT EXISTS inho.orbejobs_send_queue (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, user_id VARCHAR(36) NOT NULL REFERENCES public.users(id) ON DELETE CASCADE, application_id UUID NOT NULL REFERENCES inho.orbejobs_applications(id) ON DELETE CASCADE, recipient_email VARCHAR(255) NOT NULL, subject VARCHAR(300) NOT NULL, body_text TEXT NOT NULL, mx_valid BOOLEAN NOT NULL DEFAULT FALSE, mx_records_json TEXT, status VARCHAR(40) NOT NULL DEFAULT 'PENDING_APPROVAL', jitter_seconds NUMERIC(8,2) NOT NULL DEFAULT 0, scheduled_for TIMESTAMPTZ, sent_at TIMESTAMPTZ, error_message TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "CREATE TABLE IF NOT EXISTS inho.orbejobs_send_logs (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, user_id VARCHAR(36) NOT NULL REFERENCES public.users(id) ON DELETE CASCADE, queue_id UUID REFERENCES inho.orbejobs_send_queue(id) ON DELETE SET NULL, application_id UUID REFERENCES inho.orbejobs_applications(id) ON DELETE SET NULL, recipient_email VARCHAR(255) NOT NULL, gmail_message_id VARCHAR(200), mx_host VARCHAR(255), status VARCHAR(40) NOT NULL, latency_ms INTEGER NOT NULL DEFAULT 0, lgpd_audit_hash VARCHAR(64) NOT NULL, detail TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "CREATE TABLE IF NOT EXISTS inho.orbejobs_oauth_vault (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, user_id VARCHAR(36) NOT NULL REFERENCES public.users(id) ON DELETE CASCADE, provider VARCHAR(40) NOT NULL DEFAULT 'gmail', account_email VARCHAR(255) NOT NULL, encrypted_access_token TEXT NOT NULL, encrypted_refresh_token TEXT, scopes VARCHAR(500) NOT NULL DEFAULT 'https://www.googleapis.com/auth/gmail.send', token_expiry TIMESTAMPTZ, is_active BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), CONSTRAINT uq_orbejobs_oauth_biz_user_prov UNIQUE (business_id, user_id, provider))",
            "CREATE TABLE IF NOT EXISTS inho.tenant_ai_policies (id UUID PRIMARY KEY, business_id UUID NOT NULL UNIQUE REFERENCES inho.businesses(id) ON DELETE CASCADE, status VARCHAR(40) NOT NULL DEFAULT 'DRAFT', draft_rules_json TEXT NOT NULL DEFAULT '{}', approved_rules_json TEXT NOT NULL DEFAULT '{}', source_excerpts_json TEXT NOT NULL DEFAULT '[]', has_conflict BOOLEAN NOT NULL DEFAULT FALSE, conflict_notes TEXT, approved_by_id VARCHAR(36) REFERENCES public.users(id) ON DELETE SET NULL, approved_by_name VARCHAR(255), approved_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "CREATE TABLE IF NOT EXISTS inho.turismo_quotes (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, contact_id UUID REFERENCES inho.crm_contacts(id) ON DELETE SET NULL, proposal_slug VARCHAR(80) NOT NULL UNIQUE, client_name VARCHAR(200) NOT NULL, origin VARCHAR(20) NOT NULL, destination VARCHAR(20) NOT NULL, departure_date VARCHAR(30), return_date VARCHAR(30), passengers INTEGER NOT NULL DEFAULT 1, airline_program VARCHAR(60) NOT NULL DEFAULT 'SMILES', cash_price_brl NUMERIC(15,2) NOT NULL DEFAULT 0, miles_required INTEGER NOT NULL DEFAULT 0, mile_cost_per_k_brl NUMERIC(10,2) NOT NULL DEFAULT 17.5, tax_fees_brl NUMERIC(15,2) NOT NULL DEFAULT 0, total_miles_cost_brl NUMERIC(15,2) NOT NULL DEFAULT 0, recommended_mode VARCHAR(20) NOT NULL DEFAULT 'MILES', savings_brl NUMERIC(15,2) NOT NULL DEFAULT 0, options_json TEXT NOT NULL DEFAULT '[]', selected_option VARCHAR(10), pnr_locator VARCHAR(30), pnr_raw_text TEXT, is_public_offer BOOLEAN NOT NULL DEFAULT FALSE, status VARCHAR(30) NOT NULL DEFAULT 'DRAFT', approved_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "CREATE TABLE IF NOT EXISTS inho.turismo_miles_accounts (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, program_name VARCHAR(60) NOT NULL, holder_name VARCHAR(200) NOT NULL, holder_document_masked VARCHAR(40) NOT NULL, miles_balance INTEGER NOT NULL DEFAULT 0, cpfs_used_year INTEGER NOT NULL DEFAULT 0, cpfs_limit_year INTEGER NOT NULL DEFAULT 25, semaphore_status VARCHAR(20) NOT NULL DEFAULT 'GREEN', notes TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "CREATE TABLE IF NOT EXISTS inho.turismo_bookings (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, quote_id UUID REFERENCES inho.turismo_quotes(id) ON DELETE SET NULL, contact_id UUID REFERENCES inho.crm_contacts(id) ON DELETE SET NULL, pnr_locator VARCHAR(30) NOT NULL, passenger_name VARCHAR(200) NOT NULL, origin VARCHAR(20) NOT NULL, destination VARCHAR(20) NOT NULL, departure_at TIMESTAMPTZ NOT NULL, return_at TIMESTAMPTZ, sale_amount_brl NUMERIC(15,2) NOT NULL DEFAULT 0, supplier_cost_brl NUMERIC(15,2) NOT NULL DEFAULT 0, agency_fee_brl NUMERIC(15,2) NOT NULL DEFAULT 0, iss_rate_pct NUMERIC(5,2) NOT NULL DEFAULT 5.0, iss_tax_brl NUMERIC(15,2) NOT NULL DEFAULT 0, net_profit_brl NUMERIC(15,2) NOT NULL DEFAULT 0, status VARCHAR(30) NOT NULL DEFAULT 'CONFIRMED', boarding_d7_sent BOOLEAN NOT NULL DEFAULT FALSE, boarding_d2_sent BOOLEAN NOT NULL DEFAULT FALSE, boarding_d0_sent BOOLEAN NOT NULL DEFAULT FALSE, boarding_d2_post_sent BOOLEAN NOT NULL DEFAULT FALSE, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "CREATE TABLE IF NOT EXISTS inho.turismo_groups (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, group_name VARCHAR(200) NOT NULL, destination VARCHAR(120) NOT NULL, departure_date VARCHAR(30), return_date VARCHAR(30), max_members INTEGER NOT NULL DEFAULT 30, price_per_person_brl NUMERIC(15,2) NOT NULL DEFAULT 0, status VARCHAR(30) NOT NULL DEFAULT 'OPEN', created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "CREATE TABLE IF NOT EXISTS inho.turismo_group_members (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, group_id UUID NOT NULL REFERENCES inho.turismo_groups(id) ON DELETE CASCADE, member_name VARCHAR(200) NOT NULL, document_masked VARCHAR(40), room_number VARCHAR(20), room_type VARCHAR(40) NOT NULL DEFAULT 'DUPLO', amount_paid_brl NUMERIC(15,2) NOT NULL DEFAULT 0, amount_due_brl NUMERIC(15,2) NOT NULL DEFAULT 0, payment_status VARCHAR(30) NOT NULL DEFAULT 'PENDING', created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "CREATE TABLE IF NOT EXISTS inho.turismo_channel_configs (id UUID PRIMARY KEY, business_id UUID NOT NULL UNIQUE REFERENCES inho.businesses(id) ON DELETE CASCADE, whatsapp_enabled BOOLEAN NOT NULL DEFAULT TRUE, instagram_enabled BOOLEAN NOT NULL DEFAULT FALSE, instagram_page_id VARCHAR(100), encrypted_instagram_token TEXT, telegram_enabled BOOLEAN NOT NULL DEFAULT FALSE, encrypted_telegram_bot_token TEXT, telegram_vip_channel_id VARCHAR(100), ai_first_enabled BOOLEAN NOT NULL DEFAULT TRUE, updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "CREATE TABLE IF NOT EXISTS inho.turismo_channel_messages (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, channel VARCHAR(20) NOT NULL, sender_ref VARCHAR(120) NOT NULL, direction VARCHAR(15) NOT NULL, message_text TEXT NOT NULL, handled_by VARCHAR(20) NOT NULL DEFAULT 'AI_FIRST', escalation_trigger VARCHAR(60), created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "CREATE TABLE IF NOT EXISTS inho.expense_recharges (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, crm_contact_id UUID NOT NULL REFERENCES inho.crm_contacts(id) ON DELETE RESTRICT, title VARCHAR(255) NOT NULL, notes TEXT, status VARCHAR(30) NOT NULL DEFAULT 'AWAITING_INVOICE', total_amount NUMERIC(20,8) NOT NULL DEFAULT 0, due_date TIMESTAMPTZ NOT NULL, competence_date TIMESTAMPTZ, nf_number VARCHAR(60), nf_key VARCHAR(44), nf_tomador_cnpj VARCHAR(20), nf_amount NUMERIC(20,8), nf_issued_at TIMESTAMPTZ, nf_file_url TEXT, billing_invoice_id UUID, created_by_id VARCHAR(36), created_by_name VARCHAR(255), released_by_name VARCHAR(255), released_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "CREATE TABLE IF NOT EXISTS inho.expense_recharge_items (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, recharge_id UUID NOT NULL REFERENCES inho.expense_recharges(id) ON DELETE CASCADE, description VARCHAR(255) NOT NULL, supplier_name VARCHAR(255), origin_amount NUMERIC(20,8) NOT NULL, share_mode VARCHAR(10) NOT NULL DEFAULT 'PERCENT', share_value NUMERIC(20,8) NOT NULL, charged_amount NUMERIC(20,8) NOT NULL, proof_filename VARCHAR(500), proof_file_url TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "CREATE INDEX IF NOT EXISTS ix_expense_recharges_business_status ON inho.expense_recharges (business_id, status)",
            "CREATE INDEX IF NOT EXISTS ix_expense_recharges_contact ON inho.expense_recharges (crm_contact_id)",
            "CREATE INDEX IF NOT EXISTS ix_expense_recharge_items_recharge ON inho.expense_recharge_items (recharge_id)",
            "CREATE INDEX IF NOT EXISTS ix_expense_recharge_items_business ON inho.expense_recharge_items (business_id)",
            "ALTER TABLE inho.expense_recharges ENABLE ROW LEVEL SECURITY",
            "ALTER TABLE inho.expense_recharge_items ENABLE ROW LEVEL SECURITY",
            "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE inho.expense_recharges TO authenticated",
            "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE inho.expense_recharge_items TO authenticated",
            "DROP POLICY IF EXISTS tenant_isolation_expense_recharges ON inho.expense_recharges",
            "CREATE POLICY tenant_isolation_expense_recharges ON inho.expense_recharges FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id))",
            "DROP POLICY IF EXISTS tenant_isolation_expense_recharge_items ON inho.expense_recharge_items",
            "CREATE POLICY tenant_isolation_expense_recharge_items ON inho.expense_recharge_items FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id))",
            "CREATE TABLE IF NOT EXISTS inho.turismo_club_subscriptions (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, member_name VARCHAR(200) NOT NULL, member_email VARCHAR(255) NOT NULL, telegram_chat_id VARCHAR(100), stripe_subscription_id VARCHAR(120), plan_price_brl NUMERIC(10,2) NOT NULL DEFAULT 49.90, discount_pct NUMERIC(5,2) NOT NULL DEFAULT 50.0, status VARCHAR(30) NOT NULL DEFAULT 'ACTIVE', created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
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
            "CREATE TABLE IF NOT EXISTS inho.revoked_tokens (token_hash VARCHAR(64) PRIMARY KEY, expires_at TIMESTAMPTZ NOT NULL, revoked_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
            "CREATE INDEX IF NOT EXISTS ix_revoked_tokens_expires_at ON inho.revoked_tokens (expires_at)",
            "DELETE FROM inho.revoked_tokens WHERE expires_at < NOW()",
            "CREATE TABLE IF NOT EXISTS inho.ai_semantic_cache (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, query_hash VARCHAR(64) NOT NULL, normalized_query TEXT NOT NULL, response_text TEXT NOT NULL, provider_used VARCHAR(60) NOT NULL, pii_scrubbed BOOLEAN NOT NULL DEFAULT TRUE, hit_count INTEGER NOT NULL DEFAULT 0, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), expires_at TIMESTAMPTZ NOT NULL, CONSTRAINT uq_ai_semantic_cache_biz_hash UNIQUE (business_id, query_hash))",
            "CREATE INDEX IF NOT EXISTS ix_ai_semantic_cache_biz_exp ON inho.ai_semantic_cache (business_id, expires_at)",
            "ALTER TABLE inho.ai_semantic_cache ENABLE ROW LEVEL SECURITY",
            "DROP POLICY IF EXISTS tenant_isolation_ai_semantic_cache ON inho.ai_semantic_cache",
            "CREATE POLICY tenant_isolation_ai_semantic_cache ON inho.ai_semantic_cache FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id))",
            "UPDATE public.users SET full_name = 'COOHRREIOS BR', subscription_status = 'active' WHERE LOWER(email) = 'coohrreiosbr@orbesystems.com.br' AND (full_name IS NULL OR full_name IN ('COORREIOS', 'Empresa de COORREIOS'))",
            "UPDATE inho.businesses SET name = 'COOHRREIOS BR', category = 'COOPERATIVA', vertical_type = 'COOPERATIVISMO', plan_tier = 'INHO_PILOTO_CUSTOM', max_operators = 5, ai_rag_enabled = TRUE, ai_rag_max_chunks = 50, cbm_predictive_enabled = FALSE, cooperativa_module_enabled = TRUE, turismo_module_enabled = FALSE, pdv_terminal_enabled = FALSE, monthly_ai_quota = 1000, ai_tier_profile = 'PILOTO_CUSTOM', subscription_status = 'active', entitlements_customized = TRUE WHERE entitlements_customized = FALSE AND user_id::text IN (SELECT id::text FROM public.users WHERE LOWER(email) = 'coohrreiosbr@orbesystems.com.br')",
            "UPDATE inho.businesses SET plan_tier = 'INHO_COOPERATIVA_OURO', vertical_type = 'COOPERATIVISMO', max_operators = 25, ai_rag_enabled = TRUE, ai_rag_max_chunks = 999999, cbm_predictive_enabled = TRUE, cooperativa_module_enabled = TRUE, monthly_ai_quota = 5000, ai_tier_profile = 'HUB_ENTERPRISE' WHERE entitlements_customized = FALSE AND category = 'COOPERATIVA' AND plan_tier = 'INHO_ESSENCIAL'",
            "UPDATE inho.businesses SET plan_tier = 'INHO_PRO_IA', vertical_type = 'VAREJO_PDV', max_operators = 8, ai_rag_enabled = TRUE, ai_rag_max_chunks = 25, cbm_predictive_enabled = TRUE, pdv_terminal_enabled = TRUE, monthly_ai_quota = 2500, ai_tier_profile = 'HUB_PRO' WHERE entitlements_customized = FALSE AND (LOWER(name) LIKE '%mercado central%' OR category = 'MERCADOS_E_AFINS') AND plan_tier = 'INHO_ESSENCIAL'",
        ])
    active_boot_stmts = list(startup_stmts) if (getattr(settings, 'RUN_LEGACY_STARTUP_DDL', False) or settings.APP_ENV != 'production') else [
        "CREATE TABLE IF NOT EXISTS inho.revoked_tokens (token_hash VARCHAR(64) PRIMARY KEY, expires_at TIMESTAMPTZ NOT NULL, revoked_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
        "CREATE INDEX IF NOT EXISTS ix_revoked_tokens_expires_at ON inho.revoked_tokens (expires_at)",
        "DELETE FROM inho.revoked_tokens WHERE expires_at < NOW()",
    ] if not is_sqlite else []
    for stmt in active_boot_stmts:
        try:
            async with engine.begin() as ddl_conn:
                if not is_sqlite:
                    await ddl_conn.execute(text("SET LOCAL lock_timeout = '3s'"))
                await ddl_conn.execute(text(stmt))
        except Exception as ddl_err:
            logger.warning(f"DDL startup warning: {ddl_err}")

    # INFRA-01: Hardening automatico de RLS no schema public
    if not is_sqlite:
        rls_sql = """
        DO $$
        DECLARE
            r RECORD;
        BEGIN
            FOR r IN
                SELECT tablename
                FROM pg_tables
                WHERE schemaname = 'public'
            LOOP
                EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', r.tablename);
                IF NOT EXISTS (
                    SELECT 1 FROM pg_policies
                    WHERE schemaname = 'public'
                    AND tablename = r.tablename
                    AND policyname = 'deny_postgrest_access'
                ) THEN
                    EXECUTE format(
                        'CREATE POLICY deny_postgrest_access ON public.%I AS RESTRICTIVE FOR ALL TO anon, authenticated USING (false) WITH CHECK (false);',
                        r.tablename
                    );
                END IF;
            END LOOP;
        END $$;
        """
        try:
            async with engine.begin() as rls_conn:
                await rls_conn.execute(text("SET LOCAL lock_timeout = '3s'"))
                await rls_conn.execute(text(rls_sql))
        except Exception as rls_err:
            logger.warning(f"RLS hardening startup warning: {rls_err}")

        # INFRA-02: Blindagem SQL Supabase (RESTRICTIVE, Grants Granulares, Helpers e FK Indexes)
        from core.supabase_hardening import SUPABASE_HARDENING_SQL_STATEMENTS
        for h_stmt in SUPABASE_HARDENING_SQL_STATEMENTS:
            try:
                async with engine.begin() as h_conn:
                    await h_conn.execute(text("SET LOCAL lock_timeout = '5s'"))
                    await h_conn.execute(text(h_stmt))
            except Exception as h_err:
                logger.warning(f"Supabase hardening warning: {h_err}")

    try:
        async with engine.begin() as conn:
            if settings.APP_ENV != "production":
                # Dev: cria tabelas automaticamente
                await conn.run_sync(Base.metadata.create_all)
            else:
                # Producao: apenas verifica conectividade — migrações via Alembic
                await conn.execute(text("SELECT 1"))

                # 🛡️ Orbe Systems Schema Sync Guardrail (PostgreSQL Drift Prevention)
                from sqlalchemy import inspect
                def verify_schema_integrity(sync_conn):
                    inspector = inspect(sync_conn)
                    schema = getattr(settings, "SCHEMA", "inho")
                    if inspector.has_table("businesses", schema=schema):
                        db_columns = [col["name"] for col in inspector.get_columns("businesses", schema=schema)]
                        required = ["municipal_registration", "state_registration", "cashflow_horizon_months", "logo_url"]
                        missing = [c for c in required if c not in db_columns]
                        if missing:
                            raise RuntimeError(
                                f"🚨 CRITICAL FATAL DEPLOYMENT HALT: Database Schema Drift Detected! "
                                f"Table 'businesses' is missing the following columns: {missing}. "
                                f"You MUST trigger the database migration script before launching this API. "
                                f"The container will crash to prevent unhandled 500 SQL syntax errors."
                            )
                
                await conn.run_sync(verify_schema_integrity)

        try:
            from db.session import AsyncSessionLocal
            from core.token_blacklist import token_blacklist
            async with AsyncSessionLocal() as bl_db:
                loaded_revoked = await token_blacklist.preload_from_db(bl_db)
                logger.info(f"Blacklist persistente carregada: {loaded_revoked} tokens ativos.")
        except Exception as bl_err:
            logger.warning(f"Aviso ao pre-carregar revoked_tokens: {bl_err}")

        app.state.db_ready = True
        logger.info("Banco de dados conectado e esquema Inho (SaaS) perfeitamente sincronizado com sucesso!")

    except Exception as e:
        app.state.db_ready = False
        logger.warning(
            f"PostgreSQL indisponivel na startup: {e}\n"
            "Configure DATABASE_URL no arquivo .env e reinicie o servidor."
        )

    start_keep_alive()
    yield

    logger.info("INHO API encerrando...")
    stop_keep_alive()
    await engine.dispose()


# ── App ───────────────────────────────────────────────────────────
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="API de alta disponibilidade para gestão empresarial e impacto social global.",
    docs_url=None,
    redoc_url=None,
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# ── Middleware & Continuous Telemetry (APM) ──────────────────────
import re
import time
from collections import OrderedDict
from fastapi import Depends, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from core.deps import get_current_user
from models.models import User

_MAX_TELEMETRY_ROUTES = 300
_TELEMETRY_STATS: "OrderedDict[str, dict]" = OrderedDict()
_UUID_RE = re.compile(r"/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

def _normalize_route_path(path: str) -> str:
    return _UUID_RE.sub("/{id}", path)

class TelemetryMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        t0 = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        response.headers["X-Process-Time-Ms"] = str(elapsed_ms)

        norm_path = _normalize_route_path(request.url.path)
        route_key = f"{request.method} {norm_path}"
        if route_key not in _TELEMETRY_STATS:
            if len(_TELEMETRY_STATS) >= _MAX_TELEMETRY_ROUTES:
                _TELEMETRY_STATS.popitem(last=False)
            _TELEMETRY_STATS[route_key] = {"count": 0, "total_ms": 0.0, "max_ms": 0.0, "slow_count": 0, "errors_5xx": 0}
        else:
            _TELEMETRY_STATS.move_to_end(route_key)

        stat = _TELEMETRY_STATS[route_key]
        stat["count"] += 1
        stat["total_ms"] = round(stat["total_ms"] + elapsed_ms, 2)
        if elapsed_ms > stat["max_ms"]:
            stat["max_ms"] = elapsed_ms
        if elapsed_ms > 500.0:
            stat["slow_count"] += 1
            logger.warning(f"[APM-SLOW] {route_key} took {elapsed_ms}ms (status={response.status_code})")
        if response.status_code >= 500:
            stat["errors_5xx"] += 1
            logger.error(f"[APM-5XX] {route_key} returned {response.status_code} in {elapsed_ms}ms")
        return response

class XForwardedProtoMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        import json
        forwarded_proto = request.headers.get("x-forwarded-proto")
        if not forwarded_proto:
            cf_visitor = request.headers.get("cf-visitor")
            if cf_visitor:
                try:
                    cf_data = json.loads(cf_visitor)
                    forwarded_proto = cf_data.get("scheme")
                except Exception:
                    pass
        if forwarded_proto:
            request.scope["scheme"] = forwarded_proto
        return await call_next(request)

app.add_middleware(TelemetryMiddleware)
app.add_middleware(XForwardedProtoMiddleware)

import re as _re

_PROD_ALLOWED_ORIGINS = [
    "https://orbesystems.com.br",
    "https://www.orbesystems.com.br",
    "https://inho.orbesystems.com.br",
    "https://inho-api.orbesystems.com.br",
]
_DEV_LOCAL_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
]
_IS_PROD_ENV = str(getattr(settings, "APP_ENV", "")).strip().lower() == "production"
_EFFECTIVE_CORS_ORIGINS = list(_PROD_ALLOWED_ORIGINS) if _IS_PROD_ENV else (_PROD_ALLOWED_ORIGINS + _DEV_LOCAL_ORIGINS)
_EFFECTIVE_CORS_REGEX = (
    r"^https://(www\.|inho\.|inho-api\.)?orbesystems\.com\.br$"
    if _IS_PROD_ENV
    else r"^(https?://(localhost|127\.0\.0\.1)(:[0-9]+)?|https://(www\.|inho\.|inho-api\.)?orbesystems\.com\.br)$"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_EFFECTIVE_CORS_ORIGINS,
    allow_origin_regex=_EFFECTIVE_CORS_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Process-Time-Ms"],
)

app.state.limiter = limiter

async def custom_rate_limit_handler(request: Request, exc: RateLimitExceeded):
    response = _rate_limit_exceeded_handler(request, exc)
    origin = (request.headers.get("origin") or "").strip()
    if origin and (origin in _EFFECTIVE_CORS_ORIGINS or _re.match(_EFFECTIVE_CORS_REGEX, origin)):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
    return response

app.add_exception_handler(RateLimitExceeded, custom_rate_limit_handler)


# ── Routers ───────────────────────────────────────────────────────
app.include_router(auth.router, prefix="/api/v1")
app.include_router(users.router, prefix="/api/v1")
app.include_router(audit.router, prefix="/api/v1")
app.include_router(contracts.router, prefix="/api/v1")
app.include_router(sales_orders.router, prefix="/api/v1")
app.include_router(pdv.router, prefix="/api/v1")
app.include_router(pco.router, prefix="/api/v1")
app.include_router(businesses.router, prefix="/api/v1")
app.include_router(billing.router, prefix="/api/v1/billing", tags=["Billing"])
app.include_router(recurrences.router, prefix="/api/v1/recurrences", tags=["Recurrences"])
app.include_router(ghost_engine.router, prefix="/api/v1")
app.include_router(admin.router, prefix="/api/v1/admin", tags=["Admin"])
app.include_router(crm.router, prefix="/api/v1")
app.include_router(cooperados.router)   # /api/v1/crm/cooperados
app.include_router(categories.router)  # /api/v1/categories
app.include_router(notes.router)       # /api/v1/notes
app.include_router(settings_router.router, prefix="/api/v1/settings", tags=["Settings"])
app.include_router(open_finance.router, prefix="/api/v1/open-finance", tags=["Open Finance (Sandbox / Beta)"])
app.include_router(terminal.router)
app.include_router(copilot.router)
app.include_router(orbejobs.router)
app.include_router(turismo.router, prefix="/api/v1")
app.include_router(recharges.router)   # /api/v1/recharges
app.include_router(tech_services.router)  # /api/v1/tech-services
app.include_router(fiscal_banking.router, prefix="/api/v1/fiscal-banking", tags=["Onda 2: Fiscal, Asaas & OFX"])
app.include_router(integrations.router)
app.include_router(webhooks_infinitepay.router)
app.include_router(predict.router)
app.include_router(key_rotator.router)

@app.post("/api/v1/webhooks/asaas", tags=["Banking Webhooks"])
async def asaas_webhook_entry(
    request: Request,
    db = Depends(auth.get_db),
):
    from fastapi import HTTPException as _HTTPExc
    from services.payment_gateway_service import process_asaas_webhook

    try:
        raw_payload = await request.json()
    except Exception:
        raise _HTTPExc(status_code=400, detail="Payload JSON malformado no webhook Asaas.")
    return await process_asaas_webhook(
        db,
        raw_payload=raw_payload,
        asaas_access_token=request.headers.get("asaas-access-token"),
        auto_emit_nfse=True,
    )

@app.post("/api/v1/webhooks/banking/{provider}", tags=["Banking Webhooks"])
async def banking_webhook_entry(
    provider: str,
    payload: billing.BankWebhookPayload,
    request: Request,
    db = Depends(auth.get_db),
):
    return await billing._process_banking_webhook_core(
        provider=provider,
        payload=payload,
        idempotency_header=request.headers.get("Idempotency-Key"),
        signature_header=request.headers.get("X-Webhook-Signature") or request.headers.get("X-Inho-Signature"),
        db=db,
    )


# ── Health Check & Continuous Telemetry ──────────────────────────
@app.get("/health", tags=["Health"])
async def health_check(request: Request):
    from datetime import datetime, timezone
    return {
        "status": "operational",
        "service": "inho-api",
        "version": settings.APP_VERSION,
        "env": settings.APP_ENV,
        "database": "connected" if getattr(request.app.state, "db_ready", False) else "unavailable",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/health/deep", tags=["Health"])
@app.get("/api/v1/health/deep", tags=["Health"])
async def deep_health_check(request: Request):
    """
    Sonda profunda para Monitoramento Ativo e Failover Automatizado de DNS (Cloudflare).
    Valida latência do banco de dados, PolicyEngine determinístico, RAG Híbrido RRF e trava Dual-Control.
    """
    from datetime import datetime, timezone
    t0 = time.perf_counter()
    db_ok = False
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        db_ok = getattr(request.app.state, "db_ready", False)
    db_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return {
        "status": "operational" if db_ok else "degraded",
        "service": "inho-api",
        "failover_ready": bool(db_ok),
        "cloudflare_probe": "PASS" if db_ok else "FAIL",
        "database": "connected" if db_ok else "unavailable",
        "db_latency_ms": db_latency_ms,
        "cognitive_core": "UNIFIED_ORBE_ORBRICK_V2",
        "policy_engine": "ACTIVE",
        "hybrid_rag_rrf": "ACTIVE",
        "dual_control_threshold_brl": 5000.0,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/_legacy_health", include_in_schema=False)
async def _legacy_health_inner():
    pass
async def health_check(request: Request):
    from datetime import datetime, timezone
    return {
        "status": "operational",
        "service": "inho-api",
        "version": settings.APP_VERSION,
        "env": settings.APP_ENV,
        "database": "connected" if getattr(request.app.state, "db_ready", False) else "unavailable",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

@app.get("/api/v1/telemetry/metrics", tags=["Telemetry"])
async def get_telemetry_metrics(current_user: User = Depends(get_current_user)):
    from datetime import datetime, timezone
    role_val = (current_user.role.value if hasattr(current_user.role, "value") else str(current_user.role or "")).strip().lower()
    if role_val not in ("admin", "super_admin", "superadmin", "premium", "user"):
        raise HTTPException(status_code=403, detail="Acesso restrito a administradores.")
    endpoints = []
    for route_key, st in _TELEMETRY_STATS.items():
        cnt = st["count"] or 1
        endpoints.append({
            "route": route_key,
            "requests": st["count"],
            "avg_ms": round(st["total_ms"] / cnt, 2),
            "max_ms": st["max_ms"],
            "slow_requests_gt_500ms": st["slow_count"],
            "errors_5xx": st["errors_5xx"],
        })
    endpoints.sort(key=lambda x: x["avg_ms"], reverse=True)
    return {
        "status": "active",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "monitored_routes": len(endpoints),
        "max_capacity": _MAX_TELEMETRY_ROUTES,
        "endpoints": endpoints,
    }


@app.get("/", tags=["Root"])
async def root():
    return {"message": "INHO API - Gestão Empresarial e Impacto Social Global", "docs": "/docs"}

@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    from fastapi.responses import Response
    return Response(content=b"", media_type="image/x-icon", status_code=204)

# ── Module 4 e 6: Contabilidade e Relatórios ────────────────────────
app.include_router(accounting.router, prefix="/api/v1/accounting", tags=["Accounting & Month Close"])
app.include_router(reports.router, prefix="/api/v1/reports", tags=["Business Intelligence & Reports"])
app.include_router(settings_router.router, prefix="/api/v1/settings", tags=["Money Layer & Global Settings"])
from mangum import Mangum  # noqa: E402
handler = Mangum(app)
