from django.core.management.base import BaseCommand

from graph.tasks import run_daily_builder


class Command(BaseCommand):
    help = "Günlük rapor graph'ını (daily_graph) çalıştırır. Cron ile her gün 18:00'da çağrılması önerilir."

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            dest="report_date",
            default=None,
            help="Rapor tarihi (YYYY-MM-DD). Verilmezse bugünün tarihi kullanılır.",
        )
        parser.add_argument(
            "--cutoff-hour",
            dest="cutoff_hour",
            type=int,
            default=18,
            help="Kesim saati (varsayılan: 18).",
        )

    def handle(self, *args, **options):
        result = run_daily_builder(
            report_date=options["report_date"],
            cutoff_hour=options["cutoff_hour"],
        )
        self.stdout.write(self.style.SUCCESS("Günlük rapor üretildi."))
        self.stdout.write(result.get("report_message", ""))
