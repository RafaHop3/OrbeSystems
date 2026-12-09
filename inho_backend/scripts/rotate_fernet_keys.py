"""
INHO – MultiFernet Key Rotation & Decoupling Utility (Manual 51)
Re-criptografa todas as 8 colunas sensíveis em 6 tabelas do PostgreSQL usando
a nova chave primária de `FERNET_KEYS` (desacoplando 100% de `SECRET_KEY`).

Uso:
  FERNET_KEY_NEW="<base64_44_chars>" \
  FERNET_KEYS_LEGACY="<old_fernet_1>,<old_secret_key_1>" \
  DATABASE_URL="postgresql+asyncpg://..." \
  python -m scripts.rotate_fernet_keys
"""
import asyncio
import base64
import json
import os
import sys
from typing import List, Tuple

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


ENCRYPTED_TARGETS: List[Tuple[str, str, List[str]]] = [
    ("public.users", "id", ["otp_secret"]),
    ("inho.bank_integrations", "id", ["api_key_encrypted"]),
    ("inho.cbm_customer_profiles", "id", ["encrypted_behavioral_notes"]),
    ("inho.ai_knowledge_chunks", "id", ["encrypted_digest"]),
    ("inho.orbejobs_oauth_vault", "id", ["encrypted_access_token", "encrypted_refresh_token"]),
    ("inho.turismo_channel_configs", "id", ["encrypted_instagram_token", "encrypted_telegram_bot_token"]),
    ("inho.omnichannel_channel_configs", "id", ["encrypted_instagram_token", "encrypted_telegram_bot_token"]),
]


def _derive_fernet_key(raw: str) -> bytes:
    raw = raw.strip()
    if len(raw) == 44:
        try:
            decoded = base64.urlsafe_b64decode(raw.encode("utf-8"))
            if len(decoded) == 32:
                return raw.encode("utf-8")
        except Exception:
            pass
    key_bytes = raw.ljust(32, "0")[:32].encode("utf-8")
    return base64.urlsafe_b64encode(key_bytes)


async def run_rotation() -> dict:
    db_url = os.environ.get("DATABASE_URL", "").strip()
    new_key_raw = os.environ.get("FERNET_KEY_NEW", "").strip()
    legacy_raw = os.environ.get("FERNET_KEYS_LEGACY", "").strip()

    if not db_url:
        raise RuntimeError("DATABASE_URL não informada.")
    if not new_key_raw:
        raise RuntimeError("FERNET_KEY_NEW não informada.")

    primary_fernet = Fernet(_derive_fernet_key(new_key_raw))
    all_fernets = [primary_fernet]
    for item in legacy_raw.split(","):
        if item.strip():
            all_fernets.append(Fernet(_derive_fernet_key(item.strip())))

    mf = MultiFernet(all_fernets)
    engine = create_async_engine(db_url, connect_args={"timeout": 15} if "asyncpg" in db_url else {})

    summary = {}
    try:
        async with engine.begin() as conn:
            for table, pk_col, cols in ENCRYPTED_TARGETS:
                table_stats = {"rotated": 0, "skipped_empty": 0, "reencrypted_plain": 0}
                # Check if table exists
                schema_name, tbl_name = table.split(".", 1)
                chk = await conn.execute(
                    text(
                        "SELECT EXISTS (SELECT 1 FROM information_schema.tables "
                        "WHERE table_schema = :s AND table_name = :t)"
                    ),
                    {"s": schema_name, "t": tbl_name},
                )
                if not chk.scalar():
                    summary[table] = {"status": "table_not_found"}
                    continue

                col_select = ", ".join([pk_col] + cols)
                rows = (await conn.execute(text(f"SELECT {col_select} FROM {table}"))).fetchall()
                for row in rows:
                    pk_val = row[0]
                    updates = {}
                    for idx, col in enumerate(cols, start=1):
                        val = row[idx]
                        if not val or not str(val).strip():
                            table_stats["skipped_empty"] += 1
                            continue
                        raw_str = str(val).strip()
                        try:
                            rotated = mf.rotate(raw_str.encode("utf-8")).decode("utf-8")
                            # Validate primary key decryption explicitly
                            primary_fernet.decrypt(rotated.encode("utf-8"))
                            updates[col] = rotated
                            table_stats["rotated"] += 1
                        except InvalidToken:
                            # Value stored in plaintext or legacy non-Fernet format -> encrypt with new primary key
                            encrypted = primary_fernet.encrypt(raw_str.encode("utf-8")).decode("utf-8")
                            primary_fernet.decrypt(encrypted.encode("utf-8"))
                            updates[col] = encrypted
                            table_stats["reencrypted_plain"] += 1

                    if updates:
                        set_clause = ", ".join([f"{c} = :{c}" for c in updates.keys()])
                        params = dict(updates)
                        params["_pk"] = str(pk_val)
                        await conn.execute(
                            text(f"UPDATE {table} SET {set_clause} WHERE {pk_col}::text = :_pk"),
                            params,
                        )
                summary[table] = table_stats
    finally:
        await engine.dispose()

    return summary


if __name__ == "__main__":
    result = asyncio.run(run_rotation())
    print(json.dumps({"status": "ok", "rotated_tables": result}, indent=2))
    sys.exit(0)
