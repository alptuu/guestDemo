import logging

logger = logging.getLogger(__name__)


def run_daily_builder(report_date: str | None = None, cutoff_hour: int = 18) -> dict:
    """Günlük rapor graph'ını (daily_graph) çalıştırır ve sonucu DailyReportRun olarak kaydeder.

    Harici bir zamanlayıcı (cron) tarafından her gün saat 18:00'da
    `python manage.py run_daily_builder` komutuyla tetiklenmesi beklenir. Panelden
    "Şimdi çalıştır" butonuyla yapılan manuel çalıştırmalar ise `services.run_daily_report_and_record`
    fonksiyonunu doğrudan çağırır (bkz. `graph.views.daily_report_execute`).
    """
    from . import services
    from .models import DailyReportRun

    run = services.run_daily_report_and_record(
        report_date=report_date, cutoff_hour=cutoff_hour, trigger=DailyReportRun.TRIGGER_SCHEDULED
    )
    if run.status == DailyReportRun.STATUS_ERROR:
        logger.error("Günlük rapor üretilemedi: %s", run.error)
    else:
        logger.info("Günlük rapor üretildi: %s", run.report_message)
    return {"stats": run.stats, "report_message": run.report_message}
