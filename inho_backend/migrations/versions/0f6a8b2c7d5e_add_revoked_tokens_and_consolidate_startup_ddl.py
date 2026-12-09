"""add_revoked_tokens_and_consolidate_startup_ddl (Manual 51: Revogação Persistente + Consolidação DDL)

Revision ID: 0f6a8b2c7d5e
Revises: 0e5f7a1b6c4d
Create Date: 2026-12-09 09:00:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "0f6a8b2c7d5e"
down_revision: Union[str, Sequence[str], None] = "0e5f7a1b6c4d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DDL_UPGRADE = [
    "CREATE TABLE IF NOT EXISTS inho.revoked_tokens (token_hash VARCHAR(64) PRIMARY KEY, expires_at TIMESTAMPTZ NOT NULL, revoked_at TIMESTAMPTZ NOT NULL DEFAULT NOW())",
    "CREATE INDEX IF NOT EXISTS ix_revoked_tokens_expires_at ON inho.revoked_tokens (expires_at)",
    "ALTER TABLE public.users ADD COLUMN IF NOT EXISTS full_name VARCHAR(255)",
    "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS bank_details TEXT",
    "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS notes TEXT",
    "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS phones_json TEXT DEFAULT '[]'",
    "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS emails_json TEXT DEFAULT '[]'",
    "ALTER TABLE inho.cooperados ADD COLUMN IF NOT EXISTS bank_accounts_json TEXT DEFAULT '[]'",
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS municipal_registration VARCHAR(100)",
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS state_registration VARCHAR(100)",
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS cashflow_horizon_months INTEGER NOT NULL DEFAULT 3",
    "ALTER TABLE inho.businesses ADD COLUMN IF NOT EXISTS logo_url TEXT",
]


def upgrade() -> None:
    bind = op.get_bind()
    is_sqlite = str(bind.dialect.name).lower() == "sqlite"
    if is_sqlite:
        op.execute(
            "CREATE TABLE IF NOT EXISTS revoked_tokens ("
            "token_hash VARCHAR(64) PRIMARY KEY, "
            "expires_at TIMESTAMP NOT NULL, "
            "revoked_at TIMESTAMP NOT NULL)"
        )
        return
    for stmt in _DDL_UPGRADE:
        op.execute(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    is_sqlite = str(bind.dialect.name).lower() == "sqlite"
    tbl = "revoked_tokens" if is_sqlite else "inho.revoked_tokens"
    op.execute(f"DROP TABLE IF EXISTS {tbl}")
