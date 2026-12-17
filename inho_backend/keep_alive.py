"""
inho_backend/keep_alive.py — Orbe Systems Standard Keep-Alive Module
════════════════════════════════════════════════════════
Prevents Render free-tier sleep by pinging /health every 14 minutes.

ORBE SYSTEMS STANDARD PATTERN:
  - All Orbe Systems backends deployed on Render (free tier) MUST include
    this module and register it via the FastAPI lifespan context.
  - The /health endpoint MUST exist in main.py before this module is used.
  - Ping interval: 14 minutes (Render sleeps after 15 min of inactivity).
  - Uses APScheduler (AsyncIOScheduler) — non-blocking, async-safe.
  - VERCEL/SERVERLESS: Keep-alive is automatically disabled in serverless
    environments (Vercel, AWS Lambda) where background threads cannot persist.
"""

import logging
import os

logger = logging.getLogger("keep_alive")

# ── Config ────────────────────────────────────────────────────────────────────
SELF_URL = os.getenv("KEEP_ALIVE_URL", "http://localhost:8000/health")
PING_INTERVAL_MINUTES = int(os.getenv("KEEP_ALIVE_INTERVAL", "14"))

# ── Serverless guard ──────────────────────────────────────────────────────────
_IS_SERVERLESS = bool(
    os.environ.get("VERCEL") or
    os.environ.get("AWS_LAMBDA_FUNCTION_NAME") or
    os.environ.get("VERCEL_ENV")
)

# ── Lazy scheduler reference ──────────────────────────────────────────────────
_scheduler = None


async def _ping() -> None:
    """Ping the /health endpoint to prevent Render from sleeping the service."""
    try:
        import httpx
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(SELF_URL)
            if response.status_code == 200:
                logger.info(
                    f"[KeepAlive] ✅ Ping OK → {SELF_URL} | status={response.status_code}"
                )
            else:
                logger.warning(
                    f"[KeepAlive] ⚠️  Unexpected status → {response.status_code}"
                )
    except Exception as exc:
        logger.error(f"[KeepAlive] ❌ Ping failed → {exc}")


def start_keep_alive() -> None:
    """Register the periodic ping job and start the scheduler."""
    global _scheduler

    if _IS_SERVERLESS:
        logger.info("[KeepAlive] 🚫 Serverless environment detected — keep-alive scheduler disabled.")
        return

    try:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler
        _scheduler = AsyncIOScheduler()
        _scheduler.add_job(
            _ping,
            trigger="interval",
            minutes=PING_INTERVAL_MINUTES,
            id="keep_alive_ping",
            replace_existing=True,
        )
        
        # 🧠 Orbe INHO: Motor Preditivo Diário CBM (RFM, Sazonalidade e Risco de Churn)
        from jobs.cbm_job import run_daily_cbm_job
        _scheduler.add_job(
            run_daily_cbm_job,
            trigger="cron",
            hour=8,  # Todos os dias às 08:30 AM UTC (30 min antes da Régua de Cobrança)
            minute=30,
            id="cbm_daily_predictive_cron",
            replace_existing=True,
        )

        # 🤖 Orbe INHO: Régua de Cobrança Automática B2B2C (WhatsApp)
        from jobs.notification_job import process_billing_reminders
        _scheduler.add_job(
            process_billing_reminders,
            trigger="cron",
            hour=9,  # Todos os dias às 09:00 AM UTC
            minute=0,
            id="billing_reminders_cron",
            replace_existing=True,
        )
        from jobs.webhook_reconciliation_job import reconcile_pending_infinitepay_webhooks
        _scheduler.add_job(
            reconcile_pending_infinitepay_webhooks,
            trigger="interval",
            minutes=2,
            id="infinitepay_webhook_reconcile_cron",
            replace_existing=True,
        )
        from jobs.runner import run_orbrick_predict_batch
        _scheduler.add_job(
            run_orbrick_predict_batch,
            trigger="cron",
            hour=3,
            minute=15,
            id="orbrick_predict_offpeak_cron",
            replace_existing=True,
        )
        
        _scheduler.start()
        logger.info(
            f"[KeepAlive] 🤖 Robot active — pinging every {PING_INTERVAL_MINUTES} min → {SELF_URL}"
        )
    except Exception as e:
        logger.warning(f"[KeepAlive] Failed to start scheduler: {e}")


def stop_keep_alive() -> None:
    """Gracefully shut down the scheduler on app teardown."""
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("[KeepAlive] 🛑 Scheduler stopped.")
