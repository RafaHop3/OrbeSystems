"""
Bloco 2.1 — Auditoria e Saneamento Seguro (DRY-RUN por padrão) do Quadro Social da COOHRREIOS BR.
NUNCA altera registros sem `--apply` explícito (após conferência com a Luiza).
Detecta: sócios sem conta marcados como 756/Sicoob, telefones gravados no campo label e contas repetidas.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
from collections import Counter

from sqlalchemy import select

from db.session import AsyncSessionLocal
from models.models import Business, Cooperado


async def run(apply_changes: bool, tenant_filter: str) -> None:
    async with AsyncSessionLocal() as db:
        biz = (
            await db.execute(select(Business).where(Business.name.ilike(f"%{tenant_filter}%")))
        ).scalars().first()
        if not biz:
            print(f"Nenhum tenant encontrado para filtro '{tenant_filter}'.")
            return
        coops = (await db.execute(select(Cooperado).where(Cooperado.business_id == biz.id))).scalars().all()
        acc_counter = Counter((c.bank_agency or "", c.bank_account or "") for c in coops if c.bank_account)
        fixes = 0
        for c in coops:
            reasons = []
            # 1) Sócio sem agência e sem conta, mas marcado com padrão viciado 756/Sicoob
            if (c.bank_code == "756" or (c.bank_name or "").lower() == "sicoob") and not (c.bank_agency or "").strip() and not (c.bank_account or "").strip():
                reasons.append("remover_756_sem_conta")
                if apply_changes:
                    c.bank_code = None
                    c.bank_name = None
                    c.bank_accounts_json = "[]"
            # 2) Telefone digitado no rótulo (label)
            try:
                phones = json.loads(c.phones_json or "[]")
            except Exception:
                phones = []
            mutated_ph = False
            for p in phones:
                lbl = str(p.get("label") or "")
                if len(re.sub(r"\D", "", lbl)) >= 8:
                    reasons.append("telefone_no_rotulo")
                    if apply_changes:
                        p["label"] = None
                        mutated_ph = True
            if apply_changes and mutated_ph:
                c.phones_json = json.dumps(phones, ensure_ascii=False)
            # 3) Conta bancária repetida entre múltiplos sócios (apenas relatório para revisão humana)
            if c.bank_account and acc_counter[(c.bank_agency or "", c.bank_account or "")] > 1:
                reasons.append(f"conta_repetida({c.bank_agency}/{c.bank_account})")
            if reasons:
                fixes += 1
                print(f"[{'APPLY' if apply_changes else 'DRY-RUN'}] {c.name} ({c.document}): {', '.join(reasons)}")
        if apply_changes:
            await db.commit()
        print(f"Total de fichas sinalizadas em '{biz.name}': {fixes} (apply={apply_changes}).")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tenant", default="COOHRREIOS")
    ap.add_argument("--apply", action="store_true", help="Aplica correções automáticas seguras após aval da Luiza.")
    args = ap.parse_args()
    asyncio.run(run(args.apply, args.tenant))
