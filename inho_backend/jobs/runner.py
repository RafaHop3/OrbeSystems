"""
Batch Runner do OrBrick Predict (`jobs/runner.py`):
  - 100% Python CPU-only (anti-OOM EC2 1 GB);
  - Processa estritamente 1 `business_id` por vez (com `cbm_predictive_enabled == True`);
  - Protegido por advisory lock (`pg_try_advisory_lock`) no Postgres para nunca duplicar entre workers.
"""
from __future__ import annotations

import logging
import os
from typing import Dict

from sqlalchemy import select, text

from db.session import AsyncSessionLocal
from models.models import Business
from services.orbrick_predict import compute_business_predictions

logger = logging.getLogger("inho.predict.runner")
_PREDICT_ADVISORY_LOCK_KEY = 904817263


async def run_orbrick_predict_batch() -> Dict[str, int]:
    is_sqlite = os.environ.get("DATABASE_URL", "").startswith("sqlite")
    processed = 0
    skipped = 0
    async with AsyncSessionLocal() as lock_session:
        if not is_sqlite:
            got_lock = (
                await lock_session.execute(
                    text("SELECT pg_try_advisory_lock(:k)"), {"k": _PREDICT_ADVISORY_LOCK_KEY}
                )
            ).scalar()
            if not got_lock:
                logger.info("[OrBrick Predict] Outro worker já detém o advisory lock — pulando ciclo.")
                return {"processed": 0, "skipped_locked": 1}
        try:
            biz_ids = [
                str(r[0])
                for r in (
                    await lock_session.execute(
                        select(Business.id).where(Business.cbm_predictive_enabled == True)  # noqa: E712
                    )
                ).all()
            ]
            # 1 business_id por vez em sessão isolada para footprint mínimo de memória na EC2
            for bid in biz_ids:
                try:
                    async with AsyncSessionLocal() as tenant_db:
                        await compute_business_predictions(tenant_db, bid)
                    processed += 1
                except Exception as exc:
                    skipped += 1
                    logger.warning(f"[OrBrick Predict] Falha no tenant {bid[:8]}: {exc}")
        finally:
            if not is_sqlite:
                try:
                    await lock_session.execute(
                        text("SELECT pg_advisory_unlock(:k)"), {"k": _PREDICT_ADVISORY_LOCK_KEY}
                    )
                except Exception:
                    pass
    return {"processed": processed, "failed": skipped}
