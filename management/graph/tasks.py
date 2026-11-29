import logging

from .workflow import DailyReportState, daily_graph

logger = logging.getLogger(__name__)


def run_daily_builder(report_date: str | None = None, cutoff_hour: int = 18) -> dict:
    """Günlük rapor graph'ını (daily_graph) çalıştırır.

    Harici bir zamanlayıcı (cron) tarafından her gün saat 18:00'da
    `python manage.py run_daily_builder` komutuyla tetiklenmesi beklenir.
    """
    state = DailyReportState(report_date=report_date, cutoff_hour=cutoff_hour)
    result = daily_graph.invoke(state)
    logger.info("Günlük rapor üretildi: %s", result.get("report_message"))
    return result
