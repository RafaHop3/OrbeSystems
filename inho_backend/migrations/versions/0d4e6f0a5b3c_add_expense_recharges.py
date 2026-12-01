"""add_expense_recharges (Cobrança de Despesas Repassáveis com Rateio e Vínculo de NF)

Revision ID: 0d4e6f0a5b3c
Revises: 0c3d5e9f4a2b
Create Date: 2026-12-01 18:40:00.000000
"""
from typing import Sequence, Union
from alembic import op


revision: str = "0d4e6f0a5b3c"
down_revision: Union[str, Sequence[str], None] = "0c3d5e9f4a2b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DDL_UPGRADE = [
    "CREATE TABLE IF NOT EXISTS inho.expense_recharges (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, crm_contact_id UUID NOT NULL REFERENCES inho.crm_contacts(id) ON DELETE RESTRICT, title VARCHAR(255) NOT NULL, notes TEXT, status VARCHAR(30) NOT NULL DEFAULT 'AWAITING_INVOICE', total_amount NUMERIC(20,8) NOT NULL DEFAULT 0, due_date TIMESTAMPTZ NOT NULL, competence_date TIMESTAMPTZ, nf_number VARCHAR(60), nf_key VARCHAR(44), nf_tomador_cnpj VARCHAR(20), nf_amount NUMERIC(20,8), nf_issued_at TIMESTAMPTZ, nf_file_url TEXT, billing_invoice_id UUID, created_by_id VARCHAR(36), created_by_name VARCHAR(255), released_by_name VARCHAR(255), released_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
    "CREATE TABLE IF NOT EXISTS inho.expense_recharge_items (id UUID PRIMARY KEY, business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE, recharge_id UUID NOT NULL REFERENCES inho.expense_recharges(id) ON DELETE CASCADE, description VARCHAR(255) NOT NULL, supplier_name VARCHAR(255), origin_amount NUMERIC(20,8) NOT NULL, share_mode VARCHAR(10) NOT NULL DEFAULT 'PERCENT', share_value NUMERIC(20,8) NOT NULL, charged_amount NUMERIC(20,8) NOT NULL, proof_filename VARCHAR(500), proof_file_url TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
    "CREATE INDEX IF NOT EXISTS ix_expense_recharges_business_status ON inho.expense_recharges (business_id, status)",
    "CREATE INDEX IF NOT EXISTS ix_expense_recharges_contact ON inho.expense_recharges (crm_contact_id)",
    "CREATE INDEX IF NOT EXISTS ix_expense_recharge_items_recharge ON inho.expense_recharge_items (recharge_id)",
    "CREATE INDEX IF NOT EXISTS ix_expense_recharge_items_business ON inho.expense_recharge_items (business_id)",
    "ALTER TABLE inho.expense_recharges ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE inho.expense_recharge_items ENABLE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS tenant_isolation_expense_recharges ON inho.expense_recharges",
    "CREATE POLICY tenant_isolation_expense_recharges ON inho.expense_recharges FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id))",
    "DROP POLICY IF EXISTS tenant_isolation_expense_recharge_items ON inho.expense_recharge_items",
    "CREATE POLICY tenant_isolation_expense_recharge_items ON inho.expense_recharge_items FOR ALL TO authenticated USING (inho.can_access_business(business_id)) WITH CHECK (inho.can_access_business(business_id))",
]


def upgrade() -> None:
    for stmt in _DDL_UPGRADE:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS inho.expense_recharge_items")
    op.execute("DROP TABLE IF EXISTS inho.expense_recharges")
