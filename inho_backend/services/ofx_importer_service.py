"""
INHO – Importador Gratuito de Extratos .OFX e .CSV (Onda 2 — Custo R$ 0)
Compatível com Sicoob (756), Sicredi (748), Cora (403), Banco Inter (077), BB, Itaú, Bradesco e Nubank:
- Parser híbrido SGML OFX 1.x (tags não fechadas) e XML OFX 2.x + CSV brasileiro (`;` / `,`, `1.234,56`);
- Deduplicação atômica no banco via `INSERT ... ON CONFLICT (business_id, fitid_hash) DO NOTHING`;
- Conciliação automática opcional com faturas `PENDING`/`OVERDUE` do mesmo `business_id`.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.models import BankStatementOfx, BillingInvoice, BillingStatus


def _decode_statement_bytes(raw_bytes: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("latin-1", errors="replace")


def _parse_amount(raw_val: str) -> Decimal:
    s = (raw_val or "").strip()
    s = re.sub(r"[R$\s]", "", s)
    if not s:
        raise ValueError("Valor vazio")
    if "," in s and "." in s:
        # Formato 1.234,56 vs 1,234.56
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    return Decimal(s).quantize(Decimal("0.01"))


def _parse_ofx_datetime(raw_dt: str) -> datetime:
    digits = re.sub(r"\D", "", (raw_dt or "").split("[")[0])
    if len(digits) >= 14:
        return datetime.strptime(digits[:14], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    if len(digits) >= 8:
        return datetime.strptime(digits[:8], "%Y%m%d").replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def _parse_csv_datetime(raw_dt: str) -> datetime:
    s = (raw_dt or "").strip()
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return _parse_ofx_datetime(s)


def _extract_ofx_tag(block: str, tag: str) -> Optional[str]:
    pattern = rf"<{tag}>\s*([^<\r\n]+)"
    m = re.search(pattern, block, flags=re.IGNORECASE)
    return m.group(1).strip() if m else None


def parse_ofx_content(text: str, default_bank_code: str = "GENERIC") -> tuple[str, Optional[str], list[dict]]:
    """Extrai banco, conta e lista de transações de arquivos OFX 1.x (SGML) e OFX 2.x (XML)."""
    bank_id = _extract_ofx_tag(text, "BANKID") or default_bank_code or "GENERIC"
    acct_id = _extract_ofx_tag(text, "ACCTID")

    # Captura blocos <STMTTRN> com ou sem </STMTTRN>
    blocks = re.findall(r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|(?=</BANKTRANLIST>)|$)", text, flags=re.IGNORECASE | re.DOTALL)
    entries: list[dict] = []
    for idx, blk in enumerate(blocks):
        raw_amt = _extract_ofx_tag(blk, "TRNAMT")
        if not raw_amt:
            continue
        try:
            amt = _parse_amount(raw_amt)
        except (ValueError, InvalidOperation):
            continue

        dt_posted = _parse_ofx_datetime(_extract_ofx_tag(blk, "DTPOSTED") or "")
        fitid = _extract_ofx_tag(blk, "FITID")
        name_part = _extract_ofx_tag(blk, "NAME") or ""
        memo_part = _extract_ofx_tag(blk, "MEMO") or ""
        memo = " - ".join([p for p in (name_part, memo_part) if p]).strip() or None
        trn_type = (_extract_ofx_tag(blk, "TRNTYPE") or "").upper()
        tx_type = "CREDIT" if (amt > 0 and trn_type != "DEBIT") else "DEBIT"

        if not fitid:
            # Fallback determinístico caso o banco omita FITID
            fitid = f"SYNTH-{dt_posted.strftime('%Y%m%d')}-{amt}-{memo or idx}"

        entries.append(
            {
                "fitid": fitid[:160],
                "posted_at": dt_posted,
                "amount": abs(amt),
                "signed_amount": amt,
                "tx_type": tx_type,
                "memo": memo,
            }
        )
    return bank_id[:30].upper(), (acct_id[:80] if acct_id else None), entries


def parse_csv_content(text: str, default_bank_code: str = "GENERIC") -> tuple[str, Optional[str], list[dict]]:
    """Extrai transações de arquivos .CSV bancários brasileiros (`;` ou `,`)."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return default_bank_code.upper(), None, []

    sample = "\n".join(lines[:5])
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="Cabeçalho CSV não identificado.")

    norm_map = {fn.strip().lower(): fn for fn in reader.fieldnames if fn}

    def _pick(*candidates: str) -> Optional[str]:
        for c in candidates:
            for k, orig in norm_map.items():
                if c == k or c in k:
                    return orig
        return None

    col_date = _pick("data", "date", "dt", "lancamento", "lançamento")
    col_amount = _pick("valor", "amount", "quantia", "value")
    col_memo = _pick("descri", "hist", "memo", "detalhe", "nome", "favorecido")
    col_id = _pick("identificador", "fitid", "id_transacao", "id", "documento", "protocolo")
    col_type = _pick("tipo", "type", "natureza", "dc")

    if not col_date or not col_amount:
        raise HTTPException(
            status_code=400,
            detail="O CSV deve conter ao menos colunas de Data e Valor (ex: data;valor;descricao;identificador).",
        )

    entries: list[dict] = []
    for idx, row in enumerate(reader):
        raw_amt = (row.get(col_amount) or "").strip()
        if not raw_amt:
            continue
        try:
            signed_amt = _parse_amount(raw_amt)
        except (ValueError, InvalidOperation):
            continue

        dt_posted = _parse_csv_datetime(row.get(col_date) or "")
        memo = (row.get(col_memo) or "").strip() or None if col_memo else None
        raw_type = (row.get(col_type) or "").strip().upper() if col_type else ""
        if raw_type in ("D", "DEBIT", "DEBITO", "DÉBITO", "SAIDA", "SAÍDA"):
            tx_type = "DEBIT"
        elif raw_type in ("C", "CREDIT", "CREDITO", "CRÉDITO", "ENTRADA"):
            tx_type = "CREDIT"
        else:
            tx_type = "CREDIT" if signed_amt >= 0 else "DEBIT"

        fitid = (row.get(col_id) or "").strip() if col_id else ""
        if not fitid:
            fitid = f"CSV-{dt_posted.strftime('%Y%m%d')}-{signed_amt}-{memo or idx}"

        entries.append(
            {
                "fitid": fitid[:160],
                "posted_at": dt_posted,
                "amount": abs(signed_amt),
                "signed_amount": signed_amt,
                "tx_type": tx_type,
                "memo": memo,
            }
        )
    return (default_bank_code or "GENERIC")[:30].upper(), None, entries


async def import_bank_statement_file(
    db: AsyncSession,
    *,
    business_id: str,
    filename: str,
    raw_bytes: bytes,
    bank_code: str = "GENERIC",
    auto_reconcile: bool = True,
) -> dict:
    """
    Importa arquivo `.OFX` ou `.CSV` usando `INSERT ... ON CONFLICT DO NOTHING` pelo `(business_id, fitid_hash)`.
    Retorna contagem exata de novos lançamentos, duplicados ignorados e faturas conciliadas.
    """
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Arquivo de extrato vazio.")

    content = _decode_statement_bytes(raw_bytes)
    fname_lower = (filename or "").lower()
    is_ofx = fname_lower.endswith(".ofx") or "<OFX" in content.upper() or "<STMTTRN>" in content.upper()
    source_format = "OFX" if is_ofx else "CSV"

    if is_ofx:
        detected_bank, acct_ref, parsed_entries = parse_ofx_content(content, default_bank_code=bank_code)
    else:
        detected_bank, acct_ref, parsed_entries = parse_csv_content(content, default_bank_code=bank_code)

    effective_bank = (bank_code if bank_code and bank_code.upper() != "GENERIC" else detected_bank).upper()[:30]

    if not parsed_entries:
        return {
            "source_format": source_format,
            "bank_code": effective_bank,
            "total_parsed": 0,
            "imported_count": 0,
            "skipped_duplicates": 0,
            "reconciled_invoices_count": 0,
            "reconciled_invoice_ids": [],
        }

    dialect_name = str(db.bind.dialect.name if db.bind is not None else "").lower()
    if not dialect_name:
        import os

        dialect_name = "sqlite" if os.environ.get("DATABASE_URL", "").startswith("sqlite") else "postgresql"

    if "sqlite" in dialect_name:
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
    else:
        from sqlalchemy.dialects.postgresql import insert as dialect_insert

    imported_count = 0
    skipped_duplicates = 0
    inserted_credit_rows: list[tuple[str, Decimal, Optional[str]]] = []
    seen_in_file: set[str] = set()
    now_utc = datetime.now(timezone.utc)

    for entry in parsed_entries:
        hash_seed = f"{business_id}:{effective_bank}:{entry['fitid']}"
        fitid_hash = hashlib.sha256(hash_seed.encode("utf-8")).hexdigest()

        if fitid_hash in seen_in_file:
            skipped_duplicates += 1
            continue
        seen_in_file.add(fitid_hash)

        row_id = str(uuid.uuid4())
        stmt = (
            dialect_insert(BankStatementOfx)
            .values(
                id=row_id,
                business_id=str(business_id),
                bank_code=effective_bank,
                account_ref=acct_ref,
                source_format=source_format,
                fitid=entry["fitid"],
                fitid_hash=fitid_hash,
                posted_at=entry["posted_at"],
                amount=entry["amount"],
                tx_type=entry["tx_type"],
                memo=entry["memo"],
                reconciled=False,
                created_at=now_utc,
            )
            .on_conflict_do_nothing(index_elements=["business_id", "fitid_hash"])
        )
        res = await db.execute(stmt)
        if (res.rowcount or 0) > 0:
            imported_count += 1
            if entry["tx_type"] == "CREDIT":
                inserted_credit_rows.append((row_id, entry["amount"], entry["memo"]))
        else:
            skipped_duplicates += 1

    reconciled_invoice_ids: list[str] = []
    if auto_reconcile and inserted_credit_rows:
        open_invoices = list(
            (
                await db.execute(
                    select(BillingInvoice)
                    .where(
                        BillingInvoice.business_id == str(business_id),
                        BillingInvoice.status.in_([BillingStatus.PENDING, BillingStatus.OVERDUE]),
                    )
                    .order_by(BillingInvoice.due_date.asc())
                )
            )
            .scalars()
            .all()
        )
        used_inv_ids: set[str] = set()
        for stmt_row_id, credit_amt, memo in inserted_credit_rows:
            memo_low = (memo or "").lower()
            matched_inv: Optional[BillingInvoice] = None
            for inv in open_invoices:
                if str(inv.id) in used_inv_ids:
                    continue
                inv_amt = Decimal(str(inv.amount)).quantize(Decimal("0.01"))
                if inv_amt == credit_amt:
                    matched_inv = inv
                    # Prioriza match que também mencione o nome do sacado ou prefixo do ID no histórico
                    if (inv.customer_name and inv.customer_name.lower().split()[0] in memo_low) or (
                        str(inv.id)[:8].lower() in memo_low
                    ):
                        break
            if matched_inv is not None:
                used_inv_ids.add(str(matched_inv.id))
                matched_inv.status = BillingStatus.PAID
                matched_inv.remaining_balance = Decimal("0.0")
                matched_inv.updated_by_name = f"Conciliação Automática {source_format} ({effective_bank})"
                stmt_obj = (
                    await db.execute(select(BankStatementOfx).where(BankStatementOfx.id == stmt_row_id))
                ).scalar_one_or_none()
                if stmt_obj is not None:
                    stmt_obj.matched_invoice_id = str(matched_inv.id)
                    stmt_obj.reconciled = True
                reconciled_invoice_ids.append(str(matched_inv.id))

    await db.commit()
    return {
        "source_format": source_format,
        "bank_code": effective_bank,
        "account_ref": acct_ref,
        "total_parsed": len(parsed_entries),
        "imported_count": imported_count,
        "skipped_duplicates": skipped_duplicates,
        "reconciled_invoices_count": len(reconciled_invoice_ids),
        "reconciled_invoice_ids": reconciled_invoice_ids,
    }
