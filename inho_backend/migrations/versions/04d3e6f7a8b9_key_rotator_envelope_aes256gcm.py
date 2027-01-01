"""key_rotator_envelope_aes256gcm (Manual 59: Rotacionador Multi-Tenant v1 Uso Interno + Envelope AES-256-GCM + RLS v2)

Revision ID: 04d3e6f7a8b9
Revises: 03c2d5e6f7a8
Create Date: 2026-12-17 19:33:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "04d3e6f7a8b9"
down_revision: Union[str, Sequence[str], None] = "03c2d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_PG_STMTS = [
    # Saneamento idempotente de nomes exatamente duplicados em public.users (Bloco 2.2)
    """
    UPDATE public.users
    SET full_name = left(btrim(full_name), length(btrim(full_name)) / 2)
    WHERE full_name IS NOT NULL
      AND length(btrim(full_name)) >= 6
      AND length(btrim(full_name)) % 2 = 0
      AND left(btrim(full_name), length(btrim(full_name)) / 2) = right(btrim(full_name), length(btrim(full_name)) / 2);
    """,
    """
    CREATE TABLE IF NOT EXISTS inho.managed_api_credentials (
        id UUID PRIMARY KEY,
        business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE,
        provider VARCHAR(40) NOT NULL,
        slot_label VARCHAR(80) NOT NULL DEFAULT 'primary',
        wrapped_dek TEXT NOT NULL,
        nonce_b64 VARCHAR(48) NOT NULL,
        ciphertext_b64 TEXT NOT NULL,
        key_fingerprint VARCHAR(24) NOT NULL,
        terms_accepted_version VARCHAR(30) NOT NULL,
        terms_accepted_at TIMESTAMPTZ NOT NULL,
        kill_switch_paused BOOLEAN NOT NULL DEFAULT FALSE,
        pipeline_stage VARCHAR(30) NOT NULL DEFAULT 'VERIFIED',
        rotation_generation INTEGER NOT NULL DEFAULT 1,
        last_rotated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_managed_api_cred_biz_prov_slot UNIQUE (business_id, provider, slot_label)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_managed_api_credentials_business_id ON inho.managed_api_credentials (business_id)",
    """
    CREATE TABLE IF NOT EXISTS inho.key_rotation_otps (
        id UUID PRIMARY KEY,
        business_id UUID NOT NULL REFERENCES inho.businesses(id) ON DELETE CASCADE,
        user_id VARCHAR(36) NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
        otp_hash VARCHAR(64) NOT NULL,
        expires_at TIMESTAMPTZ NOT NULL,
        consumed_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_key_rotation_otps_business_id ON inho.key_rotation_otps (business_id)",
    """
    DO $$
    DECLARE t TEXT;
    BEGIN
        FOREACH t IN ARRAY ARRAY['managed_api_credentials', 'key_rotation_otps']
        LOOP
            EXECUTE format('ALTER TABLE inho.%I ENABLE ROW LEVEL SECURITY;', t);
            EXECUTE format('REVOKE ALL ON TABLE inho.%I FROM anon;', t);
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                EXECUTE format('REVOKE ALL ON TABLE inho.%I FROM authenticated;', t);
                IF NOT EXISTS (
                    SELECT 1 FROM pg_policies WHERE schemaname = 'inho' AND tablename = t AND policyname = 'kr_restrictive_rls'
                ) THEN
                    EXECUTE format(
                        'CREATE POLICY kr_restrictive_rls ON inho.%I AS RESTRICTIVE FOR ALL TO authenticated USING (business_id = NULLIF(current_setting(''app.current_business_id'', true), '''')::uuid) WITH CHECK (business_id = NULLIF(current_setting(''app.current_business_id'', true), '''')::uuid);',
                        t
                    );
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM pg_policies WHERE schemaname = 'inho' AND tablename = t AND policyname = 'kr_permissive_rls'
                ) THEN
                    EXECUTE format(
                        'CREATE POLICY kr_permissive_rls ON inho.%I AS PERMISSIVE FOR ALL TO authenticated USING (business_id = NULLIF(current_setting(''app.current_business_id'', true), '''')::uuid) WITH CHECK (business_id = NULLIF(current_setting(''app.current_business_id'', true), '''')::uuid);',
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
    if str(bind.dialect.name).lower() == "sqlite":
        op.execute(
            "CREATE TABLE IF NOT EXISTS managed_api_credentials ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36) NOT NULL, provider VARCHAR(40) NOT NULL, "
            "slot_label VARCHAR(80) NOT NULL DEFAULT 'primary', wrapped_dek TEXT NOT NULL, "
            "nonce_b64 VARCHAR(48) NOT NULL, ciphertext_b64 TEXT NOT NULL, key_fingerprint VARCHAR(24) NOT NULL, "
            "terms_accepted_version VARCHAR(30) NOT NULL, terms_accepted_at TIMESTAMP NOT NULL, "
            "kill_switch_paused BOOLEAN NOT NULL DEFAULT 0, pipeline_stage VARCHAR(30) NOT NULL DEFAULT 'VERIFIED', "
            "rotation_generation INTEGER NOT NULL DEFAULT 1, last_rotated_at TIMESTAMP NOT NULL, created_at TIMESTAMP NOT NULL, "
            "UNIQUE (business_id, provider, slot_label))"
        )
        op.execute(
            "CREATE TABLE IF NOT EXISTS key_rotation_otps ("
            "id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36) NOT NULL, user_id VARCHAR(36) NOT NULL, "
            "otp_hash VARCHAR(64) NOT NULL, expires_at TIMESTAMP NOT NULL, consumed_at TIMESTAMP, created_at TIMESTAMP NOT NULL)"
        )
        return
    for stmt in _PG_STMTS:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    is_sqlite = str(bind.dialect.name).lower() == "sqlite"
    prefix = "" if is_sqlite else "inho."
    for tbl in ("key_rotation_otps", "managed_api_credentials"):
        op.execute(f"DROP TABLE IF EXISTS {prefix}{tbl}")
