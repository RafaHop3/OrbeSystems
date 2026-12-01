"""add_project_name_and_cooperado_address

Revision ID: 0c3d5e9f4a2b
Revises: 0b2c4d8e3f1a
Create Date: 2026-12-01 08:25:00.000000
"""
from typing import Sequence, Union
from alembic import op


revision: str = "0c3d5e9f4a2b"
down_revision: Union[str, Sequence[str], None] = "0b2c4d8e3f1a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DDL_UPGRADE = [
    "ALTER TABLE inho.crm_contacts ADD COLUMN IF NOT EXISTS project_name VARCHAR(150)",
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
    "CREATE INDEX IF NOT EXISTS ix_cooperados_biz_project ON inho.cooperados (business_id, project_name)",
    "CREATE INDEX IF NOT EXISTS ix_crm_contacts_biz_project ON inho.crm_contacts (business_id, project_name)",
]


def upgrade() -> None:
    for stmt in _DDL_UPGRADE:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS inho.ix_cooperados_biz_project")
    op.execute("DROP INDEX IF EXISTS inho.ix_crm_contacts_biz_project")
    op.execute("ALTER TABLE inho.crm_contacts DROP COLUMN IF EXISTS project_name")
    for col in (
        "project_name",
        "nis",
        "matricula",
        "address",
        "street",
        "number",
        "complement",
        "neighborhood",
        "city",
        "state",
        "zip_code",
    ):
        op.execute(f"ALTER TABLE inho.cooperados DROP COLUMN IF EXISTS {col}")
