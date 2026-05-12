from datetime import date, timedelta
from pathlib import Path

import redis
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from celery import Celery

from app.core.config import get_settings
from app.core.events import ReconciliationEvent
from app.db.connection import connect
from app.services import reconciliation_service


settings = get_settings()
celery_app = Celery("erp_psp_reconciliation", broker=settings.redis_url, backend=settings.redis_url)
scheduler = BackgroundScheduler(timezone="UTC")


@celery_app.task(name="tasks.run_daily_reconciliation")
def run_daily_reconciliation():
    summaries = {}
    today = date.today()
    from_date = today - timedelta(days=1)
    to_date = today
    publisher = redis.Redis.from_url(settings.redis_url, decode_responses=True)
    conn = connect(settings.database_path)
    try:
        for bank_code in ["VCB", "CTB", "BINANCE"]:
            latest_file = _latest_statement_file(bank_code)
            if latest_file:
                reconciliation_service.ingest_bank_statement(conn, str(latest_file), bank_code)
            summary = reconciliation_service.run_reconciliation(conn, from_date, to_date, bank_code)
            event = ReconciliationEvent(
                bank_code=bank_code,
                matched=summary.matched,
                partial=summary.partial,
                unmatched=summary.unmatched,
                run_duration_seconds=0.0,
            )
            publisher.publish("recon.updates", event.model_dump_json())
            summaries[bank_code] = summary.model_dump(mode="json")
    finally:
        conn.close()
        publisher.close()
    return summaries


def _latest_statement_file(bank_code: str) -> Path | None:
    statement_dir = Path("data") / "statements"
    candidates = sorted(statement_dir.glob(f"{bank_code}_*.csv"), key=lambda path: path.stat().st_mtime, reverse=True)
    return candidates[0] if candidates else None


scheduler.add_job(run_daily_reconciliation, CronTrigger(hour=23, minute=0))
